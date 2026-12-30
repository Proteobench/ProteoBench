"""
Functionality to parse FragPipe .workflow parameter files.

FragPipe has a text based parameter file format which
separates parameters and their value using an equal sign. Optional comments are
expressed with a hash sign.

Two layouts are supported:

* FragPipe 24 and earlier: DIA quantification is switched on with ``diann.run-dia-nn``, the
  DIA-NN q-value is ``diann.q-value``, the Philosopher FDR thresholds are flags in
  ``phi-report.filter`` and the precursor m/z range is derived from
  ``msfragger.misc.fragger.digest-mass-lo/hi``.
* FragPipe 25 and later: DIA quantification is switched on with ``dia.run-dia-quant`` and runs
  either FragDIA (``fragdia.run-fragdia``) or DIA-NN (``diann.run-diann``); the Philosopher FDR
  thresholds have their own keys (``phi-report.psm-fdr`` etc.) and the precursor m/z range is
  ``msfragger.misc.fragger.precursor-mz-lo/hi``.

The layout is chosen by key presence: a workflow holding ``diann.run-dia-nn`` is parsed as before
FragPipe 25 was supported, except for the quantification method: IonQuant was not reported and the
label of the DIA-NN strategy was wrong.
"""

from __future__ import annotations

import logging
import math
import os
import pathlib
import re
import shlex
from collections import namedtuple
from io import BytesIO
from typing import Any, List

import pandas as pd

from proteobench.io.params import (
    _AUTO_CALIBRATION_LABEL,
    ProteoBenchParameters,
    format_modification,
    load_modification_dict,
    lookup_modification_name,
)

logger = logging.getLogger(__name__)

Parameter = namedtuple("Parameter", ["name", "value", "comment"])

VERSION_NO_PATTERN = r"MSFragger-(.+)\.jar"

# "# <Tool> version <version>" lines of the "# Version info:" block a saved FragPipe workflow starts with.
# The version is the rest of the line: some have several words, e.g. "# DIA-NN version 1.8.2 beta 8".
VERSION_LINE_PATTERN = re.compile(r"^#\s*(?P<tool>\S.*?)\s+version\s+(?P<version>\S.*?)\s*$")

# Version strings FragPipe writes for a tool that is not installed.
MISSING_VERSIONS = frozenset({"n/a", "na", "null", "none", ""})

# Header of FragPipe 22 and earlier workflows: "# FragPipe (22.0) runtime properties".
HEADER_VERSION_PATTERN = r"FragPipe(?:Plus)? \((\d+\.\d+.*)\)"

# diann.quantification-strategy-2 index -> label shown in the DIA-NN panel. FragPipe uses this
# setting with DIA-NN 1.9 and later.
DIANN_QUANTIFICATION_STRATEGY_2 = {
    0: "Legacy (direct)",
    1: "QuantUMS (high accuracy)",
    2: "QuantUMS (high precision)",
}

# diann.quantification-strategy index (0-based, in every FragPipe version) -> label shown in the
# DIA-NN panel. FragPipe uses this setting instead of diann.quantification-strategy-2 with DIA-NN
# older than 1.9.
DIANN_QUANTIFICATION_STRATEGY = {
    0: "Any LC (high accuracy)",
    1: "Any LC (high precision)",
    2: "Robust LC (high accuracy)",
    3: "Robust LC (high precision)",
}

# First DIA-NN version for which FragPipe uses diann.quantification-strategy-2 (QuantUMS).
DIANN_QUANTUMS_VERSION = (1, 9)

# DIA-NN version in the path of the DIA-NN binary, e.g. "tools/diann/1.8.2_beta_8/windows/DiaNN.exe"
# or "DIA-NN/2.6.1/diann.exe". FragPipe 22 and earlier do not write a "# DIA-NN version" line.
DIANN_PATH_VERSION_PATTERN = re.compile(r"[\\/]dia-?nn[\\/]+(\d[^\\/]*)[\\/]", re.IGNORECASE)

# DIA-NN bundled with FragPipe 20 to 24, assumed when the workflow does not tell the version. Earlier
# FragPipe versions bundle an older DIA-NN, which uses the same setting.
DIANN_BUNDLED_VERSION = "1.8.2 beta 8"

# Quantification method reported when IonQuant does the label-free quantification (DDA).
IONQUANT_QUANTIFICATION = "IonQuant"

# FragPipe 25: where the spectral library searched by the DIA quantification step comes from.
LIBRARY_USER = "User defined speclib"
LIBRARY_PREDICTED = "FragCast"
LIBRARY_TRANSFER_LEARNING = "FragCast (transfer learning)"
LIBRARY_EMPIRICAL = "Empirical (MSFragger-DIA)"

# FragPipe 25: protein inference reported when FragDIA quantifies. FragPipe runs FragDIA with
# "--protein-inference 1" unless fragdia.cmd-opts sets that flag.
FRAGDIA_PROTEIN_INFERENCE = "FragDIA"

# FragPipe 25: protein inference reported when DIA-NN quantifies with diann.redo-protein-inference=true.
# FragPipe then gives DIA-NN the FASTA (--fasta) so that DIA-NN infers the protein groups, and adds
# --relaxed-prot-inf for DIA-NN older than 2.0; with the setting off it passes --no-prot-inf.
DIANN_PROTEIN_INFERENCE = "DIA-NN"
DIANN_RELAXED_PROTEIN_INFERENCE = "DIA-NN (relaxed)"

# First DIA-NN version FragPipe runs without --relaxed-prot-inf.
DIANN_NO_RELAXED_PROTEIN_INFERENCE_VERSION = (2, 0)

# FragPipe enzymes whose missed cleavages MSFragger does not count: "nonspecific" (any subsequence)
# and "nocleavage" (each sequence as a whole, e.g. peptide-level FASTA entries). FragPipe defines
# both with the cut residues "@", as it does a custom enzyme that does not cleave.
NON_CLEAVING_ENZYMES = frozenset({"nonspecific", "nocleavage"})
NON_CLEAVING_CUT = "@"

# msfragger.num_enzyme_termini of FragPipe's "Cleavage: NONSPECIFIC": MSFragger then digests
# nonspecifically, whichever enzyme is named.
NONSPECIFIC_ENZYME_TERMINI = "0"

# ponytail: the mods section is identical in every FragPipe TOML, so read one copy.
MODIFICATION_DICT = load_modification_dict("Quant/lfq/DDA/ion/QExactive/parse_settings_fragpipe.toml")
MASS_TOLERANCE = 0.001
# MSFragger variable-mod sites: optional terminus prefix + residue letter, ^ (any residue) or * (any)
FRAGGER_SITE = re.compile(r"([nc\[\]]?)([A-Z^*])")
FRAGGER_TERMINUS = {"n": "N-term", "c": "C-term", "[": "Protein N-term", "]": "Protein C-term"}


def _lookup_mod_name(mass: float, residue: str | None = None) -> str | None:
    """
    Look up a modification name by mass shift (and residue, if given) in the FragPipe parse-settings TOML.

    Parameters
    ----------
    mass : float
        The mass shift.
    residue : str, optional
        The modified residue, to match residue-specific keys such as ``-17.026548@C``.

    Returns
    -------
    str or None
        The modification name, or None when no known modification has this mass.
    """
    return lookup_modification_name(mass, MODIFICATION_DICT, MASS_TOLERANCE, residue)


