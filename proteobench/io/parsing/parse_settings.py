"""All formats available for the module."""

from __future__ import annotations

import logging
import math
import os
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd
import toml
from psm_utils import Peptidoform

from .parse_ion import get_proforma_bracketed
from .run_name_matching import RunNameMatch, match_run_names

# IMPORTANT: it is defined here, but filled in after defining the classes
# new classes need to be filled in there too!!!
MODULE_TO_CLASS = {}
GROUND_TRUTH_DIR_SERVER = "/mnt/data/proteobench/module_data/"

GROUND_TRUTH_DIR_LOCAL_DENOVO = os.path.join(
    Path(__file__).resolve().parent,
    "io_parse_settings",
    "denovo",
    "DDA",
    "HCD",
)

GROUND_TRUTH_FILENAME = "De_Novo_module_ground_truth.csv.gz"
GROUND_TRUTH_URL = "https://proteobench.cubimed.rub.de/datasets/module_data/De_Novo_module_ground_truth.csv.gz"

_TOOL_METADATA_PATH = os.path.join(
    Path(__file__).resolve().parent,
    "io_parse_settings",
    "tool_metadata.toml",
)


def get_open_source_tools() -> set:
    """Return the set of open-source tool names (lower-cased) from tool_metadata.toml."""
    metadata = toml.load(_TOOL_METADATA_PATH)
    return {name.lower() for name in metadata.get("open_source", {}).get("tools", [])}


class ParseSettingsBuilder:
    """
    Class to build the parser settings for a given input format.

    Parameters
    ----------
    parse_settings_dir : str
        The directory containing the parse settings files, by default None.
    module_id : str
        The ID of the module used to fetch the specific parse settings.
    """

    def __init__(self, parse_settings_dir: str, module_id: str):
        """
        Initialize the ParseSettingsBuilder object.

        Parameters
        ----------
        parse_settings_dir : str
            The directory containing the parse settings files.
        module_id : str
            The ID of the module used to fetch the specific parse settings.
        """

        self.PARSE_SETTINGS_TOMLS = toml.load(
            os.path.join(os.path.dirname(__file__), "io_parse_settings", "parse_settings_files.toml")
        )

        try:
            self.PARSE_SETTINGS_FILES = {
                key: os.path.join(parse_settings_dir, value)
                for key, value in self.PARSE_SETTINGS_TOMLS[module_id].items()
            }
        except KeyError:
            raise KeyError(
                f"Invalid module ID: {module_id}. Valid modules with configured parse settings are: {self.PARSE_SETTINGS_TOMLS.keys()}"
            )

        self.PARSE_SETTINGS_FILES_MODULE = os.path.join(parse_settings_dir, "module_settings.toml")
        self.INPUT_FORMATS = list(self.PARSE_SETTINGS_FILES.keys())
        self.MODULE_ID = module_id

        # Check if all files are present
        missing_files = [file for file in self.PARSE_SETTINGS_FILES.values() if not os.path.isfile(file)]
        if not os.path.isfile(self.PARSE_SETTINGS_FILES_MODULE):
            missing_files.append(self.PARSE_SETTINGS_FILES_MODULE)

        if missing_files:
            raise FileNotFoundError(f"The following parse settings files are missing: {missing_files}")

    def build_parser(self, input_format: str) -> object:
        """
        Build the parser for a given input format using the corresponding TOML files.

        Parameters
        ----------
        input_format : str
            The input format to build the parser for (e.g., "MaxQuant", "Sage").

        Returns
        -------
        ParseSettings
            The parser for the specified input format.
        """
        toml_file = self.PARSE_SETTINGS_FILES[input_format]
        parse_settings = toml.load(toml_file)
        parse_settings_module = toml.load(self.PARSE_SETTINGS_FILES_MODULE)

        parser = MODULE_TO_CLASS[self.MODULE_ID](parse_settings, parse_settings_module)
        if "modifications_parser" in parse_settings.keys():
            parser.add_modification_parser(ParseModificationSettings(parse_settings))

        return parser

    def get_upload_info(self, input_format: str) -> Dict[str, str]:
        """
        Return the upload_info block for a given input format.

        Reads the ``[upload_info]`` section from the tool's TOML file and returns
        it as a plain dict.  Returns an empty dict when the section is absent
        (e.g., for the Custom format).

        Parameters
        ----------
        input_format : str
            The input format to query (e.g., "MaxQuant", "DIA-NN").

        Returns
        -------
        Dict[str, str]
            A dict with keys ``datapoint_file``, ``datapoint_file_description``,
            ``params_file``, and ``params_file_description``, or an empty dict
            if ``[upload_info]`` is not present in the TOML.
        """
        toml_file = self.PARSE_SETTINGS_FILES.get(input_format)
        if toml_file is None:
            return {}
        parse_settings = toml.load(toml_file)
        base = parse_settings.get("upload_info", {})
        # Apply per-tool overrides when multiple input_formats share the same TOML
        # (e.g. "FragPipe (DIA-NN quant)" shares parse_settings_diann.toml with "DIA-NN").
        override = parse_settings.get("upload_info_overrides", {}).get(input_format, {})
        return {**base, **override}


