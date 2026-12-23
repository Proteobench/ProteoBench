"""
Extract parameters from a MetaMorpheus TOML file and convert them to a pandas Series.
"""

import os
import tomllib as toml
from io import BytesIO
from pathlib import Path, PosixPath
from typing import IO, Tuple, Union

import numpy as np
import pandas as pd

from proteobench.io.params import ProteoBenchParameters, load_modification_dict

MODIFICATION_DICT = load_modification_dict("Quant/lfq/DDA/ion/QExactive/parse_settings_metamorpheus.toml")
# MetaMorpheus mods restricted to a terminus: their "PP" position line in mzLib's Mods.txt
# (mzLib/Omics/Resources/Mods.txt; "N-terminal." = protein, "Peptide N-terminal." = peptide).
# "Methylation on X" is left out: mzLib defines it at both protein termini.
TERMINAL_MODS = {
    "Acetylation on X": "Protein N-term",  # Common Biological
    "Glu to PyroGlu on Q": "Protein N-term",  # Common Biological
    "Ammonia loss on C": "N-term",  # Common Artifact
    "Water Loss on E": "N-term",  # Common Artifact
    "Carbamyl on X": "N-term",  # Common Artifact
    "Amidation on X": "C-term",
    "Propionamidation on X": "N-term",
    "Carboxymethylation on X": "N-term",
    "Carbamidomethyl on X": "N-term",
    "Formylation on X": "N-term",
    "Ethylation on X": "N-term",
    "Succinylation on X": "Protein N-term",
    "Myristoylation on G": "Protein N-term",
    "Carbon Adduct on X": "N-term",
    "H-2 on M": "N-term",
}


def identify_file_type(file: Union[str, IO]) -> str:
    """
    Identify whether a single MetaMorpheus file is the TOML settings file or the version text file.

    Parameters
    ----------
    file : Union[str, IO]
        Path string or file-like object to inspect.

    Returns
    -------
    str
        ``"toml"`` if the file parses as a TOML settings file, ``"version"`` otherwise.
    """
    if isinstance(file, (str, PosixPath, Path)):
        try:
            with open(file, "rb") as f:
                toml.load(f)
            return "toml"
        except Exception:
            return "version"
    elif hasattr(file, "read"):
        try:
            file.seek(0)
            content = file.read()
            if isinstance(content, str):
                content = content.encode("utf-8")
            toml.loads(content.decode("utf-8"))
            return "toml"
        except Exception:
            return "version"
        finally:
            try:
                file.seek(0)
            except Exception:
                pass
    return "version"


def get_incomplete_upload_warning(files: list) -> str:
    """
    Return a user-facing warning string when fewer than two MetaMorpheus files are uploaded.

    Parameters
    ----------
    files : list
        List of uploaded file objects (expected to contain exactly one element).

    Returns
    -------
    str
        Warning message describing which file is missing.
    """
    file_type = identify_file_type(files[0]) if files else None
    if file_type == "toml":
        return (
            "You uploaded the MetaMorpheus search task settings file (.toml). "
            "Please also upload the version file (the plain-text file containing "
            "the MetaMorpheus version, typically named 'allResults.txt' or similar)."
        )
    return "You uploaded the MetaMorpheus version file. " "Please also upload the search task settings file (.toml)."


def _homogenize_mod(mod_str: str, category: str = "") -> str:
    """Convert MetaMorpheus modification format to ProForma-like notation.

    MetaMorpheus format: ``{modname} on {residue}``, where the residue is ``X`` for any residue.
    The name is looked up as ``[{category}:{mod_str}]`` in the parse-settings
    ``modification_dict``, the tag MetaMorpheus writes in its result sequences.
    Mods that mzLib restricts to a terminus are placed there (see ``TERMINAL_MODS``).

    Parameters
    ----------
    mod_str : str
        The MetaMorpheus modification, e.g. ``Oxidation on M``.
    category : str, optional
        The MetaMorpheus modification category, e.g. ``Common Variable``.

    Returns
    -------
    str
        The modification in ProForma-like notation.

    Examples
    --------
    ``Carbamidomethyl on C`` -> ``C[Carbamidomethyl]``
    ``Oxidation on M`` -> ``M[Oxidation]``
    ``Acetylation on X`` in ``Common Biological`` -> ``Protein N-term[Acetyl]``
    ``Ammonia loss on C`` -> ``N-term C[Ammonia loss]``
    """
    mod_str = mod_str.strip()
    if " on " not in mod_str:
        return mod_str
    name, residue = (part.strip() for part in mod_str.split(" on ", 1))
    name = MODIFICATION_DICT.get(f"[{category}:{mod_str}]".lower(), name)
    terminus = TERMINAL_MODS.get(mod_str)
    if terminus:
        return f"{terminus}[{name}]" if residue == "X" else f"{terminus} {residue}[{name}]"
    return f"{residue}[{name}]"


