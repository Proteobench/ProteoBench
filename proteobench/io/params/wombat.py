"""Parser for WOMBAT-P yaml configuration files."""

import os
import re
import pathlib
from typing import Optional

import pandas as pd
import yaml

from proteobench.io.params import ProteoBenchParameters
from proteobench.io.params.msangel import _homogenize_mod_xtandem


def _homogenize_tolerance(tol_str: str) -> str:
    """
    Homogenizes the tolerance string to a standard format.

    Args:
        tol_str (str): The tolerance string to homogenize. Of format "X unit"

    Returns:
        str: The homogenized tolerance string. Format: "[-X unit, X unit]" where X is the tolerance value and unit is either "ppm" or "Da".
    """
    tolerance_value, tolerance_unit = tol_str.split()

    unit_homogenized = "ppm" if tolerance_unit.lower() == "ppm" else "Da"
    return f"[-{tolerance_value} {unit_homogenized}, {tolerance_value} {unit_homogenized}]"


def extract_params(
    fname: pathlib.Path, json_file=os.path.join(os.path.dirname(__file__), "json/Quant/quant_lfq_DDA_ion.json")
) -> ProteoBenchParameters:
    """
    Extracts parameters from a WOMBAT-P YAML configuration file.

    Args:
        fname (pathlib.Path): Path to the WOMBAT-P configuration file.

    Returns:
        ProteoBenchParameters: The extracted parameters as a ProteoBenchParameters object.
    """
    try:
        record = yaml.safe_load(fname)
    except AttributeError:
        print(f"Load locally: {fname}")
        with open(fname, "rb") as f:
            record = yaml.safe_load(f)

    # Extracting the summary data
    summary = record["params"]
    params = ProteoBenchParameters(filename=json_file)

    # Set software details
    params.software_name = "Wombat"
    params.software_version = record["version"]
    params.search_engine = "various"
    # params.search_engine_version = params.software_version

    # Extract FASTA related details
    fasta = record["fastafile"]
    params.enzyme = summary["enzyme"]
    if params.enzyme == "trypsin":
        params.enzyme = "Trypsin"
    params.allowed_miscleavages = summary["miscleavages"]
    # Split only on commas that start a new "<name> of <site>"; WOMBAT writes multi-residue sites as S,T,Y
    params.fixed_mods = ", ".join(
        _homogenize_mod_xtandem(m) for m in re.split(r",\s*(?=[^,]* of )", summary["fixed_mods"])
    )
    params.variable_mods = ", ".join(
        _homogenize_mod_xtandem(m) for m in re.split(r",\s*(?=[^,]* of )", summary["variable_mods"])
    )
    params.max_mods = summary["max_mods"]
    params.min_peptide_length = summary["min_peptide_length"]
    params.max_peptide_length = summary["max_peptide_length"]

    # Extract search parameters
    params.precursor_mass_tolerance = _homogenize_tolerance(summary["precursor_mass_tolerance"])
    params.fragment_mass_tolerance = _homogenize_tolerance(summary["fragment_mass_tolerance"])
    params.ident_fdr_protein = summary["ident_fdr_protein"]
    params.ident_fdr_peptide = summary["ident_fdr_peptide"]
    params.ident_fdr_psm = summary["ident_fdr_psm"]

    # Extract features and workflow details
    params.min_precursor_charge = summary["min_precursor_charge"]
    params.max_precursor_charge = summary["max_precursor_charge"]
    params.enable_match_between_runs = summary["enable_match_between_runs"]
    params.abundance_normalization_ions = summary["normalization_method"]
    params.quantification_method = summary["quantification_method"]
    params.protein_inference = summary["protein_inference"]
    params.fill_none()
    return params


if __name__ == "__main__":
    # Create test CSV files for each YAML configuration
    for fname in ["../../../test/params/wombat_params.yaml"]:
        file = pathlib.Path(fname)
        params = extract_params(file)
        data_dict = params.__dict__
        series = pd.Series(data_dict)
        print(series)
        series.to_csv(file.with_suffix(".csv"))