class ParseSettingsQuant:
    """
    Structure that contains all the parameters used to parse
    the given benchmark run output depending on the software tool used.

    Parameters
    ----------
    parse_settings : Dict[str, Any]
        The settings for parsing, typically loaded from a TOML file.
    parse_settings_module : Dict[str, Any]
        Module-specific settings, typically loaded from a TOML file.
    """

    def __init__(self, parse_settings: Dict[str, Any], parse_settings_module: Dict[str, Any]):
        """
        Initialize the ParseSettings object with the parameters from the TOML files.

        Parameters
        ----------
        parse_settings : Dict[str, Any]
            The settings for parsing, typically loaded from a TOML file.
        parse_settings_module : Dict[str, Any]
            Module-specific settings, typically loaded from a TOML file.
        """
        self.mapper = parse_settings["mapper"]
        self.condition_mapper = parse_settings["condition_mapper"]
        self.run_mapper = parse_settings["run_mapper"]
        self.decoy_flag = parse_settings["general"]["decoy_flag"]
        self._species_dict = parse_settings["species_mapper"]
        self.contaminant_flag = parse_settings["general"]["contaminant_flag"]
        self.min_count_multispec = parse_settings_module["general"]["min_count_multispec"]
        self.analysis_level = parse_settings_module["general"]["level"]
        self._species_expected_ratio = parse_settings_module["species_expected_ratio"]
        self.modification_parser = None

        # Opt-in, best-effort matching of run/sample names. Only
        # tools where the user must manually type sample names before export
        # (currently PEAKS) enable this via `[general].run_name_fuzzy_match`
        # in their TOML.
        self._fuzzy_run_name_match = bool(parse_settings["general"].get("run_name_fuzzy_match", False))
        self.run_name_corrections: List[RunNameMatch] = []

        # Regex pattern for cleaning run names (strips extensions, suffixes, paths)
        # Can be overridden per-tool in the TOML [general] section
        cleanup_pattern = parse_settings["general"].get("run_name_cleanup", "")
        if cleanup_pattern:
            try:
                self._run_name_cleanup = re.compile(cleanup_pattern)
            except re.error as exc:
                raise ValueError(
                    f"Invalid regex in [general].run_name_cleanup: {cleanup_pattern!r}. "
                    f"Please fix the pattern in the TOML configuration. Details: {exc}"
                ) from exc
        else:
            # Default: strip common MS file extensions and known suffixes
            self._run_name_cleanup = re.compile(r"(?:\.mzML\.gz|\.mzML|\.raw|\.RAW|\.d|\.wiff|_uncalibrated)$")

        # Normalize the condition_mapper and run_mapper keys using the same cleanup
        # so that keys like "file.mzML" and column names like "file.mzML" both
        # resolve to "file" after cleaning (see #827, #876)
        self.condition_mapper = {self._clean_run_name(k): v for k, v in self.condition_mapper.items()}
        self.run_mapper = {self._clean_run_name(k): v for k, v in self.run_mapper.items()}

    def species_dict(self) -> Dict[str, str]:
        """
        Get the species dictionary.

        Returns
        -------
        Dict[str, str]
            A dictionary of species mappings.
        """
        return self._species_dict

    def species_expected_ratio(self) -> float:
        """
        Get the expected species ratio.

        Returns
        -------
        float
            The expected ratio of species.
        """
        return self._species_expected_ratio

    def add_modification_parser(self, parser: ParseModificationSettings):
        """
        Add a modification parser to the settings.

        Parameters
        ----------
        parser : object
            The modification parser to add.
        """
        self.modification_parser = parser

    def _filter_decoys(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Filter out decoy proteins from the DataFrame.

        Parameters
        ----------
        df : pd.DataFrame
            Input DataFrame containing protein data.

        Returns
        -------
        pd.DataFrame
            DataFrame with decoy proteins removed.
        """
        # The mapper renames tool columns to "Reverse", so check the mapped (target) names.
        if "Reverse" in self.mapper.values():
            df_filtered = df[df["Reverse"] != self.decoy_flag].copy()
        else:
            df_filtered = df.copy()
        return df_filtered

    def _clean_run_name(self, name: str, strip_path: bool = True) -> str:
        """
        Clean a run/file name by removing extensions and known suffixes.

        When ``strip_path`` is True, also strips path prefixes
        (e.g., ``/path/to/file.mzML`` -> ``file``). Path stripping is
        appropriate for raw-file values and condition_mapper keys, but must
        be disabled when cleaning DataFrame column names, where ``/`` can
        appear as part of legitimate metadata (e.g. PEAKS' ``m/z`` column).

        Parameters
        ----------
        name : str
            The raw file name or column name to clean.
        strip_path : bool, optional
            Whether to apply path-prefix stripping (default True).

        Returns
        -------
        str
            The cleaned name.
        """
        if not isinstance(name, str):
            return name
        if strip_path:
            # Strip path prefix (some tools include full paths)
            name = name.replace("\\", "/")
            if "/" in name:
                name = name.rsplit("/", 1)[-1]
        # Apply the cleanup regex
        name = self._run_name_cleanup.sub("", name)
        return name

    def _fix_colnames(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Fix column names in the DataFrame by applying the cleanup regex.

        Strips tool-specific column suffixes (e.g. `` Intensity`` for FragPipe,
        `` Normalized Area`` for PEAKS) and MS file extensions so that wide-format
        column names line up with ``condition_mapper`` keys. Does not apply
        path-prefix stripping, which would break metadata column names containing
        ``/`` (e.g. PEAKS' ``m/z`` column).

        Parameters
        ----------
        df : pd.DataFrame
            Input DataFrame with original column names.

        Returns
        -------
        pd.DataFrame
            DataFrame with standardized column names.
        """
        df.columns = [self._clean_run_name(c, strip_path=False) for c in df.columns]
        return df

    def _mark_contaminants(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Mark contaminant proteins in the DataFrame.

        Parameters
        ----------
        df : pd.DataFrame
            Input DataFrame containing protein data.

        Returns
        -------
        pd.DataFrame
            DataFrame with marked contaminants.
        """
        df["contaminant"] = df["Proteins"].str.contains(self.contaminant_flag)
        df_no_contaminants = df[df["contaminant"] == False].copy()
        return df_no_contaminants

    def _process_species_information(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Generate species information from the DataFrame.

        Parameters
        ----------
        df : pd.DataFrame
            Input DataFrame containing protein data.

        Returns
        -------
        pd.DataFrame
            DataFrame with processed species information.
        """
        # Process species flags
        for flag, species in self._species_dict.items():
            df[species] = df["Proteins"].str.contains(flag)

        # Filter multi-species
        df["MULTI_SPEC"] = df[list(self._species_dict.values())].sum(axis=1) > self.min_count_multispec
        return df[df["MULTI_SPEC"] == False]

    def _validate_and_rename_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Validate and rename columns according to the mapper.

        Parameters
        ----------
        df : pd.DataFrame
            Input DataFrame with original column names.

        Returns
        -------
        pd.DataFrame
            DataFrame with validated and renamed columns.
        """
        if not all(k in df.columns for k in self.mapper.keys()):
            raise ValueError(
                f"Columns {set(self.mapper.keys()).difference(set(df.columns))} not found in input dataframe."
                " Please check input file and selected software tool."
            )
        return df.rename(columns=self.mapper)

    def _create_replicate_mapping(self) -> Dict[int, List[str]]:
        """
        Create replicate mapping for the DataFrame.

        Returns
        -------
        Dict[int, List[str]]
            A dictionary mapping replicates to raw data.
        """
        replicate_to_raw = defaultdict(list)
        for k, v in self.condition_mapper.items():
            replicate_to_raw[v].append(k)
        return replicate_to_raw

    def _resolve_run_names(self, candidates: set, expected: set) -> Dict[str, str]:
        """
        Best-effort match unresolved names against still-missing expected names.

        Only called when `[general].run_name_fuzzy_match` is enabled in the
        tool's TOML (currently PEAKS only). Confident matches are recorded on
        `self.run_name_corrections` and returned as a rename map; if any
        expected name still can't be resolved, raises a `ValueError` with an
        actionable message (including near-miss suggestions) instead of
        silently guessing.

        Parameters
        ----------
        candidates : set
            Observed names (df columns, or unique "Raw file" values) not
            already an exact match for an expected name.
        expected : set
            Expected (TOML `condition_mapper`) keys not already satisfied by
            an exact match.

        Returns
        -------
        Dict[str, str]
            Mapping of observed name -> matched expected name, for confident
            corrections only. Empty if there was nothing to resolve.
        """
        missing = expected - candidates
        if not missing:
            return {}

        result = match_run_names(candidates - expected, missing)
        self.run_name_corrections.extend(result.matches)

        if result.unmatched_expected:
            lines = ["Sample name mismatch: could not match all expected sample/run names."]
            lines.append("Missing expected name(s):")
            for exp in result.unmatched_expected:
                lines.append(f"  - {exp!r}")
                near = result.near_misses.get(exp, [])
                if near:
                    shown = ", ".join(f"{obs!r} ({score:.0%} similar)" for obs, score in near)
                    lines.append(f"    Closest name(s) found in your file: {shown}")
            lines.append(
                "ProteoBench automatically corrects small naming differences (case, spacing, minor "
                "typos), but could not confidently resolve the name(s) above. Please rename the "
                "sample(s) to match exactly, or check the module documentation for the required names."
            )
            raise ValueError("\n".join(lines))

        return {m.observed: m.expected for m in result.matches}

    def _handle_data_format(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Handle different data formats and convert to standard format.

        Parameters
        ----------
        df : pd.DataFrame
            Input DataFrame in either long or short format.

        Returns
        -------
        pd.DataFrame
            DataFrame converted to standard format.
        """
        # If "Raw file" is in mapper values, data is already in long format - skip melting
        if "Raw file" not in self.mapper.values():
            melt_vars = self.condition_mapper.keys()

            if self._fuzzy_run_name_match:
                rename_map = self._resolve_run_names(set(df.columns), set(melt_vars))
                if rename_map:
                    df = df.rename(columns=rename_map)

            df_melted = df.melt(
                id_vars=list(set(df.columns).difference(set(melt_vars))),
                value_vars=melt_vars,
                var_name="Raw file",
                value_name="Intensity",
            )
        else:
            df_melted = df.copy()

        # Clean run names in the "Raw file" column (strip extensions, paths, suffixes)
        # so they match the condition_mapper keys (see #827, #876)
        df_melted["Raw file"] = df_melted["Raw file"].apply(self._clean_run_name)

        if self._fuzzy_run_name_match:
            rename_map = self._resolve_run_names(set(df_melted["Raw file"].unique()), set(self.condition_mapper.keys()))
            if rename_map:
                df_melted["Raw file"] = df_melted["Raw file"].replace(rename_map)

        df_melted["replicate"] = df_melted["Raw file"].map(self.condition_mapper)
        return pd.concat([df_melted, pd.get_dummies(df_melted["Raw file"])], axis=1)

    def _process_modifications(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Generate modified sequences using the modification parser.

        Parameters
        ----------
        df : pd.DataFrame
            Input DataFrame containing modification data.

        Returns
        -------
        pd.DataFrame
            DataFrame with processed modifications.
        """
        if self.modification_parser is not None:
            return self.modification_parser.convert_to_proforma(df, self.analysis_level)
        return df

    def _filter_zero_intensities(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Filter out rows with zero or negative intensities.

        Parameters
        ----------
        df : pd.DataFrame
            Input DataFrame containing intensity data.

        Returns
        -------
        pd.DataFrame
            DataFrame with zero/negative intensities removed.
        """
        zero_intensity_count = len(df[df["Intensity"] <= 0])
        if zero_intensity_count > 0:
            print(f"WARNING: {zero_intensity_count} rows with 0 intensity were removed.")
        return df[df["Intensity"] > 0]

    def _format_by_analysis_level(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Format DataFrame according to the analysis level.

        Parameters
        ----------
        df : pd.DataFrame
            Input DataFrame to be formatted.

        Returns
        -------
        pd.DataFrame
            Formatted DataFrame according to analysis level.
        """
        if self.analysis_level == "ion":
            if "proforma" in df.columns and "Charge" in df.columns:
                df["precursor ion"] = df["proforma"] + "/" + df["Charge"].astype(str)
            return df
        elif self.analysis_level == "peptidoform":
            if "proforma" in df.columns:
                df["peptidoform"] = df["proforma"]
            return df
        else:
            raise ValueError(f"Analysis level '{self.analysis_level}' not supported.")

    def convert_to_standard_format(self, df: pd.DataFrame) -> tuple[pd.DataFrame, Dict[int, List[str]]]:
        """
        Convert a software tool output into a generic format supported by the module.

        Steps:
        1. Validate and rename columns
        2. Create replicate mapping
        3. Filter decoys
        4. Fix column names
        5. Mark contaminants
        6. Process species information
        7. Handle data format (long vs short)
        8. Process modifications if needed
        9. Filter zero intensities
        10. Format based on analysis level

        Parameters
        ----------
        df : pd.DataFrame
            The input DataFrame to convert.

        Returns
        -------
        tuple[pd.DataFrame, Dict[int, List[str]]]
            The converted DataFrame and a dictionary mapping replicates to raw data.
        """
        df = self._validate_and_rename_columns(df)
        replicate_to_raw = self._create_replicate_mapping()
        df = self._filter_decoys(df)
        df = self._fix_colnames(df)
        df = self._mark_contaminants(df)
        df = self._process_species_information(df)
        df = self._process_modifications(df)
        df_melted = self._handle_data_format(df)
        df_melted = self._filter_zero_intensities(df_melted)
        return self._format_by_analysis_level(df_melted), replicate_to_raw


class ParseModificationSettings:
    """
    Settings for parsing modifications in protein data.

    Parameters
    ----------
    parse_settings : Dict[str, Any]
        Dictionary containing modification-specific parsing settings.
    """

    def __init__(self, parse_settings: Dict[str, Any]):
        """
        Initialize ParseModificationSettings.

        Parameters
        ----------
        parse_settings : Dict[str, Any]
            Dictionary containing modification-specific parsing settings.
        """
        self.modifications_mapper = parse_settings["modifications_parser"]["modification_dict"]
        self.modifications_isalpha = parse_settings["modifications_parser"]["isalpha"]
        self.modifications_isupper = parse_settings["modifications_parser"]["isupper"]
        self.modifications_before_aa = parse_settings["modifications_parser"]["before_aa"]
        self.modifications_pattern = parse_settings["modifications_parser"]["pattern"]
        self.modifications_pattern = rf"{self.modifications_pattern}"
        self.modifications_parse_column = parse_settings["modifications_parser"]["parse_column"]

    def convert_to_proforma(self, df: pd.DataFrame, analysis_level: str) -> tuple[pd.DataFrame, Dict[int, List[str]]]:
        """
        Convert modifications to ProForma format.

        Parameters
        ----------
        df : pd.DataFrame
            Input DataFrame containing modification data.
        analysis_level : str
            The level of analysis to perform.

        Returns
        -------
        tuple[pd.DataFrame, Dict[int, List[str]]]
            The converted DataFrame and a dictionary mapping replicates to raw data.
        """
        df["proforma"] = df[self.modifications_parse_column].apply(
            get_proforma_bracketed,
            before_aa=self.modifications_before_aa,
            isalpha=self.modifications_isalpha,
            isupper=self.modifications_isupper,
            pattern=self.modifications_pattern,
            modification_dict=self.modifications_mapper,
        )

        if analysis_level == "ion":
            try:
                df["precursor ion"] = df["proforma"] + "/" + df["Charge"].astype(str)
            except KeyError as e:
                raise KeyError(
                    "Not all columns required for making the precursor ion are available."
                    " Is the charge available in the input file?"
                ) from e

            return df

        elif analysis_level == "peptidoform":
            if "proforma" in df.columns:
                df["peptidoform"] = df["proforma"]
            return df


_NTERM_TAG = re.compile(r"^\[([^\]]+)\]")


def split_nterm_tags(proforma: str) -> tuple[List[str], str]:
    """
    Split the run of N-terminal modification tags off the front of a ProForma string.

    Three spellings are recognised, all unambiguously N-terminal: ``[A][B]-SEQ``,
    ``[A]-[B]-SEQ`` (what a ``[sequence_mapper]`` produces token by token) and ``[A]SEQ``.

    Parameters
    ----------
    proforma : str
        The ProForma string to split.

    Returns
    -------
    tuple[List[str], str]
        The tag bodies in written order (without their brackets), and the rest of the string.
    """
    tags: List[str] = []
    rest = proforma
    while True:
        match = _NTERM_TAG.match(rest)
        if match is None:
            break
        after = rest[match.end() :]
        # A leading tag is N-terminal only if its run is closed -- by the "-" ProForma puts
        # before the first residue, or by that residue itself. Anything else is handed back
        # untouched for Peptidoform to judge.
        if after.startswith("-"):
            tags.append(match.group(1))
            rest = after[1:]
        elif after.startswith("["):
            tags.append(match.group(1))
            rest = after
        elif after[:1].isupper():
            tags.append(match.group(1))
            return tags, after
        else:
            return [], proforma
    return tags, rest


def _resolve_modification_masses(peptidoform: Peptidoform) -> None:
    """
    Touch every modification mass the de novo scorer will need, so an unresolvable one fails here.

    ProForma allows name-based tags, so ``[Acetyl]`` (valid) and ``[not a modification]`` (junk)
    both parse; pyteomics resolves the mass only when asked, so the failure otherwise surfaces
    part-way through scoring. Covers the N-terminal group and every residue -- the positions
    `DenovoScores.convert_peptidoform` tokenises. The C-terminus is not tokenised, so it is
    deliberately skipped.

    Parameters
    ----------
    peptidoform : Peptidoform
        The peptidoform whose modification masses to resolve.

    Raises
    ------
    Exception
        Whatever the mass lookup raises (``KeyError``, ``PyteomicsError``, ...) when a tag
        cannot be resolved. The caller turns that into None.
    """
    for modification in peptidoform.properties["n_term"] or []:
        modification.mass
    for _, modifications in peptidoform:
        for modification in modifications or []:
            modification.mass


def parse_peptidoform_or_none(proforma: Any) -> Peptidoform | None:
    """
    Parse a ProForma string, returning None for anything that is not a real prediction.

    Three things make a row unusable and yield None: a blank sequence (``Peptidoform("")``
    parses as length 0 and would survive every later ``dropna`` with NaN scores), a tag run with
    no residues, and a modification whose mass cannot be resolved.

    N-terminal tags are rebuilt canonically. pyteomics 4.7.5 keeps only the LAST tag of
    ``[A]-[B]-SEQ`` and rejects both ``[A][B]-SEQ`` and ``[A]SEQ``, so stacked chemistry such as
    carbamylation plus ammonia loss silently lost a modification (-17.027 instead of +25.979)
    while the score length still came out right -- which is what made the loss invisible. The
    terminus is one token however many modifications sit on it, so keeping them all changes the
    mass and the token string, never a length.

    Parameters
    ----------
    proforma : Any
        The ProForma string to parse; anything blank or unparsable yields None.

    Returns
    -------
    Peptidoform | None
        The parsed peptidoform, or None if there is no usable prediction.
    """
    if not isinstance(proforma, str) or not proforma.strip():
        return None

    try:
        tags, rest = split_nterm_tags(proforma)
        if not tags:
            peptidoform = Peptidoform(proforma)
        else:
            if not rest:
                return None  # tags but no residues: "[UNIMOD:1]-" is not a prediction

            # Rebuild canonically rather than re-parse: the last tag goes through the normal
            # path, and the ones pyteomics would drop are prepended, each resolved by the same
            # parser on a throwaway single-residue peptidoform.
            peptidoform = Peptidoform(f"[{tags[-1]}]-{rest}")
            if len(tags) > 1:
                earlier = [Peptidoform(f"[{tag}]-X").properties["n_term"][0] for tag in tags[:-1]]
                peptidoform.properties["n_term"] = earlier + list(peptidoform.properties["n_term"])

        _resolve_modification_masses(peptidoform)
        return peptidoform
    except Exception:
        return None


# Longest per-residue score string accepted. A 100-residue peptide written at full float precision
# takes about 2,500 characters; the cap bounds the work any one cell of an uploaded file can cause.
MAX_SCORE_STRING_LENGTH = 16_384


def parse_score_string(scores: str) -> List[float]:
    """
    Parse a per-residue score string from a tool's output file into a list of floats.

    Tools write these scores as comma-separated numbers (mzTab ``opt_ms_run[1]_aa_scores``,
    DeepNovo, PointNovo), optionally inside square brackets (InstaNovo, PepNet). The text comes
    from an uploaded file, so it is split and converted directly and never evaluated as Python.

    Parameters
    ----------
    scores : str
        The score text, e.g. ``"0.98,0.97,0.95"`` or ``"[0.98, 0.97, 0.95]"``.

    Returns
    -------
    List[float]
        One float per comma-separated value; empty for ``"[]"``.

    Raises
    ------
    ValueError
        If the text is longer than `MAX_SCORE_STRING_LENGTH`, or any value is not a finite number.
    """
    if len(scores) > MAX_SCORE_STRING_LENGTH:
        raise ValueError(
            f"Amino-acid score text is {len(scores)} characters long, more than the "
            f"{MAX_SCORE_STRING_LENGTH} allowed: {scores[:60]!r}..."
        )
    text = scores.strip()
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1].strip()
    if not text:
        return []
    try:
        values = [float(value) for value in text.split(",")]
    except ValueError:
        values = None
    if values is None or not all(math.isfinite(value) for value in values):
        raise ValueError(
            f"Amino-acid scores must be comma-separated numbers, optionally in square brackets; got {scores[:60]!r}."
        )
    return values


class ParseSettingsDeNovo:
    #: Fraction of PSMs that may be dropped for unalignable scores before the conversion is
    #: refused outright. A handful of malformed rows is a tool quirk worth skipping; a large
    #: share means the scores and the peptidoform tokens do not correspond at all, and scoring
    #: whatever survives would publish a datapoint built on a silent subset of the submission.
    max_unscorable_fraction = 0.01

    def __init__(self, parse_settings: Dict[str, Any], parse_settings_module: Dict[str, Any]):
        self.mapper = parse_settings["mapper"]
        self.spectrum_id_mapper = parse_settings["spectrum_id_mapper"]
        self.sequence_mapper = parse_settings["sequence_mapper"]
        self.modification_parser = None
        self.analysis_level = "peptidoform"

    def extract_scan_id(self, spectrum_id: str) -> int:
        """
        Extract the scan ID from the spectrum ID string.

        Parameters
        ----------
        spectrum_id : str
            The input spectrum ID string.

        Returns
        -------
        int
            The extracted scan ID (a number).
        """
        scan_id_match = re.search(self.spectrum_id_mapper["pattern"], spectrum_id)
        if scan_id_match is None:
            raise ValueError(
                f"Scan id not found in the spectrum_id string {spectrum_id}."
                f" Spectrum id pattern is {self.spectrum_id_mapper['pattern']}."
            )

        scan_id = scan_id_match.group(1)
        return int(scan_id)

    def format_sequence(self, sequence: str) -> str:
        """
        Format the sequence string.

        Parameters
        ----------
        sequence : str
            The input sequence string.

        Returns
        -------
        str
            The formatted sequence string.
        """
        if not isinstance(sequence, str):
            return ""

        if "replacement_dict" in self.sequence_mapper:
            for key, value in self.sequence_mapper["replacement_dict"].items():
                sequence = sequence.replace(key, value)
        return sequence

    def format_scores(self, aa_scores: Any, peptidoform: Peptidoform, fix_aa_length: bool = True) -> List[float]:
        """
        Format the amino acid scores into a list of float numbers, one per scored position.

        Parameters
        ----------
        aa_scores : Any
            Per-position scores, either a list of floats or a string repr of one.
        peptidoform : Peptidoform
            The peptidoform the scores belong to, used to reconcile their length.
        fix_aa_length : bool
            Collapse surplus leading scores onto the N-terminal group. On by default: a length
            mismatch here surfaces later as "All arrays must be of the same length" from
            `collapse_aa_scores`.

        Returns
        -------
        List[float]
            The formatted list of scores.
        """
        if isinstance(aa_scores, str):
            aa_scores = parse_score_string(aa_scores)

        # A tool may report one score per N-terminal modification, while ProteoBench scores the
        # N-terminal group as a single position. Collapse the surplus leading scores into their
        # mean, keyed on the length difference rather than on the modification's identity.
        # Tuples count as well as lists, since a loader may hand over already-parsed scores.
        if fix_aa_length and isinstance(aa_scores, (list, tuple)):
            surplus = len(aa_scores) - self.get_length_peptidoform_with_nterm(peptidoform)
            if surplus > 0 and peptidoform.properties["n_term"]:
                aa_scores = [float(np.mean(aa_scores[: surplus + 1]))] + list(aa_scores[surplus + 1 :])

        return aa_scores

    def add_modification_parser(self, parser: ParseModificationSettings):
        self.modification_parser = parser

    def drop_unparseable_rows(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Parse each prediction into a peptidoform, and set aside the rows that have none.

        A blank prediction is the tool declining to sequence the spectrum. A prediction that is
        written but cannot be parsed is different: the tool did sequence it, and the submitter
        should know that ProteoBench could not read the result. Both kinds of row leave the
        frame here, so after the ground-truth join both count as "no prediction" in the metrics
        (out of the precision denominator, lowering coverage). The unparseable ones are logged
        with examples and recorded in `unparseable_predictions`, from which
        `mark_prediction_status` labels them and the datapoint reports how many there were.

        Parameters
        ----------
        df : pd.DataFrame
            Standard-format frame with ``spectrum_id`` and ``proforma`` columns.

        Returns
        -------
        pd.DataFrame
            The rows whose prediction parsed, with a ``peptidoform`` column.
        """
        df = df.copy()
        df["peptidoform"] = df["proforma"].apply(parse_peptidoform_or_none)
        blank = df["proforma"].apply(lambda text: not isinstance(text, str) or not text.strip())
        unparseable = df["peptidoform"].isna() & ~blank
        self.unparseable_predictions = dict(zip(df.loc[unparseable, "spectrum_id"], df.loc[unparseable, "proforma"]))

        n_unparseable = int(unparseable.sum())
        if n_unparseable:
            examples = "; ".join(repr(text) for text in df.loc[unparseable, "proforma"].head(3))
            logging.warning(
                "%d of %d predictions (%.2f%%) could not be parsed as ProForma and are scored as if the "
                "tool had made no prediction for those spectra. Examples: %s.",
                n_unparseable,
                len(df),
                100 * n_unparseable / len(df),
                examples,
            )
        return df[df["peptidoform"].notna()]

    def mark_prediction_status(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Label every ground-truth spectrum with what became of the tool's prediction for it.

        Adds ``prediction_status``: ``scored`` (a prediction that is evaluated), ``unparseable``
        (written but not valid ProForma), ``unscorable`` (parsed, but its per-residue scores do
        not line up with its residues), or ``no prediction``. Adds ``unscored_prediction``, the
        prediction as submitted, for the unparseable and unscorable rows. Neither column changes
        how a row is scored.

        Parameters
        ----------
        df : pd.DataFrame
            The frame after the ground-truth join.

        Returns
        -------
        pd.DataFrame
            The frame with the two columns added.
        """
        df["prediction_status"] = np.where(df["peptidoform"].notna(), "scored", "no prediction")
        df["unscored_prediction"] = None
        for status, predictions in (
            ("unscorable", getattr(self, "unscorable_predictions", {})),
            ("unparseable", getattr(self, "unparseable_predictions", {})),
        ):
            rows = df["peptidoform"].isna() & df["spectrum_id"].isin(list(predictions))
            df.loc[rows, "prediction_status"] = status
            df.loc[rows, "unscored_prediction"] = df.loc[rows, "spectrum_id"].map(predictions)
        return df

    def drop_unscorable_rows(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Drop rows whose scores cannot be lined up with their peptidoform's scored positions.

        The last gate before scoring. `collapse_aa_scores` flattens ``aa_scores`` against
        per-token match arrays and raises "All arrays must be of the same length" if any single
        row disagrees, losing a whole run over a handful of rows. `format_scores` has already
        reconciled the one reconcilable cause (a score per N-terminal modification), so anything
        still mismatched is a genuine fault in the tool's output -- too few scores, or a surplus
        stacking cannot explain. Such rows are dropped and counted, never padded to the expected
        length, which would invent scores.

        Dropping is only safe while it stays rare. Past `max_unscorable_fraction` the scores and
        the tokens do not correspond at all, and scoring the remainder would publish a datapoint
        silently built on part of the submission -- so the conversion is refused instead.

        Parameters
        ----------
        df : pd.DataFrame
            Standard-format frame with ``peptidoform`` and ``aa_scores`` columns.

        Returns
        -------
        pd.DataFrame
            The frame without the unscorable rows.

        Raises
        ------
        ValueError
            If more than `max_unscorable_fraction` of the PSMs cannot be aligned.
        """
        expected = df["peptidoform"].apply(self.get_length_peptidoform_with_nterm)
        supplied = df["aa_scores"].apply(lambda scores: len(scores) if hasattr(scores, "__len__") else -1)
        scorable = supplied == expected
        self.unscorable_predictions = (
            dict(zip(df.loc[~scorable, "spectrum_id"], df.loc[~scorable, "proforma"]))
            if {"spectrum_id", "proforma"} <= set(df.columns)
            else {}
        )

        n_dropped = int((~scorable).sum())
        if not n_dropped:
            return df

        examples = "; ".join(
            f"{peptidoform.proforma} ({n_supplied if n_supplied >= 0 else 'no'} scores,"
            f" {n_expected} scored positions)"
            for peptidoform, n_supplied, n_expected in zip(
                df.loc[~scorable, "peptidoform"].head(3),
                supplied[~scorable].head(3),
                expected[~scorable].head(3),
            )
        )
        message = (
            f"The amino-acid scores could not be lined up with the peptidoform tokens for "
            f"{n_dropped} of {len(df)} PSMs ({n_dropped / len(df):.1%}): the number of scores "
            f"reported does not match the number of scored positions, so there is no way to tell "
            f"which score belongs to which position. Examples: {examples}."
        )

        if n_dropped > self.max_unscorable_fraction * len(df):
            logging.error(
                "%s This is more than %.1f%% of the submission, so the scores and the tokens do "
                "not correspond at all rather than a few rows being malformed. Refusing to score "
                "the remainder, which would report metrics computed on a silent subset of the "
                "data. Check that the per-residue score column holds one score per residue (plus "
                "one for a modified N-terminus) for every PSM.",
                message,
                self.max_unscorable_fraction * 100,
            )
            raise ValueError(message)

        logging.warning("%s Those PSMs were dropped; the rest were scored normally.", message)
        return df[scorable]

    def fill_missing_aa_scores(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Fill in per-residue scores wherever the tool did not report any.

        A column that is present but empty counts as not provided: InstaNovo's diffusion and
        refinement paths emit ``token_log_probs`` as an empty field on every row, and testing
        only for the column's presence left those rows holding a NaN that no later step can use.
        Filled per row rather than per column, so a file that supplies scores for only some of
        its PSMs is handled the same way.

        Parameters
        ----------
        df : pd.DataFrame
            Frame with ``peptidoform`` and ``score`` columns, and optionally ``aa_scores``.

        Returns
        -------
        pd.DataFrame
            The frame with ``aa_scores`` populated wherever a peptide score allowed it.
        """
        if "aa_scores" not in df.columns:
            df["aa_scores"] = self.broadcast_peptide_score(df)
            return df

        missing = df["aa_scores"].apply(
            lambda scores: scores is None
            or (isinstance(scores, float) and np.isnan(scores))
            or (isinstance(scores, str) and not scores.strip())
        )
        if missing.any():
            # An all-missing column arrives as a float (or string) dtype that cannot hold lists;
            # assigning into it raises "could not convert ... for dtype 'float64'" under pandas 3.
            df["aa_scores"] = df["aa_scores"].astype(object)
            df.loc[missing, "aa_scores"] = self.broadcast_peptide_score(df[missing])
        return df

    def broadcast_peptide_score(self, df: pd.DataFrame) -> pd.Series:
        """
        Spread each row's peptide-level score across its scored positions.

        The stand-in for tools that report no per-residue confidence. A row whose peptide score
        is itself missing gets no scores at all: a list of NaN would have the right length and
        the wrong meaning, and `drop_unscorable_rows` should see it for what it is.

        Parameters
        ----------
        df : pd.DataFrame
            Frame with ``peptidoform`` and ``score`` columns.

        Returns
        -------
        pd.Series
            One list of scores per row, or None where the peptide score is missing.
        """

        def broadcast(row):
            if pd.isna(row["score"]):
                return None
            return [row["score"]] * self.get_length_peptidoform_with_nterm(row["peptidoform"])

        return df.apply(broadcast, axis=1)

    def get_length_peptidoform_with_nterm(self, peptidoform: Peptidoform):
        """
        Number of scored positions in a peptidoform: one per residue, plus one for the
        N-terminus if it carries any modification at all.

        The N-terminal group counts **once**, however many modifications are stacked on it,
        because that is how `DenovoScores.convert_peptidoform` tokenizes it: one ``("", n_mod)``
        token holding the whole ``n_term`` list. Counting per modification instead makes this
        disagree with the per-token match arrays, and `collapse_aa_scores` then raises
        "All arrays must be of the same length".

        Parameters
        ----------
        peptidoform : Peptidoform
            The peptidoform to measure.

        Returns
        -------
        int
            Residue count, plus one if the N-terminus is modified.
        """
        if not peptidoform.properties["n_term"]:
            return len(peptidoform)
        return len(peptidoform) + 1

    def add_features(self, df: pd.DataFrame):
        columns_to_keep_gt = [
            "spectrum_id",
            "peptidoform",
            "peptidoform_ground_truth",
            "proforma",
            "precursor_mz",
            "retention_time",
            "title",
            "score",
            "aa_scores",
            ### FEATURES
            # 1. MFR
            "missing_frag_sites",
            "missing_frag_pct",
            # 2. Explained intensity
            "explained_y_pct",
            "explained_b_pct",
            "explained_by_pct",
            "explained_all_pct",
            # 3. peptide length
            "peptide_length",
            # 4. cosine similarity with MS2PIP
            "cos",
            "cos_ionb",
            "cos_iony",
            "spec_pearson",
            "dotprod",
            ### PTM-features
            # GT
            "M-Oxidation",
            "Q-Deamidation",
            "N-Deamidation",
            "N-term Acetylation",
            "N-term Carbamylation",
            "N-term Ammonia-loss",
            # Predicted
            "M-Oxidation (denovo)",
            "Q-Deamidation (denovo)",
            "N-Deamidation (denovo)",
            "N-term Acetylation (denovo)",
            "N-term Carbamylation (denovo)",
            "N-term Ammonia-loss (denovo)",
            ### SPECIES
            "collection",
        ]

        # PTM-features
        df["M-Oxidation"] = df.peptidoform_ground_truth.apply(lambda x: "M[UNIMOD:35]" in x)
        df["Q-Deamidation"] = df.peptidoform_ground_truth.apply(lambda x: "Q[UNIMOD:7]" in x)
        df["N-Deamidation"] = df.peptidoform_ground_truth.apply(lambda x: "N[UNIMOD:7]" in x)
        df["N-term Acetylation"] = df.peptidoform_ground_truth.apply(lambda x: "[UNIMOD:1]-" in x)
        df["N-term Carbamylation"] = df.peptidoform_ground_truth.apply(lambda x: "[UNIMOD:5]-" in x)
        df["N-term Ammonia-loss"] = df.peptidoform_ground_truth.apply(lambda x: "[UNIMOD:385]-" in x)

        df["M-Oxidation (denovo)"] = df.peptidoform.apply(
            lambda x: "M[UNIMOD:35]" in x.modified_sequence if isinstance(x, Peptidoform) else None
        )
        df["Q-Deamidation (denovo)"] = df.peptidoform.apply(
            lambda x: "Q[UNIMOD:7]" in x.modified_sequence if isinstance(x, Peptidoform) else None
        )
        df["N-Deamidation (denovo)"] = df.peptidoform.apply(
            lambda x: "N[UNIMOD:7]" in x.modified_sequence if isinstance(x, Peptidoform) else None
        )
        df["N-term Acetylation (denovo)"] = df.peptidoform.apply(
            lambda x: "[UNIMOD:1]-" in x.modified_sequence if isinstance(x, Peptidoform) else None
        )
        df["N-term Carbamylation (denovo)"] = df.peptidoform.apply(
            lambda x: "[UNIMOD:5]-" in x.modified_sequence if isinstance(x, Peptidoform) else None
        )
        df["N-term Ammonia-loss (denovo)"] = df.peptidoform.apply(
            lambda x: "[UNIMOD:385]-" in x.modified_sequence if isinstance(x, Peptidoform) else None
        )

        df["peptidoform_ground_truth"] = df.peptidoform_ground_truth.apply(
            lambda x: Peptidoform(Peptidoform(x).modified_sequence)
        )  # Removing precursor charge from peptidoform

        # Peptide length
        df["peptide_length"] = df.peptidoform_ground_truth.apply(lambda x: self.get_length_peptidoform_with_nterm(x))

        return df[columns_to_keep_gt]

    def convert_to_standard_format(self, df: pd.DataFrame) -> tuple[pd.DataFrame, Dict[int, List[str]]]:
        """
        Convert a software tool output into a generic format supported by the module.

        Parameters
        ----------
        df : pd.DataFrame
            The input DataFrame to convert.

        Returns
        -------
        tuple[pd.DataFrame, Dict[int, List[str]]]
            The converted DataFrame and a dictionary mapping replicates to raw data.
        """
        # TODO: Add functionality/steps in docstring.
        if not all(k in df.columns for k in self.mapper.keys()):
            raise ValueError(
                f"Columns {set(self.mapper.keys()).difference(set(df.columns))} not found in input dataframe."
                " Please check input file and selected de novo tool."
            )

        df = df.rename(columns=self.mapper, inplace=False)

        if self.spectrum_id_mapper:
            df["spectrum_id"] = df["spectrum_id"].apply(self.extract_scan_id)

        if self.sequence_mapper:
            df["sequence"] = df["sequence"].apply(self.format_sequence)

        if self.modification_parser is not None:
            df = self.modification_parser.convert_to_proforma(df, self.analysis_level)
        else:
            df["proforma"] = df["sequence"]

        if "proforma" in df.columns:
            df = self.drop_unparseable_rows(df)

        # If AA scores are not provided, simulate them from peptide score. A column that is
        # present but empty counts as not provided: InstaNovo's diffusion and refinement paths
        # emit `token_log_probs` as an empty field on every row, and testing only for the
        # column's presence left those rows with a NaN that no later step can use. Done per row
        # rather than per column so a file that supplies scores for only some of its PSMs is
        # handled the same way.
        df = self.fill_missing_aa_scores(df)

        df["aa_scores"] = df.apply(lambda x: self.format_scores(x["aa_scores"], x["peptidoform"]), axis=1)
        df = self.drop_unscorable_rows(df)

        columns_to_keep = ["spectrum_id", "proforma", "peptidoform", "score", "aa_scores"]
        df = df[columns_to_keep]

        # Load ground truth PSMs
        # Determine the path to the ground truth file
        if os.path.isfile(os.path.join(GROUND_TRUTH_DIR_SERVER, GROUND_TRUTH_FILENAME)):
            ground_truth_path = os.path.join(GROUND_TRUTH_DIR_SERVER, GROUND_TRUTH_FILENAME)
        elif os.path.isfile(os.path.join(GROUND_TRUTH_DIR_LOCAL_DENOVO, GROUND_TRUTH_FILENAME)):
            ground_truth_path = os.path.join(GROUND_TRUTH_DIR_LOCAL_DENOVO, GROUND_TRUTH_FILENAME)
        else:
            # Download from server URL
            from proteobench.utils.server_io import download_file

            ground_truth_path = os.path.join(GROUND_TRUTH_DIR_LOCAL_DENOVO, GROUND_TRUTH_FILENAME)
            download_file(GROUND_TRUTH_URL, ground_truth_path)

        df_ground_truth = pd.read_csv(ground_truth_path, compression="gzip")

        df = pd.merge(df_ground_truth, df, on=["spectrum_id"], how="left", suffixes=("_ground_truth", ""))
        df = self.add_features(df=df)
        df = self.mark_prediction_status(df)

        return df


class ParseSettingsEntrapment:
    """
    Structure that contains all the parameters used to parse
    the given benchmark run output depending on the software tool used.

    Parameters
    ----------
    parse_settings : Dict[str, Any]
        The settings for parsing, typically loaded from a TOML file.
    parse_settings_module : Dict[str, Any]
        Module-specific settings, typically loaded from a TOML file.
    """

    def __init__(self, parse_settings: Dict[str, Any], parse_settings_module: Dict[str, Any]):
        """
        Initialize the ParseSettings object with the parameters from the TOML files.

        Parameters
        ----------
        parse_settings : Dict[str, Any]
            The settings for parsing, typically loaded from a TOML file.
        parse_settings_module : Dict[str, Any]
            Module-specific settings, typically loaded from a TOML file.
        """
        self.mapper = parse_settings["mapper"]
        self.run_mapper = parse_settings["run_mapper"]
        self.decoy_flag = parse_settings["general"]["decoy_flag"]
        self.modification_parser = None

        # Regex pattern for cleaning run names (strips extensions, suffixes, paths)
        # Can be overridden per-tool in the TOML [general] section
        cleanup_pattern = parse_settings["general"].get("run_name_cleanup", "")
        if cleanup_pattern:
            try:
                self._run_name_cleanup = re.compile(cleanup_pattern)
            except re.error as exc:
                raise ValueError(
                    f"Invalid regex in [general].run_name_cleanup: {cleanup_pattern!r}. "
                    f"Please fix the pattern in the TOML configuration. Details: {exc}"
                ) from exc
        else:
            # Default: strip common MS file extensions and known suffixes
            self._run_name_cleanup = re.compile(r"(?:\.mzML\.gz|\.mzML|\.raw|\.RAW|\.d|\.wiff|_uncalibrated)$")

        # Normalize the condition_mapper and run_mapper keys using the same cleanup
        # so that keys like "file.mzML" and column names like "file.mzML" both
        # resolve to "file" after cleaning (see #827, #876)
        self.run_mapper = {self._clean_run_name(k): v for k, v in self.run_mapper.items()}

    def _clean_run_name(self, name: str) -> str:
        """
        Clean a run/file name by removing extensions and known suffixes.

        Strips path prefixes (e.g., ``/path/to/file.mzML`` -> ``file``)
        and applies the run_name_cleanup regex to remove extensions like
        ``.raw``, ``.mzML``, ``.mzML.gz``, ``.d``, ``.wiff``, and
        tool-specific suffixes like ``_uncalibrated`` (FragPipe DIA-NN, see #827).

        Parameters
        ----------
        name : str
            The raw file name or column name to clean.

        Returns
        -------
        str
            The cleaned name.
        """
        if not isinstance(name, str):
            return name
        # Strip path prefix (some tools include full paths)
        name = name.replace("\\", "/")
        if "/" in name:
            name = name.rsplit("/", 1)[-1]
        # Apply the cleanup regex
        name = self._run_name_cleanup.sub("", name)
        return name

    def _validate_and_rename_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Validate and rename columns according to the mapper.

        Parameters
        ----------
        df : pd.DataFrame
            Input DataFrame with original column names.

        Returns
        -------
        pd.DataFrame
            DataFrame with validated and renamed columns.
        """
        if not all(k in df.columns for k in self.mapper.keys()):
            raise ValueError(
                f"Columns {set(self.mapper.keys()).difference(set(df.columns))} not found in input dataframe."
                " Please check input file and selected software tool."
            )
        return df.rename(columns=self.mapper)

    def add_modification_parser(self, parser: ParseModificationSettings):
        """
        Add a modification parser to the settings.

        Parameters
        ----------
        parser : object
            The modification parser to add.
        """
        self.modification_parser = parser

    def _process_modifications(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Standardize the modified sequence column to ProForma-style bracket notation.

        Tools report modifications differently (e.g. DIA-NN/FragPipe use
        ``M(UniMod:35)``, AlphaDIA already reports ``M[Oxidation]``). The
        entrapment mapping file is keyed on the bracketed, human-readable form
        (e.g. ``M[Oxidation]``, ``C[Carbamidomethyl]``), so tools with a
        ``[modifications_parser]`` section have their modified-sequence column
        rewritten into that same notation before mapping. Tools without a
        modification parser (i.e. already reporting that notation natively)
        are left untouched.

        Parameters
        ----------
        df : pd.DataFrame
            Input DataFrame containing the modified sequence column.

        Returns
        -------
        pd.DataFrame
            DataFrame with the modified sequence column standardized.
        """
        if self.modification_parser is None:
            return df

        mp = self.modification_parser
        df[mp.modifications_parse_column] = df[mp.modifications_parse_column].apply(
            get_proforma_bracketed,
            before_aa=mp.modifications_before_aa,
            isalpha=mp.modifications_isalpha,
            isupper=mp.modifications_isupper,
            pattern=mp.modifications_pattern,
            modification_dict=mp.modifications_mapper,
        )
        return df

    def convert_to_standard_format(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Convert a software tool output into a generic format supported by the module.

        Steps:
        1. Validate and rename columns
        2. Create replicate mapping
        3. Filter decoys
        4. Fix column names
        5. Mark contaminants
        6. Process species information
        7. Handle data format (long vs short)
        8. Process modifications if needed
        9. Format based on analysis level

        Parameters
        ----------
        df : pd.DataFrame
            The input DataFrame to convert.

        Returns
        -------
        pd.DataFrame
            The converted DataFrame.
        """
        df = self._validate_and_rename_columns(df)
        # replicate_to_raw = self._create_replicate_mapping()
        # df = self._filter_decoys(df)
        # df = self._fix_colnames(df)
        # df = self._mark_contaminants(df)
        # df = self._process_species_information(df)
        df = self._process_modifications(df)
        # df_melted = self._handle_data_format(df)
        # df_melted = self._filter_zero_intensities(df_melted)
        return df  # self._format_by_analysis_level(df_melted), replicate_to_raw


MODULE_TO_CLASS = {
    "quant_lfq_DDA_ion_Astral": ParseSettingsQuant,
    "quant_lfq_DDA_ion_QExactive": ParseSettingsQuant,
    "quant_lfq_DDA_peptidoform": ParseSettingsQuant,
    "quant_lfq_DIA_ion_AIF": ParseSettingsQuant,
    "quant_lfq_DIA_ion_diaPASEF": ParseSettingsQuant,
    "quant_lfq_DIA_ion_lowinput": ParseSettingsQuant,
    "quant_lfq_DIA_ion_Astral": ParseSettingsQuant,
    "denovo_DDA_HCD": ParseSettingsDeNovo,
    "quant_lfq_DIA_ion_ZenoTOF": ParseSettingsQuant,
    "quant_lfq_DIA_ion_plasma": ParseSettingsQuant,
    "entrapment_DIA_ion_Astral": ParseSettingsEntrapment,
    "quant_lfq_DIA_ion_Astral_lowinput": ParseSettingsQuant,
    "quant_lfq_DIA_ion_timsTOF_lowinput": ParseSettingsQuant,
}