def load_files(file1: Union[str, IO], file2: Union[str, IO]) -> Tuple[Union[str, None], Union[dict, None]]:
    """
    Load two files (IO objects or file paths), returning:
    - The first line from a plain text file as the version string
    - A dictionary parsed from a TOML file

    Returns
    -------
    Tuple[Union[str, None], Union[dict, None]]
        versions_line, settings_dict
    """
    versions_line = None
    settings = None

    def try_parse(file: Union[str, IO]):
        nonlocal versions_line, settings

        # Case 1: Path
        if isinstance(file, (str, PosixPath, Path)):
            # Try TOML
            try:
                with open(file, "rb") as f:
                    settings_candidate = toml.load(f)
                    settings = settings_candidate
                    return
            except Exception:
                pass
            # Try version line
            try:
                with open(file, "r", encoding="utf-8") as f:
                    versions_line = f.readline().strip()
                    return
            except Exception:
                pass

        # Case 2: IO object
        elif hasattr(file, "read"):
            try:
                file.seek(0)
                # Try loading directly (only works if binary)
                settings_candidate = toml.load(file)
                settings = settings_candidate
                return
            except Exception:
                pass
            try:
                # Try to convert to binary buffer if in text mode
                file.seek(0)
                content = file.read()
                if isinstance(content, str):
                    buffer = BytesIO(content.encode("utf-8"))
                    settings_candidate = toml.load(buffer)
                    settings = settings_candidate
                    return
            except Exception:
                pass
            try:
                file.seek(0)
                line = file.readline()
                if isinstance(line, bytes):
                    line = line.decode("utf-8", errors="replace")
                versions_line = line.strip()
                return
            except Exception:
                pass

    for f in (file1, file2):
        try_parse(f)

    if versions_line and settings:
        print("Successfully parsed both versions and settings.")
    else:
        print("Could not identify both versions and settings from the provided files.")

    return versions_line, settings


def parse_modifications(mods: str) -> Union[str, float]:
    """
    Parse modifications from a string format into a standardized comma-separated string.

    Parameters
    ----------
    mods : Union[str]
        Modifications in string format (e.g., ""Common Fixed\tCarbamidomethyl on C\t\tCommon Fixed\tCarbamidomethyl on U"").
        May be an empty string when no modifications were configured.

    Returns
    -------
    Union[str, float]
        Comma-separated modifications, or ``np.nan`` when none were configured.
    """
    if not mods or not mods.strip():
        return np.nan

    parsed_mod_list = []
    mod_list = mods.split("\t\t")
    for mod in mod_list:
        fields = mod.split("\t")
        if len(fields) < 2:
            continue
        parsed_mod_list.append(_homogenize_mod(fields[1], fields[0]))

    return ", ".join(parsed_mod_list) if parsed_mod_list else np.nan


def parse_version(versions_line: Union[str, None]) -> Union[str, None]:
    """
    Extract the MetaMorpheus version from the first line of the results/version file.

    Parameters
    ----------
    versions_line : Union[str, None]
        First line of the version file (e.g., ``"MetaMorpheus: version 1.1.1"``).
        Development builds report ``"MetaMorpheus: version Not a release version."``.

    Returns
    -------
    Union[str, None]
        The version string, or ``None`` if it could not be determined.
    """
    if not versions_line:
        return None
    _, keyword, version = versions_line.partition("version")
    if not keyword:
        return None
    version = version.strip()
    return version or None