def _parse_fixed_mods(raw: str) -> str:
    """
    Parse MSFragger fixed modifications string into ProForma-like format.

    Input format: ``mass,residue_description,active,num_sites`` entries separated by ``; ``.
    Example: ``57.02146,C (cysteine),true,-1``

    Parameters
    ----------
    raw : str
        The ``msfragger.table.fix-mods`` value.

    Returns
    -------
    str
        The active non-zero modifications, e.g. ``C[Carbamidomethyl]``, separated by ``, ``.
    """
    if not raw or not raw.strip():
        return ""
    results = []
    for entry in raw.split("; "):
        parts = entry.strip().split(",", 3)
        if len(parts) < 3:
            continue
        mass_str, residue_desc, active = parts[0].strip(), parts[1].strip(), parts[2].strip()
        if active != "true":
            continue
        mass = float(mass_str)
        if abs(mass) < MASS_TOLERANCE:
            continue
        residue_match = re.match(r"^([A-Z])\s*\(", residue_desc)
        if residue_match:
            residue = residue_match.group(1)
        elif "N-Term" in residue_desc:
            residue = "Protein N-term" if "Protein" in residue_desc else "N-term"
        elif "C-Term" in residue_desc:
            residue = "Protein C-term" if "Protein" in residue_desc else "C-term"
        else:
            residue = residue_desc
        mod_name = _lookup_mod_name(mass, residue) or mass_str.strip()
        results.append(f"{residue}[{mod_name}]")
    return ", ".join(results)


def _parse_variable_mods(raw: str) -> str:
    """
    Parse MSFragger variable modifications string into ProForma-like format.

    Input format: ``mass,residue,active,max_occurrences`` entries separated by ``; ``.
    MSFragger site codes: a residue letter, or ``n``/``c`` (peptide N/C-term) and ``[``/``]``
    (protein N/C-term) followed by a residue or ``^`` (any residue), e.g. ``[^``, ``nQnC``, ``c^``.

    Parameters
    ----------
    raw : str
        The ``msfragger.table.var-mods`` value.

    Returns
    -------
    str
        The active non-zero modifications, e.g. ``M[Oxidation], N-term[Acetyl]``, separated by ``, ``.
    """
    if not raw or not raw.strip():
        return ""
    results = []
    for entry in raw.split("; "):
        parts = entry.strip().split(",", 3)
        if len(parts) < 3:
            continue
        mass_str, residue_field, active = parts[0].strip(), parts[1].strip(), parts[2].strip()
        if active != "true":
            continue
        mass = float(mass_str)
        if abs(mass) < MASS_TOLERANCE:
            continue
        tokens = FRAGGER_SITE.findall(residue_field)
        if "".join(prefix + res for prefix, res in tokens) != residue_field:
            results.append(format_modification(residue_field, _lookup_mod_name(mass) or mass_str))
            continue
        for prefix, res in tokens:
            residue = None if res in "^*" else res
            name = _lookup_mod_name(mass, residue) or mass_str
            if not prefix:
                results.append(f"{res}[{name}]")
            elif residue:
                results.append(f"{FRAGGER_TERMINUS[prefix]} {residue}[{name}]")
            else:
                results.append(f"{FRAGGER_TERMINUS[prefix]}[{name}]")
    return ", ".join(results)


def parse_phi_report_filters(phi_report_cmd: str) -> tuple[float, float, float]:
    """
    Parse the filters from the phi-report command string.

    Parameters
    ----------
    phi_report_cmd : str
        The command string from the phi-report filter.

    Returns
    -------
    tuple of (float, float, float)
        A tuple containing the PSM, peptide, and protein FDR values.
    """
    # Define default FDR values
    default_fdr = 0.01

    # Define regex patterns for FDR values
    fdr_patterns = {
        "psm": r"--psm\s+(\d+\.\d+)",
        "peptide": r"--pep\s+(\d+\.\d+)",
        "protein": r"--prot\s+(\d+\.\d+)",
    }

    # Extract FDR values using regex
    fdr_values = {
        key: float(match.group(1)) if (match := re.search(pattern, phi_report_cmd)) else default_fdr
        for key, pattern in fdr_patterns.items()
    }

    return fdr_values["psm"], fdr_values["peptide"], fdr_values["protein"]


def parse_params(l_of_str: List[str], sep: str = " = ") -> List[Parameter]:
    """
    Parse the FragPipe parameter file and return a list of Parameter objects.

    Parameters
    ----------
    l_of_str : List[str]
        The lines of the FragPipe parameter file as a list of strings.
    sep : str, optional
        The separator between parameter names and values. Default is " = ".

    Returns
    -------
    List[Parameter]
        A list of Parameter namedtuples containing the parameter name, value, and any comment.
    """
    data = []
    for line in l_of_str:
        line = line.strip()
        logger.debug(line)
        if line.startswith("#"):
            continue  # Skip comments
        if not line:
            continue  # Skip empty lines
        if "#" in line:  # Handle lines with inline comments
            res = line.split("#")
            if len(res) == 1:
                comment = res[0]
                data.append(Parameter(None, None, comment.strip()))
                continue
            param, comment = [x.strip() for x in res]
        else:
            param = line
            comment = None
        res = param.strip().split(sep, maxsplit=1)
        if len(res) == 1:
            param = res[0].strip()
            data.append(Parameter(param, None, comment))
            continue
        param, value = [x.strip() for x in res]
        data.append(Parameter(param, value, comment))
    return data


def read_workflow_lines(file: Any) -> list[str]:
    """
    Read a FragPipe workflow and return its lines.

    Parameters
    ----------
    file : file-like, bytes, str or os.PathLike
        A binary or text file-like object (such as an uploaded file or ``BytesIO``), the file
        content as bytes, or a path to the workflow file.

    Returns
    -------
    list of str
        The lines of the workflow, without line terminators.
    """
    if hasattr(file, "read"):
        content = file.read()
    elif isinstance(file, (bytes, bytearray)):
        content = bytes(file)
    else:
        with open(file, "rb") as f:
            content = f.read()
    if isinstance(content, (bytes, bytearray)):
        content = bytes(content).decode("utf-8-sig")
    return content.splitlines()


def parse_version_info(lines: List[str]) -> dict[str, str]:
    """
    Parse the tool versions FragPipe writes as ``# <Tool> version <version>`` comment lines.

    The lines are matched wherever they occur and in any order. A tool whose version is written as
    ``N/A`` (not installed) is left out.

    Parameters
    ----------
    lines : list of str
        The lines of the workflow file.

    Returns
    -------
    dict of str to str
        Tool name (e.g. ``"FragPipe"``, ``"MSFragger"``, ``"FragDIA"``) to its version.
    """
    versions = {}
    for line in lines:
        match = VERSION_LINE_PATTERN.match(line.strip())
        if not match:
            continue
        version = match.group("version").strip()
        if version.lower() in MISSING_VERSIONS:
            continue
        versions.setdefault(match.group("tool").strip(), version)
    return versions


def _msfragger_version_from_jar(lines: List[str]) -> str | None:
    """
    Read the MSFragger version from the ``fragpipe-config.bin-msfragger`` jar path.

    Parameters
    ----------
    lines : list of str
        The lines of the workflow file.

    Returns
    -------
    str or None
        The version in the jar file name, or None when there is no such line or it does not name
        an MSFragger jar.
    """
    msfragger_version = None
    for ss in lines:
        if ss.startswith("fragpipe-config.bin-msfragger"):
            path = ss.split("=")[-1].strip()
            if "/" in path:
                filename = path.split("/")[-1]
            elif "\\" in path:
                filename = path.split("\\")[-1]
            else:
                filename = path
            match = re.search(VERSION_NO_PATTERN, filename)
            if match:
                msfragger_version = match.group(1)
    return msfragger_version


