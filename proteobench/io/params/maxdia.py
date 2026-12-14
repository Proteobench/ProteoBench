"""
MaxDIA parameter file parser for ProteoBench.
"""

import os
import pathlib
import re
from typing import Any

import pandas as pd

from proteobench.io.params import ProteoBenchParameters
from proteobench.io.params.maxquant import build_Series_from_records
from proteobench.io.params.maxquant import extract_params as extract_params_mq
from proteobench.io.params.maxquant import read_file


def extract_params(
    fname: str, json_file=os.path.join(os.path.dirname(__file__), "json/Quant/quant_lfq_DIA_ion.json")
) -> ProteoBenchParameters:
    """
    Parse MaxDIA parameters using MaxQuant's parser and extract additional parameters.

    Parameters
    ----------
    fname : str
        The file path to the MaxDIA parameter file.

    Returns
    -------
    ProteoBenchParameters
        The extracted parameters as a `ProteoBenchParameters` object.
    """
    # Use MaxQuant's extract_params to parse the base parameters
    parameters = extract_params_mq(fname, json_file=json_file)

    # Read the MaxDIA parameter file and build a pandas Series from the records
    if hasattr(fname, "seek"):
        fname.seek(0)  # The MaxQuant parser consumed the uploaded stream.
    series = build_Series_from_records(read_file(fname)).reset_index()

    # Extract and set peptide length parameters
    parameters.min_peptide_length = int(series.loc[series["level_0"] == "minPeptideLength", 0].values[0])
    parameters.max_peptide_length = int(
        series.loc[series["level_0"] == "maxPeptideLengthForUnspecificSearch", 0].values[0]
    )
    parameters.min_precursor_charge = int(series.loc[series["level_2"] == "diaMinCharge", 0].values[0])
    parameters.max_precursor_charge = int(series.loc[series["level_2"] == "diaMaxCharge", 0].values[0])

    parameters.max_precursor_mz = (
        int(series.loc[series["level_0"] == "maxPeptideMass", 0].values[0]) / parameters.min_precursor_charge
        if parameters.min_precursor_charge
        else None
    )
    parameters.allowed_miscleavages = int(series.loc[series["level_2"] == "maxMissedCleavagesDia", 0].values[0])
    parameters.min_precursor_mz = None
    parameters.max_precursor_mz = int(series.loc[series["level_2"] == "diaMaxPrecursorMz", 0].values[0])
    parameters.max_fragment_mz = None
    parameters.min_fragment_mz = None
    parameters.allowed_miscleavages = int(series.loc[series["level_2"] == "maxMissedCleavagesDia", 0].values[0])

    # Set search engine version from software version
    parameters.search_engine_version = parameters.__dict__["software_version"]
    parameters.quantification_method = int(series.loc[series["level_2"] == "diaQuantMethod", 0].values[0])
    parameters.max_mods = int(series.loc[series["level_2"] == "diaMaxModifications", 0].values[0])

    fragment_mass_tolerance_value = float(series.loc[series["level_2"] == "diaInitialFragMassTolPpm", 0].values[0])
    parameters.fragment_mass_tolerance = (
        f"[-{fragment_mass_tolerance_value:g} ppm, {fragment_mass_tolerance_value:g} ppm]"
    )
    precursor_mass_tolerance_value = float(series.loc[series["level_2"] == "diaInitialPrecMassTolPpm", 0].values[0])
    parameters.precursor_mass_tolerance = (
        f"[-{precursor_mass_tolerance_value:g} ppm, {precursor_mass_tolerance_value:g} ppm]"
    )
    library_type_dict = {0: "From evidence file", 1: "From tsv", 2: "Predicted by MaxQuant"}
    parameters.predictors_library = library_type_dict[
        int(series.loc[series["level_2"] == "diaLibraryType", 0].values[0])
    ]
    parameters.fill_none()
    return parameters


if __name__ == "__main__":
    """
    Reads MaxDIA parameter files, extracts parameters, and writes them to CSV files.
    """
    for fname in ["../../../test/params/mqpar_maxdia.xml"]:
        file = pathlib.Path(fname)

        # Extract parameters using the defined function
        params = extract_params(file)

        # Convert the parameters to a dictionary and then to a pandas Series
        data_dict = params.__dict__
        series = pd.Series(data_dict)

        print(series)
        # Write the Series to a CSV file
        series.to_csv(file.with_suffix(".csv"))