def format_tolerances(tolerance: str) -> str:
    """
    Format mass tolerance values from a string to a standardized format.

    Parameters
    ----------
    tolerance : str
        Mass tolerance in string format (e.g., "±20.0000 PPM")

    Returns
    -------
    str
        Formatted mass tolerance as a string.
    """
    tolerance, unit = tolerance.split()
    tolerance = tolerance.strip("±")
    tolerance = float(tolerance)
    if unit.upper() == "PPM":
        unit = "ppm"
    formatted_tolerance = f"[-{tolerance:.2f} {unit}, {tolerance:.2f} {unit}]"
    return formatted_tolerance


def extract_params(
    file_path_1, file_path_2, json_file=os.path.join(os.path.dirname(__file__), "json/Quant/quant_lfq_DDA_ion.json")
) -> ProteoBenchParameters:
    params = ProteoBenchParameters(filename=json_file)

    versions_line, settings = load_files(file_path_1, file_path_2)

    params.software_name = "MetaMorpheus"
    params.search_engine = "MetaMorpheus"
    params.software_version = parse_version(versions_line)
    params.enzyme = settings["CommonParameters"]["DigestionParams"]["Protease"]
    params.semi_enzymatic = settings["CommonParameters"]["DigestionParams"]["FragmentationTerminus"] != "Both"
    params.allowed_miscleavages = settings["CommonParameters"]["DigestionParams"]["MaxMissedCleavages"]
    params.fixed_mods = parse_modifications(settings["CommonParameters"]["ListOfModsFixed"])
    params.variable_mods = parse_modifications(settings["CommonParameters"]["ListOfModsVariable"])
    params.precursor_mass_tolerance = format_tolerances(settings["CommonParameters"]["PrecursorMassTolerance"])
    params.fragment_mass_tolerance = format_tolerances(settings["CommonParameters"]["ProductMassTolerance"])
    params.min_peptide_length = settings["CommonParameters"]["DigestionParams"]["MinPeptideLength"]
    params.max_peptide_length = settings["CommonParameters"]["DigestionParams"]["MaxPeptideLength"]
    params.max_mods = settings["CommonParameters"]["DigestionParams"]["MaxModsForPeptide"]
    # With UseProvidedPrecursorInfo (MetaMorpheus default: true), the charge from the scan header
    # is searched as well, and it is not limited by the deconvolution charge range in either
    # direction. The searched charge range is then unbounded, so report it as not parsed.
    if settings["CommonParameters"].get("UseProvidedPrecursorInfo", True):
        params.min_precursor_charge = None
        params.max_precursor_charge = None
    else:
        params.min_precursor_charge = settings["CommonParameters"]["PrecursorDeconvolutionParameters"][
            "MinAssumedChargeState"
        ]
        params.max_precursor_charge = settings["CommonParameters"]["PrecursorDeconvolutionParameters"][
            "MaxAssumedChargeState"
        ]
    params.enable_match_between_runs = bool(settings["SearchParameters"]["MatchBetweenRuns"])
    params.quantification_method = "FlashLFQ"
    params.protein_inference = "Parsimony" if settings["SearchParameters"]["DoParsimony"] == True else None
    params.abundance_normalization_ions = (
        "Normalization enabled" if settings["SearchParameters"]["Normalize"] == True else "No normalization"
    )
    params.ident_fdr_psm = "{}".format(settings["CommonParameters"]["QValueThreshold"])
    params.ident_fdr_peptide = None
    params.ident_fdr_protein = None
    params.search_engine_version = None
    params.fill_none()
    return params


if __name__ == "__main__":
    fnames = [
        [
            "../../../test/params/metamorpheus_search_task_config.toml",
            "../../../test/params/metamorpheus_version_result.txt",
        ],
        # Reverse order
        [
            "../../../test/params/metamorpheus_version_result.txt",
            "../../../test/params/metamorpheus_search_task_config.toml",
        ],
    ]

    for file1, file2 in fnames:
        # Extract parameters from the file
        parameters = extract_params(file1, file2)
        print(parameters.__dict__)
        # With streamlit the IO object is used -> open files
        print("\n")
        with open(file1, "r") as f1, open(file2, "r") as f2:
            parameters = extract_params(f1, f2)

            f1.seek(0), f2.seek(0)
        print("\n")
        print(parameters.__dict__)
        series = pd.Series(parameters.__dict__)
        series.to_csv("../../../test/params/metamorpheus_parameters.csv")
        print("\n")