def parse_workflow_lines(
    l_of_str: List[str], sep: str = "="
) -> tuple[str, dict[str, str], str | None, str | None, list[Parameter]]:
    """
    Split the lines of a FragPipe workflow into its header, tool versions and parameters.

    Parameters
    ----------
    l_of_str : list of str
        The lines of the workflow file.
    sep : str, optional
        The separator used between parameter names and values. Default is "=".

    Returns
    -------
    tuple
        The first line without its leading ``#``, the tool versions of the ``# Version info:``
        block, the MSFragger version, the FragPipe (or FragPipePlus) version and the parameters.
    """
    header = l_of_str[0][1:].strip() if l_of_str else ""  # Skip leading '#' in the header
    version_info = parse_version_info(l_of_str)
    msfragger_version = version_info.get("MSFragger") or _msfragger_version_from_jar(l_of_str)
    fragpipe_version = version_info.get("FragPipe") or version_info.get("FragPipePlus")
    return header, version_info, msfragger_version, fragpipe_version, parse_params(l_of_str, sep=sep)


def read_fragpipe_workflow(file: BytesIO, sep: str = "=") -> tuple[str, str | None, str | None, list[Parameter]]:
    """
    Read the FragPipe workflow file and return the header, versions and a list of Parameter objects.

    Parameters
    ----------
    file : BytesIO
        The FragPipe workflow file to read (a file-like object, bytes or a path).
    sep : str, optional
        The separator used between parameter names and values. Default is "=".

    Returns
    -------
    tuple of (str, str or None, str or None, list of Parameter)
        The header, the MSFragger version, the FragPipe version and the parameters. The versions
        are None when the workflow does not state them.
    """
    header, _, msfragger_version, fragpipe_version, data = parse_workflow_lines(read_workflow_lines(file), sep=sep)
    return header, msfragger_version, fragpipe_version, data


def get_fragpipe_version(fragpipe_version: str | None, header: str, fragpipe_params: pd.Series) -> str | None:
    """
    Resolve the FragPipe version of a workflow, falling back on older ways of stating it.

    Parameters
    ----------
    fragpipe_version : str or None
        The version from a ``# FragPipe version`` (or ``# FragPipePlus version``) line, if any.
    header : str
        The first line of the workflow without its leading ``#``. FragPipe 22 and earlier write
        ``FragPipe (<version>) runtime properties`` there.
    fragpipe_params : pd.Series
        The workflow parameters indexed by name. Built-in workflow templates hold
        ``workflow.saved-with-ver``.

    Returns
    -------
    str or None
        The FragPipe version, or None when the workflow does not state it.
    """
    if fragpipe_version:
        return fragpipe_version
    match = re.match(HEADER_VERSION_PATTERN, header)
    if match:
        return match.group(1)
    return get_value(fragpipe_params, "workflow.saved-with-ver") or None


def workflow_to_series(records: List[Parameter]) -> pd.Series:
    """
    Turn parsed workflow parameters into a Series of values indexed by parameter name.

    Parameters
    ----------
    records : list of Parameter
        The parameters returned by :func:`parse_params`.

    Returns
    -------
    pd.Series
        The parameter values indexed by parameter name.
    """
    return pd.DataFrame.from_records(records, columns=Parameter._fields).set_index(Parameter._fields[0])["value"]


def get_value(fragpipe_params: pd.Series, key: str, default: Any = None) -> Any:
    """
    Return a workflow value, or a default when the key is absent.

    Parameters
    ----------
    fragpipe_params : pd.Series
        The workflow parameters indexed by name.
    key : str
        The parameter name.
    default : Any, optional
        The value returned when the key is absent or has no value. Default is None.

    Returns
    -------
    Any
        The value (the last one, if the key occurs more than once) or the default.
    """
    if key not in fragpipe_params.index:
        return default
    value = fragpipe_params.loc[key]
    if isinstance(value, pd.Series):
        value = value.iloc[-1]
    if value is None or (isinstance(value, float) and value != value):
        return default
    return value


def is_true(fragpipe_params: pd.Series, key: str) -> bool:
    """
    Tell whether a workflow switch is set to ``true``.

    Parameters
    ----------
    fragpipe_params : pd.Series
        The workflow parameters indexed by name.
    key : str
        The parameter name.

    Returns
    -------
    bool
        True when the key is present and set to ``true``.
    """
    return str(get_value(fragpipe_params, key, "")).strip().lower() == "true"


def _switch_normalization_label(value: Any) -> str | None:
    """
    Label an on/off normalization switch (IonQuant, FragDIA) like the other parsers do.

    Parameters
    ----------
    value : Any
        The workflow value (``true``/``false`` or ``1``/``0``), or None when absent.

    Returns
    -------
    str or None
        "Normalization enabled", "No normalization", or None when the switch is absent.
    """
    state = _to_bool(value)
    if state is None:
        return None
    return "Normalization enabled" if state else "No normalization"


def _diann_normalization_label(cmd_opts: str) -> str:
    """
    Label DIA-NN's normalization from its command-line flags, as the DIA-NN parser does.

    Parameters
    ----------
    cmd_opts : str
        The extra DIA-NN command-line options; no flag means DIA-NN's default.

    Returns
    -------
    str
        The normalization label.
    """
    if "--no-norm" in cmd_opts:
        return "No normalization"
    if "--global-norm" in cmd_opts:
        return "Global normalization"
    if "--no-rt-norm" in cmd_opts:
        return "No RT-dependent normalization"
    if "--sig-norm" in cmd_opts:
        return "RT & signal-dep. normalization"
    return "RT-dependent normalization"


def _to_bool(value: Any) -> bool | None:
    """
    Convert a workflow switch (``true``/``false`` or ``1``/``0``) to a bool.

    Parameters
    ----------
    value : Any
        The workflow value, or None when absent.

    Returns
    -------
    bool or None
        The switch state, or None when the value is absent or not a switch.
    """
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in ("true", "1"):
        return True
    if text in ("false", "0"):
        return False
    return None


def _ppm_tolerance(value: Any) -> str | None:
    """
    Format a symmetric ppm tolerance the way the other tolerance fields are written.

    Parameters
    ----------
    value : Any
        The tolerance in ppm, or None when absent.

    Returns
    -------
    str or None
        For example ``[-10 ppm, 10 ppm]``, or None when the value is absent or empty.
    """
    if value is None or not str(value).strip():
        return None
    return f"[-{str(value).strip()} ppm, {str(value).strip()} ppm]"


