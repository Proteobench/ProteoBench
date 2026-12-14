"""Shared APB submission and rescoring for Streamlit and batch clients."""

import hashlib
import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from proteobench.github.apb import destination, publish_point
from proteobench.io.parsing.apb_settings import ENTRAPMENT_CURVES, ENTRAPMENT_MODULE, QUANT_MODULES
from proteobench.io.submission_archive import (
    check_originals,
    input_paths,
    read_metadata,
    restore_inputs,
    stage_inputs,
    store_submission,
)
from proteobench.modules.constants import MODULE_SETTINGS_DIRS
from proteobench.modules.entrapment.apb_workflow import analyze_entrapment_upload
from proteobench.modules.quant.apb_workflow import (
    analyze_quant_upload,
    module_fasta,
    quant_datapoint,
    quant_parameters,
    validation_frame,
)
from proteobench.validation import FastaReference, ModuleValidationConfig, validate_submission

APB_MODULES = frozenset((*QUANT_MODULES, ENTRAPMENT_MODULE))
IDENTITY = ("submitter_id", "submitter_name", "submitter_provider")


def _definitions(module):
    """
    Locate the module parameter form.

    Parameters
    ----------
    module : str
        ProteoBench module identifier.

    Returns
    -------
    Path
        Module parameter definitions.
    """
    root = Path(__file__).parents[1] / "io/params/json"
    if module == ENTRAPMENT_MODULE:
        return root / "Entrapment/entrapment_DIA_ion.json"
    if module == "quant_lfq_DDA_peptidoform":
        return root / "Quant/quant_lfq_DDA_peptidoform.json"
    return (
        root
        / "Quant"
        / ("quant_lfq_DDA_ion.json" if QUANT_MODULES[module].startswith("dda_") else "quant_lfq_DIA_ion.json")
    )


def _clean(fields):
    """
    Represent missing numeric form fields as JSON nulls.

    Parameters
    ----------
    fields : dict
        Search parameters or review corrections.

    Returns
    -------
    dict
        Serializable fields.
    """
    return {
        key: None if isinstance(value, float) and not math.isfinite(value) else value for key, value in fields.items()
    }


def _score(directory, context):
    """
    Reparse original files and validate the selected APB result.

    Parameters
    ----------
    directory : Path
        Staged original uploads.
    context : dict
        Submission metadata and ordered input manifest.

    Returns
    -------
    tuple
        Provisional point, CSV table, scored result and validation summary.
    """
    module, tool = context["module"], context["tool"]
    primary, secondary, params = input_paths(directory, context["files"])
    if tool == "Custom" and params:
        raise ValueError("Custom uploads use no parameter files.")
    parsed = quant_parameters(params, tool, module, str(_definitions(module)))
    corrections = context["corrections"]
    if corrections.keys() - vars(parsed).keys():
        raise ValueError("Unknown parameter corrections.")
    vars(parsed).update(corrections)
    parsed.software_name = tool
    fields = _clean(vars(parsed))
    fasta = module_fasta(module)
    with fasta.open("rb") as reference:
        reference_hash = hashlib.file_digest(reference, "sha256").hexdigest()
    if "fasta_sha256" in context and reference_hash != context["fasta_sha256"]:
        raise ValueError("Retained FASTA reference does not match.")
    context.update(fasta=fasta.name, fasta_sha256=reference_hash)
    summary = ""
    if module == ENTRAPMENT_MODULE:
        if secondary or context["attribution"]:
            raise ValueError("Entrapment requires one anonymous result table.")
        wide, point, result = analyze_entrapment_upload(primary, tool, fields, params)
        selection = ENTRAPMENT_CURVES[tool]
        if len(wide) != result.scores[selection].nr_id_features:
            raise ValueError("Invalid entrapment point.")
        context["settings"] = result.configuration.model_dump(mode="json")
    else:
        result = analyze_quant_upload(primary, module, tool, params, secondary)
        (selection,) = result.layers
        content = result.submission(selection)
        context["settings"] = dict(content.settings)
        context["runs"] = list(content.raw_files)
        wide = result.layers[selection].analysis.diagnostics.legacy
        if context["cutoff"] is None:
            context["cutoff"] = result.configuration.general.max_nr_observed // 2
        point = quant_datapoint(result, tool, fields, context["cutoff"])
        config = ModuleValidationConfig.from_parse_settings(MODULE_SETTINGS_DIRS[module], module, tool)
        report = validate_submission(
            validation_frame(result),
            parameters=parsed,
            fasta=FastaReference.from_path(str(fasta)),
            config=config,
            input_format=tool,
        )
        report.raise_if_errors()
        if any(issue.code in {"check_failed", "unknown_validation_profile"} for issue in report.warnings):
            raise ValueError(report.summary())
        summary = report.summary()
    if "selection" in context and context["selection"] != selection:
        raise ValueError("Scored layer or q-value source differs from the retained selection.")
    context["selection"] = selection
    if not point["results"] or wide.empty:
        raise ValueError("Scoring produced an empty result.")
    return {**point.to_dict(), **fields}, wide, result, summary


