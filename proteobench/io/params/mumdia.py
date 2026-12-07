"""
MuMDIA parameter extraction.

MuMDIA writes ``experiment_manifest.json`` beside the report tables. It holds the engine version,
the resolved configuration (``config_json``, every key with the value the search used, defaults
included), the identities of the models that ran and the experiment-wide report settings.
"""

import json
import os
import pathlib
from typing import Union

import pandas as pd

from proteobench.io.params import ProteoBenchParameters

ENZYMES = {"trypsin": "Trypsin", "trypsin_p": "Trypsin/P"}


def _load_manifest(fname) -> dict:
    """Read the manifest from a path or from an uploaded file object."""
    try:
        return json.loads(fname.getvalue().decode("utf-8"))
    except AttributeError:
        with open(fname, "r", encoding="utf-8") as handle:
            return json.load(handle)


def _mods(rules: list) -> str:
    """Format MuMDIA modification rules (``{"residue": "C", "name": "Carbamidomethyl"}``)."""
    out = []
    for rule in rules or []:
        residue = rule.get("residue", "")
        position = rule.get("position")
        if position in ("protein_n_term", "peptide_n_term"):
            site = "Protein N-term" if position == "protein_n_term" else "N-term"
            # A terminal rule on any residue is written with the residue "*".
            site = site if residue in ("", "*") else f"{site} {residue}"
        else:
            site = residue
        out.append(f"{site}[{rule.get('name', '')}]")
    return ", ".join(out)


def _tolerance(ppm) -> Union[str, None]:
    """Format a symmetric ppm tolerance."""
    if ppm is None:
        return None
    return f"[-{ppm:g} ppm, {ppm:g} ppm]"


def extract_params(
    fname: Union[str, pathlib.Path],
    json_file=os.path.join(os.path.dirname(__file__), "json/Quant/quant_lfq_DIA_ion.json"),
) -> ProteoBenchParameters:
    """
    Parse a MuMDIA ``experiment_manifest.json`` and extract the search parameters.

    A search on an imported spectral library does not digest a FASTA, so the manifest cannot know
    the enzyme, the peptide lengths, the modifications or the charge range the library was built
    with. Those fields are left empty for such a search and are filled in on the submission form.

    Parameters
    ----------
    fname : str or pathlib.Path
        The path to the MuMDIA manifest, or an uploaded file object.
    json_file : str
        Path to the JSON file that defines the parameter fields of the module.

    Returns
    -------
    ProteoBenchParameters
        The extracted parameters.
    """
    manifest = _load_manifest(fname)
    if "config_json" not in manifest or "mumdia_version" not in manifest:
        raise ValueError("Not a MuMDIA manifest: `mumdia_version` or `config_json` is missing.")
    config = json.loads(manifest["config_json"])
    experiment = manifest.get("experiment") or {}
    models = manifest.get("model_identities") or {}
    quant = config.get("quant", {})
    extract = config.get("extract", {})

    params = ProteoBenchParameters(filename=json_file)
    params.software_name = "MuMDIA"
    params.software_version = manifest["mumdia_version"]
    params.search_engine = "MuMDIA"
    params.search_engine_version = manifest["mumdia_version"]

    # precursors.tsv holds the precursors at this experiment-wide precursor q-value; the peptide and
    # protein-group q-values are columns of the table and are not used to select its rows.
    report = experiment.get("report") or {}
    params.ident_fdr_psm = report.get("q_threshold", quant.get("q_threshold"))
    params.ident_fdr_peptide = None
    params.ident_fdr_protein = None

    strategy = str(experiment.get("mbr") or config.get("mbr", {}).get("strategy") or "none")
    params.enable_match_between_runs = strategy.lower() not in ("none", "")

    params.precursor_mass_tolerance = _tolerance(extract.get("prec_tol_ppm"))
    params.fragment_mass_tolerance = _tolerance(extract.get("frag_tol_ppm"))

    fragment_predictor = models.get("fragment_predictor")
    if fragment_predictor != "imported-library":
        digest = config.get("digest", {})
        peptidoforms = config.get("peptidoforms", {})
        params.enzyme = ENZYMES.get(digest.get("enzyme"), digest.get("enzyme"))
        params.allowed_miscleavages = digest.get("missed_cleavages")
        params.min_peptide_length = digest.get("min_len")
        params.max_peptide_length = digest.get("max_len")
        params.fixed_mods = _mods(peptidoforms.get("fixed_mods"))
        params.variable_mods = _mods(peptidoforms.get("variable_mods"))
        params.max_mods = peptidoforms.get("max_variable_mods")
        params.min_precursor_charge = peptidoforms.get("charge_min")
        params.max_precursor_charge = peptidoforms.get("charge_max")
    else:
        for field in (
            "enzyme",
            "allowed_miscleavages",
            "min_peptide_length",
            "max_peptide_length",
            "fixed_mods",
            "variable_mods",
            "max_mods",
            "min_precursor_charge",
            "max_precursor_charge",
        ):
            setattr(params, field, None)

    for field in ("min_precursor_mz", "max_precursor_mz", "min_fragment_mz", "max_fragment_mz", "scan_window"):
        setattr(params, field, None)

    params.quantification_method = (
        f"MS2 fragment areas, {quant.get('fragment_selection')} fragment selection, "
        f"{quant.get('window_centre')} integration window"
    )
    params.protein_inference = None
    # The loader reads the `recipe_<run>` columns of precursors.tsv (MuMDIA versions after 0.17.0), whose
    # normalisation `cross_run_normalisation` names, and the `normalised_<run>` columns of an older
    # table, whose normalisation `lfq_normalisation` names. The manifest does not say which columns
    # the uploaded table has, so both are reported when both ran.
    methods = [
        f"{(experiment.get(key) or {}).get('method')} ({columns})"
        for key, columns in (("cross_run_normalisation", "recipe_<run>"), ("lfq_normalisation", "normalised_<run>"))
        if (experiment.get(key) or {}).get("method")
    ]
    params.abundance_normalization_ions = "; ".join(methods) if methods else None
    predictors = [p for p in (fragment_predictor, models.get("rt_predictor")) if p]
    params.predictors_library = ", ".join(predictors) if predictors else None

    params.fill_none()
    return params


if __name__ == "__main__":
    # Extract parameters from the test manifests and save them as CSV.
    from pathlib import Path

    for file in [Path("../../../test/params/mumdia_experiment_manifest.json")]:
        params = extract_params(file)
        pd.Series(params.__dict__).to_csv(file.with_suffix(".csv"))
