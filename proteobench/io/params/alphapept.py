"""Parser for Alphapept yaml configuration files."""

import os
import re
import pathlib
from typing import Optional

import pandas as pd
import yaml

from proteobench.io.params import ProteoBenchParameters, format_modification, load_modification_dict

MODIFICATION_DICT = load_modification_dict("Quant/lfq/DDA/ion/QExactive/parse_settings_alphapept.toml")
# prefix + residue (oxM), or prefix + terminus + residue, where ^ is any residue (a<^, ox<C); see alphapept/fasta.py
ALPHAPEPT_MOD = re.compile(r"([a-z]+)([<>]?)([A-Z^])")


def _homogenize_mod(code: str, protein: bool = False) -> str:
    """
    Convert an AlphaPept modification code to ProForma-like notation.

    AlphaPept writes a lowercase modification prefix and the residue (``oxM``, ``cC``).
    Terminal modifications put ``<`` (N-term) or ``>`` (C-term) before the residue, which is ``^``
    for any residue (``a<^``, ``ox<C``). Protein-terminal modifications are not marked in the code:
    AlphaPept applies those in the ``*_terminal_prot`` lists to the protein before digestion.
    The prefix is named by the parse-settings ``modification_dict``, as in the results.

    Parameters
    ----------
    code : str
        The AlphaPept modification code.
    protein : bool, optional
        Whether the code comes from a protein-terminal list (``*_terminal_prot``).

    Returns
    -------
    str
        The modification in ProForma-like notation, e.g. ``M[Oxidation]`` or ``Protein N-term[Acetyl]``.
    """
    match = ALPHAPEPT_MOD.fullmatch(code)
    if not match:
        return code
    prefix, terminus, residue = match.groups()
    name = MODIFICATION_DICT.get(prefix, prefix)  # unknown prefixes stay as in the results ([p])
    if not terminus:
        return format_modification(residue, name)
    site = ("Protein " if protein else "") + ("N-term" if terminus == "<" else "C-term")
    return f"{site}[{name}]" if residue == "^" else f"{site} {residue}[{name}]"


def _homogenize_mods(fasta: dict, kind: str) -> str:
    """
    Homogenize the residue, terminal and protein-terminal modification lists of one kind.

    Parameters
    ----------
    fasta : dict
        The ``fasta`` section of the AlphaPept configuration.
    kind : str
        ``fixed`` or ``variable``.

    Returns
    -------
    str
        The comma-separated modifications in ProForma-like notation.
    """
    mods = [_homogenize_mod(m) for m in fasta[f"mods_{kind}"] + fasta[f"mods_{kind}_terminal"]]
    mods += [_homogenize_mod(m, protein=True) for m in fasta[f"mods_{kind}_terminal_prot"]]
    return ", ".join(mods)


def extract_params(
    fname: pathlib.Path, json_file=os.path.join(os.path.dirname(__file__), "json/Quant/quant_lfq_DDA_ion.json")
) -> ProteoBenchParameters:
    """
    Extract parameters from an AlphaPept YAML configuration file.

    Parameters
    ----------
    fname : pathlib.Path
        Path to the AlphaPept configuration file.

    Returns
    -------
    ProteoBenchParameters
        The extracted parameters as a ProteoBenchParameters object.
    """
    try:
        record = yaml.safe_load(fname)
    except AttributeError:
        print(f"Load locally: {fname}")
        with open(fname, "rb") as f:
            record = yaml.safe_load(f)

    # Extracting the summary data
    summary = record["summary"]
    params = ProteoBenchParameters(filename=json_file)

    # Set software details
    params.software_name = "AlphaPept"
    params.software_version = summary["version"]
    params.search_engine = params.software_name
    params.search_engine_version = params.software_version

    # Extract FASTA related details
    fasta = record["fasta"]
    params.enzyme = fasta["protease"]
    if params.enzyme == "trypsin":
        params.enzyme = "Trypsin"
    params.allowed_miscleavages = fasta["n_missed_cleavages"]

    params.fixed_mods = _homogenize_mods(fasta, "fixed")
    params.variable_mods = _homogenize_mods(fasta, "variable")

    params.max_mods = fasta["n_modifications_max"]
    params.min_peptide_length = fasta["pep_length_min"]
    params.max_peptide_length = fasta["pep_length_max"]

    # Extract search parameters
    search = record["search"]
    _tolerance_unit = "Da"  # Default unit is Da
    if search["ppm"]:
        _tolerance_unit = "ppm"
    params.precursor_mass_tolerance = (
        f'[-{search["prec_tol"]} {_tolerance_unit}, {search["prec_tol"]} {_tolerance_unit}]'
    )
    params.fragment_mass_tolerance = (
        f'[-{search["frag_tol"]} {_tolerance_unit}, {search["frag_tol"]} {_tolerance_unit}]'
    )
    params.ident_fdr_protein = search["protein_fdr"]
    params.ident_fdr_psm = search["peptide_fdr"]

    # Extract features and workflow details
    params.min_precursor_charge = record["features"]["iso_charge_min"]
    params.max_precursor_charge = record["features"]["iso_charge_max"]
    params.enable_match_between_runs = record["workflow"]["match"]  # Check if matching is enabled
    # Format quantification settings as a dictionary
    _quant = record.get("quantification", {})
    params.quantification_method = {
        "lfq_ratio_min": _quant.get("lfq_ratio_min"),
        "max_lfq": _quant.get("max_lfq"),
        "mode": _quant.get("mode"),
    }
    # The scored column `ms1_int_sum_apex_dn` is the output of AlphaPept's delayed normalization.
    params.abundance_normalization_ions = "Delayed normalization"
    params.fill_none()
    return params


if __name__ == "__main__":
    # Create test CSV files for each YAML configuration
    for fname in [
        "../../../test/params/alphapept_0.4.9.yaml",
        "../../../test/params/alphapept_0.4.9_unnormalized.yaml",
    ]:
        file = pathlib.Path(fname)
        params = extract_params(file)
        data_dict = params.__dict__
        series = pd.Series(data_dict)
        print(series)
        series.to_csv(file.with_suffix(".csv"))