def _dia_library_source(fragpipe_params: pd.Series, user_library_key: str) -> str | None:
    """
    Tell where the spectral library searched by FragPipe 25 DIA quantification comes from.

    Parameters
    ----------
    fragpipe_params : pd.Series
        The workflow parameters indexed by name.
    user_library_key : str
        The key holding a user-selected library for the quantification engine in use
        (``fragdia.library`` or ``diann.library``).

    Returns
    -------
    str or None
        ``LIBRARY_USER`` when a library file is selected, ``LIBRARY_TRANSFER_LEARNING`` when a
        library is predicted with a fine-tuned model, ``LIBRARY_PREDICTED`` when it is predicted
        with the built-in model, ``LIBRARY_EMPIRICAL`` when it is built from MSFragger-DIA
        results, or None when the workflow builds no library.
    """
    if str(get_value(fragpipe_params, user_library_key, "")).strip():
        return LIBRARY_USER
    if is_true(fragpipe_params, "pred-spec-lib.run-pred-spec-lib"):
        if is_true(fragpipe_params, "transfer-learning.run-transfer-learning"):
            return LIBRARY_TRANSFER_LEARNING
        return LIBRARY_PREDICTED
    if is_true(fragpipe_params, "speclibgen.run-speclibgen"):
        return LIBRARY_EMPIRICAL
    return None


def _version_tuple(version: str | None) -> tuple[int, ...] | None:
    """
    Read the leading numeric part of a version string.

    Parameters
    ----------
    version : str or None
        A version such as ``"2.2.0"``, ``"1.8.2 beta 8"`` or ``"2.0 Academia"``.

    Returns
    -------
    tuple of int or None
        For example ``(1, 8, 2)``, or None when the version is absent or does not start with a number.
    """
    match = re.match(r"\d+(?:\.\d+)*", str(version).strip()) if version else None
    if not match:
        return None
    return tuple(int(part) for part in match.group(0).split("."))


def _option_label(value: Any, labels: dict[int, str]) -> str | None:
    """
    Translate the index of a FragPipe drop-down setting to the label FragPipe shows.

    Parameters
    ----------
    value : Any
        The workflow value: an index, or the label itself.
    labels : dict of int to str
        The labels of the drop-down by index.

    Returns
    -------
    str or None
        The label (the value itself when it is not a known index), or None when the value is absent.
    """
    if value is None or not str(value).strip():
        return None
    text = str(value).strip()
    if text.isdigit():
        return labels.get(int(text), text)
    return text


def _diann_quantification_strategy(fragpipe_params: pd.Series, diann_version: str | None) -> str | None:
    """
    Report the DIA-NN quantification strategy a FragPipe workflow runs DIA-NN with.

    FragPipe has two drop-downs: ``diann.quantification-strategy-2`` (Legacy/QuantUMS), used with
    DIA-NN 1.9 and later, and ``diann.quantification-strategy`` (Any LC/Robust LC), used with
    older DIA-NN. Both are always written to the workflow, so the DIA-NN version decides.

    Parameters
    ----------
    fragpipe_params : pd.Series
        The workflow parameters indexed by name.
    diann_version : str or None
        The DIA-NN version, or None when not known.

    Returns
    -------
    str or None
        The label of the strategy, or None when the workflow does not hold the setting.
    """
    version = _version_tuple(diann_version)
    if version is not None and version < DIANN_QUANTUMS_VERSION:
        return _option_label(get_value(fragpipe_params, "diann.quantification-strategy"), DIANN_QUANTIFICATION_STRATEGY)
    # DIA-NN 1.9 or later, or a version that is not stated (e.g. a workflow template).
    return _option_label(get_value(fragpipe_params, "diann.quantification-strategy-2"), DIANN_QUANTIFICATION_STRATEGY_2)


def _legacy_diann_version(fragpipe_params: pd.Series, version_info: dict[str, str]) -> str:
    """
    Tell which DIA-NN version a FragPipe 24 or earlier workflow runs.

    Parameters
    ----------
    fragpipe_params : pd.Series
        The workflow parameters indexed by name.
    version_info : dict of str to str
        The tool versions of the ``# Version info:`` block, which FragPipe 22 and earlier do not write.

    Returns
    -------
    str
        The stated version, else the one in the path of the DIA-NN binary, else the bundled one.
    """
    if "DIA-NN" in version_info:
        return version_info["DIA-NN"]
    match = DIANN_PATH_VERSION_PATTERN.search(str(get_value(fragpipe_params, "fragpipe-config.bin-diann", "")))
    return match.group(1).replace("_", " ") if match else DIANN_BUNDLED_VERSION


def _diann_mass_tolerance(cmd_opts: Any, flag: str) -> str:
    """
    Report a DIA-NN mass accuracy for a FragPipe 25 workflow.

    FragPipe passes no mass accuracy to DIA-NN, so DIA-NN calibrates it automatically unless the
    user adds ``--mass-acc`` (MS2) or ``--mass-acc-ms1`` (MS1) to ``diann.cmd-opts``.

    Parameters
    ----------
    cmd_opts : Any
        The ``diann.cmd-opts`` value, or None when absent.
    flag : str
        ``"--mass-acc"`` or ``"--mass-acc-ms1"``.

    Returns
    -------
    str
        For example ``[-10 ppm, 10 ppm]``, or ``"Automatic calibration"`` when the flag is not set.
    """
    match = re.search(rf"(?:^|\s){re.escape(flag)}(?:\s+|=)(\d*\.?\d+)(?!\S)", str(cmd_opts or ""))
    if match:
        return _ppm_tolerance(match.group(1))
    return _AUTO_CALIBRATION_LABEL


def _fdr_threshold(value: Any) -> Any:
    """
    Report a FragPipe 25 q-value (FDR) threshold, or None when it filters nothing.

    FragDIA, DIA-NN and Philosopher keep every row at a threshold of 1 or more. Such a threshold
    is reported as missing: kept as is, ``ProteoBenchParameters.normalize()`` would read it as a
    percentage and store 0.01.

    Parameters
    ----------
    value : Any
        The workflow value, or None when absent.

    Returns
    -------
    Any
        The value unchanged, or None when it is absent, empty or a number of 1 or more.
    """
    if value is None or not str(value).strip():
        return None
    try:
        threshold = float(str(value).strip())
    except ValueError:
        return value  # not a number: normalize() stores it as missing
    return None if threshold >= 1 else value