def _finish(point, context, summary):
    """
    Attach reviewed identity and attribution to the fresh point.

    Parameters
    ----------
    point : dict
        Scores and search parameters.
    context : dict
        Submission metadata and ordered input manifest.
    summary : str
        Validation findings for reviewers.

    Returns
    -------
    dict
        Final strict JSON-compatible datapoint.
    """
    attribution = context["attribution"]
    if set(attribution) - set(IDENTITY):
        raise ValueError("Invalid submitter metadata.")
    comment = context["comments"]
    if attribution.get("submitter_id"):
        comment += f"\n\nSubmitter: {attribution['submitter_name']} ({attribution['submitter_provider']}: {attribution['submitter_id']})"
    if context["corrections"]:
        comment += "\n\nReviewed corrections: " + json.dumps(context["corrections"], sort_keys=True)
    if summary:
        comment += "\n\n" + summary
    comment += "\n\nDataset URL: " + context["dataset_url"]
    point.update(
        attribution,
        id=context["id"],
        intermediate_hash=context["intermediate_hash"],
        submission_comments=comment,
        is_temporary=False,
    )
    point.pop("old_new", None)
    return json.loads(json.dumps(point, allow_nan=False))


def submit_upload(module: str, upload: dict, source: str) -> str:
    """
    Reparse the submitted originals, archive and automatically propose the fresh point.

    Parameters
    ----------
    module : str
        ProteoBench module identifier.
    upload : dict
        Primary, optional secondary, ordered parameter files, corrections and comments.
    source : str
        Streamlit or batch submission origin.

    Returns
    -------
    str
        Confirmed results PR URL.
    """
    target = destination(module)
    root = Path(os.environ["PROTEOBENCH_DATA_DIR"])
    parameters = upload.get("param_file") or ()
    if not isinstance(parameters, (list, tuple)):
        parameters = (parameters,)
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        files = stage_inputs(directory, upload["input_file"], upload.get("input_file_secondary"), parameters)
        context = dict(
            module=module,
            tool=upload["input_type"],
            files=files,
            source=source,
            comments=upload.get("user_comments", ""),
            corrections=_clean(upload.get("corrections", {})),
            cutoff=upload.get("default_cutoff_min_feature"),
            attribution={k: upload.get(k, "") for k in IDENTITY} if module in QUANT_MODULES else {},
        )
        point, wide, result, summary = _score(directory, context)
        key = point["intermediate_hash"]
        context.update(id=point["id"], intermediate_hash=key, dataset_url=f"{target['datasets'].rstrip('/')}/{key}/")
        archive = root / key / f"{key}_data.zip"
        retry = archive.exists()
        if retry:
            previous = read_metadata(archive)
            context["id"] = previous["id"]
            if previous != context:
                raise ValueError(f"Duplicate submission with different inputs or metadata: {key}")
            # A retry must verify the stored originals, even if publication previously failed.
            restore_inputs(archive, directory / "verified", files)
        point = _finish(point, context, summary)
        if not retry:
            check_originals(root, directory, context)
            store_submission(root, directory, context, wide, result)
        return publish_point(point, target)


def rescore_upload(archive: Path, output: Path, create_pr: bool) -> tuple[dict, str | None]:
    """
    Rebuild from retained imports only, preserving identity and reviewed corrections.

    Parameters
    ----------
    archive : Path
        Original submission archive.
    output : Path
        Destination store for regenerated results.
    create_pr : bool
        Propose the replacement in the module's configured test repository.

    Returns
    -------
    tuple
        Fresh point and optional confirmed replacement PR URL.
    """
    context = read_metadata(archive)
    key = context["intermediate_hash"]
    required = {
        "module",
        "tool",
        "files",
        "cutoff",
        "selection",
        "settings",
        "fasta",
        "fasta_sha256",
        "dataset_url",
        "attribution",
        "comments",
        "corrections",
    }
    missing = required - context.keys()
    if missing:
        raise ValueError(f"Missing retained context: {sorted(missing)}")
    if create_pr:
        target = destination(context["module"])
        if context["dataset_url"] != f"{target['datasets'].rstrip('/')}/{key}/":
            raise ValueError("Retained dataset link does not match the test destination.")
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        restore_inputs(archive, directory, context["files"])
        point, wide, result, summary = _score(directory, context)
        point = _finish(point, context, summary)
        if not create_pr:
            store_submission(output, directory, context, wide, result, replace=True)
            return point, None

        # A failed replacement must leave the previously published archive intact.
        destination_archive = output / key / f"{key}_data.zip"
        destination_archive.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=destination_archive.parent) as backup_dir:
            backup = Path(backup_dir) / "previous.zip"
            if destination_archive.exists():
                os.link(destination_archive, backup)
            store_submission(output, directory, context, wide, result, replace=True)
            try:
                url = publish_point(point, target, replace=True)
            except Exception:
                if backup.exists():
                    os.replace(backup, destination_archive)
                else:
                    destination_archive.unlink()
                raise
            return point, url
