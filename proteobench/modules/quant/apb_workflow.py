"""Parse original quantification uploads and project APB scores into ProteoBench."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

import pandas as pd
from apb2.api import ParseRuleCompiler, parse_search_parameters
from apb_fasta.api import FastaAnnotator
from apb_proteobench.api import ProteoBenchAnalysisResult, ProteoBenchAnalyzer, load_packaged_module

from proteobench import __version__
from proteobench.exceptions import DatapointGenerationError
from proteobench.io.params import ProteoBenchParameters
from proteobench.io.params.maxdia import extract_params as extract_maxdia
from proteobench.io.parsing.apb_settings import (
    ENTRAPMENT_MODULE,
    QUANT_MODULES,
    parameter_software,
    result_software,
    upload_formats,
)

_SEARCH_FIELDS = (
    "search_engine",
    "search_engine_version",
    "ident_fdr_psm",
    "ident_fdr_peptide",
    "ident_fdr_protein",
    "enable_match_between_runs",
    "precursor_mass_tolerance",
    "fragment_mass_tolerance",
    "enzyme",
    "allowed_miscleavages",
    "min_peptide_length",
    "max_peptide_length",
)
_PLASMA_FIELDS = {
    "nr_quantified_spike_ins": "nr_quantified_changed",
    "dynamic_range_human_plasma_A": "dynamic_range_HUMAN_A",
    "dynamic_range_human_plasma_B": "dynamic_range_HUMAN_B",
    "dynamic_range_human_plasma_mean": "dynamic_range_HUMAN",
}
for _stat in ("median", "mean"):
    _PLASMA_FIELDS[f"{_stat}_abs_epsilon_human_plasma"] = f"{_stat}_abs_epsilon_HUMAN"
    _PLASMA_FIELDS[f"{_stat}_abs_log2_fc_error_spike_ins"] = f"{_stat}_abs_epsilon_changed_global"
    for _metric in ("global", "eq_species"):
        _PLASMA_FIELDS[f"{_stat}_abs_log2_fc_error_spike_ins_{_metric}"] = f"{_stat}_abs_epsilon_changed_{_metric}"


def module_fasta(module_id: str) -> Path:
    """
    Resolve the local reference for a ProteoBench quantification design.

    Parameters
    ----------
    module_id : str
        ProteoBench identifier such as ``quant_lfq_DDA_ion_QExactive``.

    Returns
    -------
    Path
        Reference under ``PROTEOBENCH_FASTA_DIR`` for the HY or HYE design.
    """
    directory = os.environ.get("PROTEOBENCH_FASTA_DIR")
    if not directory:
        raise ValueError("Set PROTEOBENCH_FASTA_DIR to the directory containing the ProteoBench FASTA references.")
    if module_id == ENTRAPMENT_MODULE:
        return Path(directory) / "ProteoBenchFASTA_Entrapment_Human_with_contaminants_entrapment_pep.fasta"
    filename = (
        "ProteoBenchFASTA_DDAQuantification_noecoli.fasta"
        if QUANT_MODULES[module_id] == "dia_singlecell"
        else "ProteoBenchFASTA_MixedSpecies_HYE.fasta"
    )
    return Path(directory) / filename


def _compile(source: Path, tool: str, level: str, parameters: tuple[Path, ...]) -> ParseRuleCompiler:
    """
    Select a rule from parameter evidence or an unambiguous result export.

    Parameters
    ----------
    source : Path
        Original vendor result table or folder containing a paired export.
    tool : str
        Software label selected in the upload form.
    level : str
        Quantification level required by the APB module.
    parameters : tuple of Path
        Search files in vendor order, empty for a private preview or Custom.

    Returns
    -------
    ParseRuleCompiler
        Compiler restricted to the selected software and feature level.
    """
    if parameters or tool == "Custom":
        return ParseRuleCompiler.detect(
            source,
            parameters or None,
            requested_levels=(level,),
            software=parameter_software(tool),
        )
    return ParseRuleCompiler.from_software(source, result_software(tool), requested_levels=(level,))


def analyze_quant_upload(
    source: Path, module_id: str, tool: str, parameters: tuple[Path, ...] = (), secondary: Path | None = None
) -> ProteoBenchAnalysisResult:
    """
    Score a primary result and any companion files using the module's APB settings.

    Parameters
    ----------
    source : Path
        Original vendor result table or folder containing a paired export.
    module_id : str
        ProteoBench identifier such as ``quant_lfq_DDA_ion_QExactive``.
    tool : str
        Software label selected in the upload form.
    parameters : tuple of Path
        Search files in vendor order, empty for a private preview or Custom.
    secondary : Path, optional
        Second result file of a paired export.

    Returns
    -------
    ProteoBenchAnalysisResult
        Vendor-based scores and diagnostics for the module’s selected layer.
    """
    if tool not in upload_formats(module_id):
        raise ValueError(f"{tool} is not supported for {module_id}")
    module = load_packaged_module(QUANT_MODULES[module_id])
    settings = module.settings.general
    if secondary is None:
        parsed = _compile(source, tool, settings.level, parameters).compile().parse()
    else:
        if source.name == secondary.name:
            raise ValueError("Paired inputs require distinct file names.")
        with TemporaryDirectory(prefix="proteobench-") as temporary:
            folder = Path(temporary)
            for path in (source, secondary):
                copyfile(path, folder / path.name)
            parsed = _compile(folder, tool, settings.level, parameters).compile().parse()
    verified = FastaAnnotator.read([module_fasta(module_id)]).verify_peptides(parsed).parsed
    layers = None if settings.abundance_normalization else (verified.levels[settings.level].primary_layer_name,)
    result = ProteoBenchAnalyzer(module, layers=layers, proteins="vendor").analyze(verified)
    (layer,) = result.layers.values()
    if layer.analysis.diagnostics.legacy.empty:
        raise DatapointGenerationError(
            f"No quantifiable features for {module_id}. Check the upload and reference FASTA."
        )
    return result


def validation_frame(result: ProteoBenchAnalysisResult) -> pd.DataFrame:
    """
    Project the APB feature annotations required by the submission checks.

    Parameters
    ----------
    result : ProteoBenchAnalysisResult
        Verified features and the one scored abundance layer.

    Returns
    -------
    pandas.DataFrame
        Feature identifiers, sequences, protein assignments and available charges.
    """
    level = result.parsed.levels[result.configuration.general.level]
    frame = level.var.frame
    columns = {
        "Proteins": level.var.roles["fasta_accessions"],
        "Sequence": "ProForma_peptide",
        "proforma": "ProForma_peptidoform",
        "contaminant": "apb_Contaminant",
    }
    if "ProForma_ion" in frame.columns:
        columns["precursor ion"] = "ProForma_ion"
    if "Charge" in frame.columns:
        columns["Charge"] = "Charge"
    out = pd.DataFrame({target: frame[source].to_list() for target, source in columns.items()})
    if "precursor ion" in out and "Charge" not in out:
        out["Charge"] = out["precursor ion"].str.rsplit("/", n=1).str[-1].astype(int)
    return out


def quant_datapoint(result: ProteoBenchAnalysisResult, tool: str, user_input: dict, cutoff: int) -> pd.Series:
    """
    Build a temporary point from the selected APB layer and every computed cutoff.

    Parameters
    ----------
    result : ProteoBenchAnalysisResult
        Verified features and the one scored abundance layer.
    tool : str
        Software label selected in the upload form.
    user_input : dict
        Form fields and reviewed overrides supplied by the caller.
    cutoff : int
        Observation threshold to display in the overview.

    Returns
    -------
    pandas.Series
        Scores at every cutoff and summary statistics for the selected cutoff.
    """
    (layer,) = result.layers.values()
    # Use the score model’s JSON representation so undefined metrics become null.
    scores = json.loads(layer.analysis.scores.model_dump_json())
    results = scores["results"]
    if str(cutoff) not in results:
        raise DatapointGenerationError(f"No APB result for cutoff {cutoff}")
    selected = results[str(cutoff)]
    for name in scores.keys() & selected.keys():
        scores[name] = selected[name]
    if result.configuration.general.abundance_normalization is not None:
        for metrics in results.values():
            metrics.update({key: metrics.get(source) for key, source in _PLASMA_FIELDS.items()})
        for key in ("nr_quantified_spike_ins", "median_abs_log2_fc_error_spike_ins", "median_abs_epsilon_human_plasma"):
            scores[key] = selected[key]
        scores["dynamic_range_human_plasma"] = selected["dynamic_range_human_plasma_mean"]
    # Keep the current ProteoBench hash convention until cross-generation duplicate checks are in place.
    wide = layer.analysis.diagnostics.legacy
    return scored_point(result.parsed, wide, scores, tool, user_input)


def scored_point(parsed, wide, scores, tool, user_input):
    """
    Combine scores and reviewed metadata for a single submission.

    Parameters
    ----------
    parsed : ParsedLevels
        Original parsed evidence with search provenance.
    wide : pandas.DataFrame
        Intermediate table used for duplicate detection.
    scores : dict
        Metrics for exactly one layer or curve.
    tool : str
        Selected software.
    user_input : dict
        Reviewed fields and optional quantification attribution.

    Returns
    -------
    pandas.Series
        One provisional point.
    """
    if "search_parameters" in parsed.uns["provenance"]:
        parsed = parsed.uns["provenance"]["search_parameters"]["parameters"]
        user_input = {**_parameter_values(parsed), **user_input}
    return pd.Series(
        {
            **{name: user_input.get(name) for name in _SEARCH_FIELDS},
            **scores,
            "id": f"{tool}_{datetime.now():%Y%m%d_%H%M%S_%f}",
            "software_name": tool,
            "software_version": user_input.get("software_version") or "",
            "intermediate_hash": hashlib.sha1(wide.to_string().encode("utf-8")).hexdigest(),
            "is_temporary": True,
            "submitter_id": user_input.get("submitter_id", ""),
            "submitter_name": user_input.get("submitter_name", ""),
            "submitter_provider": user_input.get("submitter_provider", ""),
            "old_new": "new",
            "comments": user_input.get("comments_for_plotting") or "",
            "proteobench_version": __version__,
        }
    )


def quant_parameters(files, tool: str, module_id: str, json_file: str) -> ProteoBenchParameters:
    """
    Use APB2 scalar search fields and preserve MaxDIA's additional XML settings.

    Parameters
    ----------
    files : list
        Search parameter paths or uploaded file objects, in vendor order.
    tool : str
        Software label selected in the upload form.
    module_id : str
        ProteoBench identifier such as ``quant_lfq_DDA_ion_QExactive``.
    json_file : str
        Path to the module’s parameter field definitions.

    Returns
    -------
    ProteoBenchParameters
        Fields for the module’s parameter review form.
    """
    if not Path(json_file).is_file():
        raise FileNotFoundError(json_file)
    if not files:
        if tool != "Custom":
            raise ValueError(f"Missing search parameters for {tool}")
        return ProteoBenchParameters(filename=json_file, software_name=tool)
    sources = tuple(Path(f) if isinstance(f, str) else f for f in files)
    for source in sources:
        if hasattr(source, "seek"):
            source.seek(0)
    if tool == "MaxQuant" and QUANT_MODULES[module_id].startswith("dia_"):
        (xml,) = sources
        params = extract_maxdia(xml, json_file=json_file)
        params.software_name = tool
        return params
    parsed = parse_search_parameters(sources[0] if len(sources) == 1 else sources, software=parameter_software(tool))
    values = _parameter_values(parsed.model_dump(mode="json"))
    values["software_name"] = tool
    parameters = ProteoBenchParameters(filename=json_file, **values)
    parameters.fill_none()
    return parameters


def _parameter_values(fields: dict) -> dict:
    """
    Project typed APB tolerances and modifications onto ProteoBench form fields.

    Parameters
    ----------
    fields : dict
        Typed search parameters serialized by APB2.

    Returns
    -------
    dict
        Parameters with display strings for mass tolerances and modifications.
    """
    values = fields.copy()
    for key in ("precursor_mass_tolerance", "fragment_mass_tolerance"):
        tolerance = values[key]
        if tolerance:
            values[key] = (
                "Automatic calibration"
                if tolerance["mode"] == "automatic"
                else f"{tolerance['value']:g} {tolerance['unit']}"
            )
    for key in ("fixed_mods", "variable_mods"):
        values[key] = ", ".join(item["name"] for item in values[key]) or None
    return values