def _split_cmd_opts(cmd_opts: Any) -> list[str]:
    """
    Split a command-line option string into the arguments the tool receives.

    Whitespace separates the arguments; double or single quotes group text and are dropped, and a
    backslash is kept as is (e.g. in a Windows path). This is how MSBooster splits the options it
    passes to FragCast, and what FragDIA receives from FragPipe's split on Windows.

    Parameters
    ----------
    cmd_opts : Any
        The ``*.cmd-opts`` workflow value, or None when absent.

    Returns
    -------
    list of str
        The arguments, split at whitespace only when a quote is left open.
    """
    text = str(cmd_opts or "")
    lexer = shlex.shlex(text, posix=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    lexer.escape = ""
    try:
        return list(lexer)
    except ValueError:  # a quote left open
        return text.split()


def _cmd_opt_values(cmd_opts: Any, flag: str, allow_equals: bool) -> list[str]:
    """
    Return the values a command-line option string gives a flag, in order.

    Parameters
    ----------
    cmd_opts : Any
        The ``*.cmd-opts`` workflow value, or None when absent.
    flag : str
        The flag, e.g. ``"--min-frag-mz"``.
    allow_equals : bool
        Also read the ``--flag=value`` form, for a tool that accepts it.

    Returns
    -------
    list of str
        The values, unquoted, empty when the flag is not given.
    """
    arguments = _split_cmd_opts(cmd_opts)
    values = []
    for position, argument in enumerate(arguments):
        if argument == flag and position + 1 < len(arguments):
            values.append(arguments[position + 1])
        elif allow_equals and argument.startswith(f"{flag}="):
            values.append(argument.partition("=")[2])
    return values


def _fragcast_min_fragment_mz(fragpipe_params: pd.Series) -> float | None:
    """
    Read the lowest fragment m/z of a library FragCast predicts, when the workflow sets it.

    FragPipe passes ``pred-spec-lib.cmd-opts`` to FragCast after the flags MSBooster sets, so a
    ``--min-frag-mz`` given there replaces MSBooster's value. Without it the value is MSBooster's,
    which the workflow does not state. FragCast accepts only ``--min-frag-mz <F>``: it refuses the
    ``--min-frag-mz=<F>`` form and has no option for a highest fragment m/z. FragPipe does not use
    these options when a prediction server predicts the library.

    Parameters
    ----------
    fragpipe_params : pd.Series
        The workflow parameters indexed by name.

    Returns
    -------
    float or None
        The last ``--min-frag-mz`` value, or None when it is not given, is not a finite number or
        FragCast does not predict the library.
    """
    if is_true(fragpipe_params, "fragpipe-config.use-prediction-server"):
        return None
    values = _cmd_opt_values(get_value(fragpipe_params, "pred-spec-lib.cmd-opts"), "--min-frag-mz", False)
    if not values:
        return None
    try:
        min_fragment_mz = float(values[-1])
    except ValueError:
        return None
    return min_fragment_mz if math.isfinite(min_fragment_mz) else None


def _fragdia_protein_inference(fragpipe_params: pd.Series, library: str | None) -> str | None:
    """
    Report the protein inference of FragDIA, the quantification engine of a FragPipe 25 workflow.

    FragDIA infers the protein groups from the precursors it identifies. FragPipe runs it with
    ``--protein-inference 1`` unless ``fragdia.cmd-opts`` sets the flag; with
    ``--protein-inference 0`` FragDIA takes each precursor's protein from the library instead.
    A predicted or user library holds the proteins of the FASTA or of its maker, so no inference is
    reported. An empirical library holds the protein Philosopher assigned to each peptide from
    ProteinProphet's groups (``--protxml ... --razor``), so that ProteinProphet run is reported.
    With FragDIA's inference on, a ProteinProphet run in the same workflow only serves the
    MSFragger-DIA search that builds the library or the training data.

    Parameters
    ----------
    fragpipe_params : pd.Series
        The workflow parameters indexed by name.
    library : str or None
        Where the library FragDIA searches comes from, as given by ``_dia_library_source``.

    Returns
    -------
    str or None
        ``FRAGDIA_PROTEIN_INFERENCE``; with the inference off, the ProteinProphet run behind an
        empirical library, else None.
    """
    values = _cmd_opt_values(get_value(fragpipe_params, "fragdia.cmd-opts"), "--protein-inference", True)
    if not values or values[-1] != "0":
        return FRAGDIA_PROTEIN_INFERENCE
    if library == LIBRARY_EMPIRICAL and not is_true(fragpipe_params, "phi-report.dont-use-prot-proph-file"):
        return _protein_prophet_inference(fragpipe_params)
    return None


def _counts_missed_cleavages(fragpipe_params: pd.Series) -> bool:
    """
    Tell whether MSFragger counts missed cleavages for the first enzyme of the workflow.

    Parameters
    ----------
    fragpipe_params : pd.Series
        The workflow parameters indexed by name.

    Returns
    -------
    bool
        False when the cleavage is NONSPECIFIC (``msfragger.num_enzyme_termini=0``), the enzyme is
        ``nonspecific`` or ``nocleavage``, or its cut residues are ``@``.
    """
    termini = str(get_value(fragpipe_params, "msfragger.num_enzyme_termini", "")).strip()
    name = str(get_value(fragpipe_params, "msfragger.search_enzyme_name_1", "")).strip().lower()
    cut = str(get_value(fragpipe_params, "msfragger.search_enzyme_cut_1", "")).strip()
    return termini != NONSPECIFIC_ENZYME_TERMINI and name not in NON_CLEAVING_ENZYMES and cut != NON_CLEAVING_CUT


def _set_msfragger_precursor_range(params: ProteoBenchParameters, fragpipe_params: pd.Series) -> None:
    """
    Set the precursor charge and m/z range MSFragger searches (FragPipe 25 layout).

    Parameters
    ----------
    params : ProteoBenchParameters
        The parameters to update.
    fragpipe_params : pd.Series
        The workflow parameters indexed by name.
    """
    if is_true(fragpipe_params, "msfragger.override_charge"):
        params.min_precursor_charge = get_value(fragpipe_params, "msfragger.misc.fragger.precursor-charge-lo")
        params.max_precursor_charge = get_value(fragpipe_params, "msfragger.misc.fragger.precursor-charge-hi")
    else:
        params.min_precursor_charge = 1
        params.max_precursor_charge = None
    params.min_precursor_mz = get_value(fragpipe_params, "msfragger.misc.fragger.precursor-mz-lo")
    params.max_precursor_mz = get_value(fragpipe_params, "msfragger.misc.fragger.precursor-mz-hi")


def _set_msfragger_dia_precursor_range(params: ProteoBenchParameters, fragpipe_params: pd.Series) -> None:
    """
    Set the precursor charge and m/z range MSFragger-DIA searches to build an empirical library.

    DIA MS2 scans carry no precursor charge, so MSFragger-DIA always searches the charges
    ``msfragger.misc.fragger.precursor-charge-lo`` to ``-hi``, whatever ``msfragger.override_charge``
    says (the MSFragger log of a DIA search prints ``override_charge = 1``). The empirical library,
    and so what FragDIA or DIA-NN quantifies, holds only these charges.

    Parameters
    ----------
    params : ProteoBenchParameters
        The parameters to update.
    fragpipe_params : pd.Series
        The workflow parameters indexed by name.
    """
    params.min_precursor_charge = get_value(fragpipe_params, "msfragger.misc.fragger.precursor-charge-lo")
    params.max_precursor_charge = get_value(fragpipe_params, "msfragger.misc.fragger.precursor-charge-hi")
    params.min_precursor_mz = get_value(fragpipe_params, "msfragger.misc.fragger.precursor-mz-lo")
    params.max_precursor_mz = get_value(fragpipe_params, "msfragger.misc.fragger.precursor-mz-hi")


def _protein_prophet_inference(fragpipe_params: pd.Series) -> str | None:
    """
    Describe the ProteinProphet run of a FragPipe 25 workflow.

    ProteinProphet runs from the Validation tab, which FragPipe switches off
    (``run-validation-tab=false``) when MSFragger does not run, e.g. with a predicted library.

    Parameters
    ----------
    fragpipe_params : pd.Series
        The workflow parameters indexed by name.

    Returns
    -------
    str or None
        ``"ProteinProphet: <options>"``, or None when ProteinProphet does not run.
    """
    validation_runs = str(get_value(fragpipe_params, "run-validation-tab", "true")).strip().lower() != "false"
    if validation_runs and is_true(fragpipe_params, "protein-prophet.run-protein-prophet"):
        return f"ProteinProphet: {get_value(fragpipe_params, 'protein-prophet.cmd-opts', '')}"
    return None


def _set_protein_inference(params: ProteoBenchParameters, fragpipe_params: pd.Series) -> None:
    """
    Report ProteinProphet when the FragPipe 25 workflow runs it.

    Parameters
    ----------
    params : ProteoBenchParameters
        The parameters to update; left unchanged when ProteinProphet does not run.
    fragpipe_params : pd.Series
        The workflow parameters indexed by name.
    """
    protein_inference = _protein_prophet_inference(fragpipe_params)
    if protein_inference is not None:
        params.protein_inference = protein_inference


def _diann_protein_inference(fragpipe_params: pd.Series, diann_version: str | None) -> str | None:
    """
    Report the protein inference of DIA-NN, the quantification engine of a FragPipe 25 workflow.

    With ``diann.redo-protein-inference=true`` FragPipe runs DIA-NN with the FASTA, so DIA-NN infers
    the protein groups; for DIA-NN older than 2.0 FragPipe also passes ``--relaxed-prot-inf``. With
    the setting off FragPipe passes ``--no-prot-inf`` and DIA-NN takes each precursor's protein from
    the library, so the ProteinProphet run of the workflow, if any, is reported.

    Parameters
    ----------
    fragpipe_params : pd.Series
        The workflow parameters indexed by name.
    diann_version : str or None
        The DIA-NN version of the ``# Version info:`` block, or None when not stated.

    Returns
    -------
    str or None
        ``DIANN_RELAXED_PROTEIN_INFERENCE`` for DIA-NN older than 2.0, ``DIANN_PROTEIN_INFERENCE``
        for DIA-NN 2.0 and later or a version that is not stated; with the setting off,
        ``"ProteinProphet: <options>"`` or None when ProteinProphet does not run.
    """
    if not is_true(fragpipe_params, "diann.redo-protein-inference"):
        return _protein_prophet_inference(fragpipe_params)
    version = _version_tuple(diann_version)
    if version is not None and version < DIANN_NO_RELAXED_PROTEIN_INFERENCE_VERSION:
        return DIANN_RELAXED_PROTEIN_INFERENCE
    return DIANN_PROTEIN_INFERENCE


def _apply_legacy_settings(
    params: ProteoBenchParameters, fragpipe_params: pd.Series, version_info: dict[str, str]
) -> None:
    """
    Set the version-specific parameters of a FragPipe 24 or earlier workflow.

    This is the parsing used before FragPipe 25 was supported, except for the quantification method:
    IonQuant was not reported, the labels of the DIA-NN strategy were shifted by one, and DIA-NN 1.9
    and later uses another setting.

    Parameters
    ----------
    params : ProteoBenchParameters
        The parameters to update.
    fragpipe_params : pd.Series
        The workflow parameters indexed by name.
    version_info : dict of str to str
        The tool versions of the ``# Version info:`` block.
    """
    if fragpipe_params.loc["diann.run-dia-nn"] == "true":
        params.ident_fdr_protein = fragpipe_params.loc["diann.q-value"]
        params.ident_fdr_peptide = None
        params.ident_fdr_psm = fragpipe_params.loc["diann.q-value"]
        # Same flags and labels as the DIA-NN parser; no flag means DIA-NN's default.
        # Newer workflows name the key diann.fragpipe.cmd-opts.
        diann_opts = " ".join(
            str(fragpipe_params.get(key, "")) for key in ("diann.fragpipe.cmd-opts", "diann.cmd-opts")
        )
        params.abundance_normalization_ions = _diann_normalization_label(diann_opts)

    else:
        phi_report_cmd = fragpipe_params.loc["phi-report.filter"]
        params.ident_fdr_psm, params.ident_fdr_peptide, params.ident_fdr_protein = parse_phi_report_filters(
            phi_report_cmd
        )
        # IonQuant only has an on/off switch, no method choice.
        params.abundance_normalization_ions = _switch_normalization_label(fragpipe_params.loc["ionquant.normalization"])

    # Precursor charge settings
    if fragpipe_params.loc["msfragger.override_charge"] == "true":
        params.min_precursor_charge = int(fragpipe_params.loc["msfragger.misc.fragger.precursor-charge-lo"])
        params.max_precursor_charge = int(fragpipe_params.loc["msfragger.misc.fragger.precursor-charge-hi"])
    else:
        params.min_precursor_charge = 1
        params.max_precursor_charge = None

    params.min_precursor_mz = (
        int(fragpipe_params.loc["msfragger.misc.fragger.digest-mass-lo"]) / params.max_precursor_charge
        if params.max_precursor_charge
        else None
    )
    params.max_precursor_mz = (
        int(fragpipe_params.loc["msfragger.misc.fragger.digest-mass-hi"]) / params.min_precursor_charge
        if params.min_precursor_charge
        else None
    )

    params.min_fragment_mz = None
    params.max_fragment_mz = None

    # Match between runs and quantification method settings
    if fragpipe_params.loc["quantitation.run-label-free-quant"] == "true":
        params.enable_match_between_runs = bool(int(fragpipe_params.loc["ionquant.mbr"]))
        # FreeQuant is the alternative to IonQuant, and with DIA-NN on the uploaded result is DIA-NN's.
        runs_ionquant = _to_bool(get_value(fragpipe_params, "ionquant.run-ionquant")) is not False
        if runs_ionquant and fragpipe_params.loc["diann.run-dia-nn"] != "true":
            params.quantification_method = IONQUANT_QUANTIFICATION
    elif fragpipe_params.loc["diann.run-dia-nn"] == "true":
        params.enable_match_between_runs = (
            (
                "diann.fragpipe.cmd-opts" in fragpipe_params.index
                and "--reanalyse" in fragpipe_params.loc["diann.fragpipe.cmd-opts"]
            )
            or ("diann.cmd-opts" in fragpipe_params.index and "--reanalyse" in fragpipe_params.loc["diann.cmd-opts"])
            or ("diann.mbr" in fragpipe_params.index and fragpipe_params.loc["diann.mbr"] == "true")
        )
        params.quantification_method = _diann_quantification_strategy(
            fragpipe_params, _legacy_diann_version(fragpipe_params, version_info)
        )

        if "diann.library" in fragpipe_params.index:
            if fragpipe_params.loc["diann.library"]:
                params.predictors_library = "User defined speclib"
            else:
                params.predictors_library = "DIANN"

    # Protein inference settings
    if fragpipe_params.loc["protein-prophet.run-protein-prophet"] == "true":
        params.protein_inference = f"ProteinProphet: {fragpipe_params.loc['protein-prophet.cmd-opts']}"


def _apply_v25_settings(
    params: ProteoBenchParameters,
    fragpipe_params: pd.Series,
    version_info: dict[str, str],
    msfragger_version: str | None,
) -> None:
    """
    Set the version-specific parameters of a FragPipe 25 or later workflow.

    DDA workflows report the Philosopher FDR thresholds and IonQuant settings. DIA workflows
    (``dia.run-dia-quant=true``) report the settings of the quantification engine that runs:
    FragDIA (``fragdia.run-fragdia``) or DIA-NN (``diann.run-diann``). ``fragdia.run-fragdia`` is
    true in every built-in workflow, DDA ones included, so it only counts with
    ``dia.run-dia-quant=true``.

    A q-value threshold of 1 or more filters nothing and is reported as missing, and so are the
    allowed missed cleavages of an enzyme that does not cleave or of NONSPECIFIC cleavage.

    In DIA workflows the precursor charge and m/z range are those of the searched library: the
    prediction range for a FragCast library, the MSFragger-DIA search range for an empirical
    library, and missing for a user library, whose range the workflow does not state.

    Parameters
    ----------
    params : ProteoBenchParameters
        The parameters to update.
    fragpipe_params : pd.Series
        The workflow parameters indexed by name.
    version_info : dict of str to str
        The tool versions of the ``# Version info:`` block.
    msfragger_version : str or None
        The MSFragger version.
    """
    dia_quant = is_true(fragpipe_params, "dia.run-dia-quant")
    if dia_quant and is_true(fragpipe_params, "diann.run-diann"):
        dia_engine = "DIA-NN"
    elif dia_quant and is_true(fragpipe_params, "fragdia.run-fragdia"):
        dia_engine = "FragDIA"
    else:
        dia_engine = None

    if not _counts_missed_cleavages(fragpipe_params):
        params.allowed_miscleavages = None

    if dia_engine is None:
        # DDA: Philosopher filters the PSMs, peptides and proteins, IonQuant quantifies.
        params.ident_fdr_psm = _fdr_threshold(get_value(fragpipe_params, "phi-report.psm-fdr"))
        params.ident_fdr_peptide = _fdr_threshold(get_value(fragpipe_params, "phi-report.pep-fdr"))
        params.ident_fdr_protein = _fdr_threshold(get_value(fragpipe_params, "phi-report.prot-fdr"))
        normalization = get_value(fragpipe_params, "ionquant.normalization")
        params.abundance_normalization_ions = _switch_normalization_label(normalization)
        _set_msfragger_precursor_range(params, fragpipe_params)
        params.min_fragment_mz = None
        params.max_fragment_mz = None
        if is_true(fragpipe_params, "quantitation.run-label-free-quant"):
            params.enable_match_between_runs = _to_bool(get_value(fragpipe_params, "ionquant.mbr"))
            # FragPipe 25 has no FreeQuant, and so no ionquant.run-ionquant.
            params.quantification_method = IONQUANT_QUANTIFICATION
        _set_protein_inference(params, fragpipe_params)
        return

    user_library_key = "fragdia.library" if dia_engine == "FragDIA" else "diann.library"
    library = _dia_library_source(fragpipe_params, user_library_key)

    # MSFragger only searches the DIA data itself when it builds the empirical library;
    # otherwise the quantification engine is the search engine.
    if library == LIBRARY_EMPIRICAL:
        params.search_engine = "MSFragger"
        params.search_engine_version = msfragger_version
    else:
        params.search_engine = dia_engine
        params.search_engine_version = version_info.get(dia_engine)

    if dia_engine == "FragDIA":
        params.ident_fdr_psm = _fdr_threshold(get_value(fragpipe_params, "fragdia.run-precursor-q"))
        params.ident_fdr_peptide = _fdr_threshold(get_value(fragpipe_params, "fragdia.run-peptide-q"))
        params.ident_fdr_protein = _fdr_threshold(get_value(fragpipe_params, "fragdia.global-protein-q"))
        params.abundance_normalization_ions = _switch_normalization_label(
            get_value(fragpipe_params, "fragdia.normalization")
        )
        params.precursor_mass_tolerance = _ppm_tolerance(get_value(fragpipe_params, "fragdia.precursor-tol"))
        params.fragment_mass_tolerance = _ppm_tolerance(get_value(fragpipe_params, "fragdia.fragment-tol"))
    else:
        params.ident_fdr_psm = _fdr_threshold(get_value(fragpipe_params, "diann.run-specific-precursor-qvalue"))
        params.ident_fdr_peptide = None
        params.ident_fdr_protein = _fdr_threshold(get_value(fragpipe_params, "diann.run-specific-protein-qvalue"))
        # DIA-NN uses its own mass accuracies, not MSFragger's (which may not even run).
        diann_cmd_opts = get_value(fragpipe_params, "diann.cmd-opts")
        if _to_bool(get_value(fragpipe_params, "diann.diann-normalize-intensity")) is False:
            params.abundance_normalization_ions = "No normalization"
        else:
            params.abundance_normalization_ions = _diann_normalization_label(diann_cmd_opts or "")
        params.precursor_mass_tolerance = _diann_mass_tolerance(diann_cmd_opts, "--mass-acc-ms1")
        params.fragment_mass_tolerance = _diann_mass_tolerance(diann_cmd_opts, "--mass-acc")

    # A predicted library holds the charges and m/z range it was predicted for, and only the
    # fragments FragCast keeps.
    if library in (LIBRARY_PREDICTED, LIBRARY_TRANSFER_LEARNING):
        params.min_precursor_charge = get_value(fragpipe_params, "pred-spec-lib.min-charge")
        params.max_precursor_charge = get_value(fragpipe_params, "pred-spec-lib.max-charge")
        params.min_precursor_mz = get_value(fragpipe_params, "pred-spec-lib.min-precursor-mz")
        params.max_precursor_mz = get_value(fragpipe_params, "pred-spec-lib.max-precursor-mz")
        params.min_fragment_mz = _fragcast_min_fragment_mz(fragpipe_params)
    elif library == LIBRARY_EMPIRICAL:
        _set_msfragger_dia_precursor_range(params, fragpipe_params)
        params.min_fragment_mz = None
    elif library == LIBRARY_USER:
        # The library comes from outside the workflow, which does not state its charges or m/z range.
        params.min_precursor_charge = None
        params.max_precursor_charge = None
        params.min_precursor_mz = None
        params.max_precursor_mz = None
        params.min_fragment_mz = None
    else:
        _set_msfragger_precursor_range(params, fragpipe_params)
        params.min_fragment_mz = None
    params.max_fragment_mz = None

    if dia_engine == "FragDIA":
        params.enable_match_between_runs = _to_bool(get_value(fragpipe_params, "fragdia.two-pass"))
        quantification_method = f"FragDIA ({get_value(fragpipe_params, 'fragdia.intensity-mode', '')})"
        if is_true(fragpipe_params, "fragdia.maxlfq"):
            quantification_method += ", MaxLFQ"
        params.quantification_method = quantification_method
    else:
        params.enable_match_between_runs = _to_bool(get_value(fragpipe_params, "diann.mbr"))
        params.quantification_method = _diann_quantification_strategy(fragpipe_params, version_info.get("DIA-NN"))

    params.predictors_library = library
    if dia_engine == "FragDIA":
        params.protein_inference = _fragdia_protein_inference(fragpipe_params, library)
    else:
        protein_inference = _diann_protein_inference(fragpipe_params, version_info.get("DIA-NN"))
        if protein_inference is not None:
            params.protein_inference = protein_inference


def read_database_path(file: Any) -> str | None:
    """
    Return the FASTA path a FragPipe workflow searched (``database.db-path``).

    The path is used only for submission validation and is deliberately kept out of
    :func:`extract_params`, so the submitter's local file system path never reaches the
    public datapoint.

    Parameters
    ----------
    file : file-like, bytes, str or os.PathLike
        The ``fragpipe.workflow`` file, as accepted by :func:`read_workflow_lines`. A
        file-like object is rewound before and after reading.

    Returns
    -------
    str or None
        The FASTA path as written in the workflow (``\\:`` unescaped), or ``None`` when the
        workflow has no ``database.db-path`` entry.
    """
    if hasattr(file, "seek"):
        file.seek(0)
    try:
        lines = read_workflow_lines(file)
    finally:
        if hasattr(file, "seek"):
            file.seek(0)
    for line in lines:
        key, sep, value = line.partition("=")
        if sep and key.strip() == "database.db-path":
            return value.strip().replace("\\:", ":").replace("\\\\", "\\") or None
    return None


def extract_params(
    file: BytesIO, json_file=os.path.join(os.path.dirname(__file__), "json/Quant/quant_lfq_DDA_ion.json")
) -> ProteoBenchParameters:
    """
    Parse FragPipe parameter files and extract relevant parameters into a `ProteoBenchParameters` object.

    Parameters
    ----------
    file : BytesIO
        The FragPipe parameter file to parse (a file-like object, bytes or a path).
    json_file : str, optional
        Path to the JSON file defining the module's parameter fields.

    Returns
    -------
    ProteoBenchParameters
        The extracted parameters encapsulated in a `ProteoBenchParameters` object.
    """
    header, version_info, msfragger_version, fragpipe_version, records = parse_workflow_lines(read_workflow_lines(file))
    fragpipe_params = workflow_to_series(records)
    fragpipe_version = get_fragpipe_version(fragpipe_version, header, fragpipe_params)

    # Initialize ProteoBenchParameters
    params = ProteoBenchParameters(filename=json_file)
    params.software_name = "FragPipe"
    params.software_version = fragpipe_version
    params.search_engine = "MSFragger"
    params.search_engine_version = msfragger_version

    # Enzyme and cleavage settings
    enzyme = fragpipe_params.loc["msfragger.search_enzyme_name_1"]
    if fragpipe_params.loc["msfragger.search_enzyme_name_2"] != "null":
        enzyme += f"|{fragpipe_params.loc['msfragger.search_enzyme_name_2']}"
    if enzyme == "stricttrypsin":
        enzyme = "Trypsin/P"  # strict trypsin: always cut after K and R
    elif enzyme == "trypsin":
        enzyme = "Trypsin"  # trypsin: do not cut before P
    params.enzyme = enzyme
    params.allowed_miscleavages = int(fragpipe_params.loc["msfragger.allowed_missed_cleavage_1"])

    if fragpipe_params.loc["msfragger.num_enzyme_termini"] == "2":
        # 2 is ENZYMATIC, 1 is SEMI, 3 is SEMI_N_TERM, 0 is NONSPECIFIC
        params.semi_enzymatic = False
    else:
        params.semi_enzymatic = True

    # Modifications
    params.fixed_mods = _parse_fixed_mods(fragpipe_params.loc["msfragger.table.fix-mods"])
    params.variable_mods = _parse_variable_mods(fragpipe_params.loc["msfragger.table.var-mods"])
    params.max_mods = int(fragpipe_params.loc["msfragger.max_variable_mods_per_peptide"])

    # Peptide length
    params.min_peptide_length = int(fragpipe_params.loc["msfragger.digest_min_length"])
    params.max_peptide_length = int(fragpipe_params.loc["msfragger.digest_max_length"])

    # Precursor mass tolerance
    precursor_mass_units = "Da"
    if int(fragpipe_params.loc["msfragger.precursor_mass_units"]):
        precursor_mass_units = "ppm"
    params.precursor_mass_tolerance = f'[{fragpipe_params.loc["msfragger.precursor_mass_lower"]} {precursor_mass_units}, {fragpipe_params.loc["msfragger.precursor_mass_upper"]} {precursor_mass_units}]'

    # Fragment mass tolerance
    fragment_mass_units = "Da"
    if int(fragpipe_params.loc["msfragger.fragment_mass_units"]):
        fragment_mass_units = "ppm"
    params.fragment_mass_tolerance = f'[-{fragpipe_params.loc["msfragger.fragment_mass_tolerance"]} {fragment_mass_units}, {fragpipe_params.loc["msfragger.fragment_mass_tolerance"]} {fragment_mass_units}]'

    if "diann.run-dia-nn" in fragpipe_params.index:
        # FragPipe 24 and earlier
        _apply_legacy_settings(params, fragpipe_params, version_info)
    else:
        # FragPipe 25 and later
        _apply_v25_settings(params, fragpipe_params, version_info, msfragger_version)

    params.fill_none()

    return params


def _write_if_changed(path: pathlib.Path, csv_text: str) -> bool:
    """
    Write an expected-output CSV unless the file already holds the same rows.

    Rows are compared in any order, so an expected CSV whose content is unchanged keeps its bytes.

    Parameters
    ----------
    path : pathlib.Path
        The CSV file.
    csv_text : str
        The new CSV content.

    Returns
    -------
    bool
        True when the file was written.
    """
    if path.exists() and sorted(path.read_text(encoding="utf-8").splitlines()) == sorted(csv_text.splitlines()):
        return False
    path.write_text(csv_text, encoding="utf-8", newline="\n")
    return True


if __name__ == "__main__":
    # Write the expected test outputs next to the FragPipe workflow fixtures. Pass fixture names to
    # process only those, e.g. `python fragger.py fragpipe_v25_DIA_TL-PredLib.workflow`; a CSV whose
    # rows do not change is left untouched.
    import argparse

    test_dir = pathlib.Path(__file__).resolve().parents[3] / "test" / "params"
    dda_json = os.path.join(os.path.dirname(__file__), "json/Quant/quant_lfq_DDA_ion.json")
    dia_json = os.path.join(os.path.dirname(__file__), "json/Quant/quant_lfq_DIA_ion.json")
    fixtures = {
        "fragpipe.workflow": dda_json,
        "fragpipe_older.workflow": dda_json,
        "fragpipe_win_paths.workflow": dda_json,
        "fragpipe_v22.workflow": dda_json,
        "fragpipe_fdr_test.workflow": dda_json,
        "fragpipe-version.workflow": dda_json,
        "fragpipe_v23_noMBR.workflow": dda_json,
        "fragpipe_diann.workflow": dia_json,
        "fragpipe_v25_DDA_LFQ-MBR.workflow": dda_json,
        "fragpipe_v25_DIA_PredLib.workflow": dia_json,
        "fragpipe_v25_DIA_TL-PredLib.workflow": dia_json,
        "fragpipe_v25_DIA_EmpLib_template.workflow": dia_json,
        "fragpipe_v25_DIA_PredLib_diann.workflow": dia_json,
        "fragpipe_v25_DIA_entrapment_PredLib.workflow": dia_json,
    }
    parser = argparse.ArgumentParser(description="Regenerate the expected outputs of the FragPipe test fixtures.")
    parser.add_argument("names", nargs="*", help=f"fixtures to process (default: all): {', '.join(fixtures)}")
    names = parser.parse_args().names or list(fixtures)
    unknown = [name for name in names if name not in fixtures]
    if unknown:
        parser.error(f"unknown fixtures: {', '.join(unknown)}")

    for file_name in names:
        file = test_dir / file_name
        with open(file, "rb") as f:
            _, _, _, data = read_fragpipe_workflow(f)
        df = pd.DataFrame.from_records(data, columns=Parameter._fields).set_index(Parameter._fields[0])
        written = [_write_if_changed(file.with_suffix(".csv"), df.to_csv(lineterminator="\n"))]
        with open(file, "rb") as f:
            params = extract_params(f, json_file=fixtures[file_name])
        series = pd.Series(params.__dict__)
        print(series)
        print("\n")
        written.append(
            _write_if_changed(file.parent / f"{file.stem}_extracted_params.csv", series.to_csv(lineterminator="\n"))
        )
        print(f"{file_name}: {'updated' if any(written) else 'unchanged'}")
