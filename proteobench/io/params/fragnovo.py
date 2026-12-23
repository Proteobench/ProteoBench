"""
FragNovo parameter parsing.

FragNovo is the de novo sequencing engine of FragPipe 25 and later. Its settings are stored in
the FragPipe ``.workflow`` file under the ``fragnovo.`` prefix; the FragPipe and FragNovo versions
are in the ``# Version info:`` block the saved workflow starts with.
"""

from __future__ import annotations

import logging
import os
import pathlib
import re
from io import BytesIO
from typing import Any

import pandas as pd

from proteobench.io.params import ProteoBenchParameters
from proteobench.io.params.fragger import (
    get_fragpipe_version,
    get_value,
    is_true,
    parse_workflow_lines,
    read_workflow_lines,
    workflow_to_series,
)

logger = logging.getLogger(__name__)

PARAMS_JSON = pathlib.Path(__file__).resolve().parent / "json" / "denovo" / "denovo_DDA_HCD.json"


def _to_number(value: Any) -> int | float:
    """
    Convert a numeric workflow value to an int when it is whole, else to a float.

    Parameters
    ----------
    value : Any
        The workflow value, e.g. ``"20"`` or ``"12.5"``.

    Returns
    -------
    int or float
        The number.
    """
    number = float(value)
    return int(number) if number.is_integer() else number


def _file_name(path: str) -> str:
    """
    Return the file name of a path written in a workflow, whatever its separators.

    Parameters
    ----------
    path : str
        The path as written in the workflow (Windows paths have escaped separators).

    Returns
    -------
    str
        The last path component.
    """
    return re.split(r"[\\/]+", path.strip())[-1]


def _checkpoint(fragpipe_params: pd.Series, fragnovo_version: str | None) -> str:
    """
    Describe the FragNovo model and weights the workflow predicts with.

    Parameters
    ----------
    fragpipe_params : pd.Series
        The workflow parameters indexed by name.
    fragnovo_version : str or None
        The FragNovo version from the ``# Version info:`` block, if any.

    Returns
    -------
    str
        For example ``FragNovo 0.10.0 (DDA model, built-in weights)``.
    """
    name = f"FragNovo {fragnovo_version}" if fragnovo_version else "FragNovo"
    details = [f"{fragpipe_params.loc['fragnovo.model']} model"]
    if is_true(fragpipe_params, "fragnovo.source-built-in"):
        details.append("built-in weights")
    elif is_true(fragpipe_params, "fragnovo.source-fine-tuning"):
        details.append("LoRA weights fine-tuned on this run's PSMs")
    elif is_true(fragpipe_params, "fragnovo.source-lora-weights"):
        lora_weights = str(get_value(fragpipe_params, "fragnovo.lora-weights-path", "")).strip()
        if lora_weights:
            details.append(f"LoRA weights from an earlier fine-tuning run ({_file_name(lora_weights)})")
        else:
            details.append("LoRA weights from an earlier fine-tuning run")
    elif is_true(fragpipe_params, "fragnovo.source-fine-tuning-only"):
        details.append("LoRA fine-tuning only, no prediction")
    return f"{name} ({', '.join(details)})"


def extract_params(file: BytesIO, json_file: str | os.PathLike = PARAMS_JSON) -> ProteoBenchParameters:
    """
    Extract the FragNovo parameters from a FragPipe workflow file.

    Parameters
    ----------
    file : BytesIO
        The ``fragpipe.workflow`` file FragPipe saves in the results folder (a file-like object,
        bytes or a path).
    json_file : str or os.PathLike, optional
        Path to the JSON file defining the de novo parameter fields.

    Returns
    -------
    ProteoBenchParameters
        The extracted parameters. The peptide length range is MSFragger's digest length range, which
        FragPipe passes to FragNovo. Fields FragPipe does not record for FragNovo are left empty.
    """
    header, version_info, _, fragpipe_version, records = parse_workflow_lines(read_workflow_lines(file))
    fragpipe_params = workflow_to_series(records)

    if not is_true(fragpipe_params, "fragnovo.run-fragnovo"):
        logger.warning("The FragPipe workflow does not run FragNovo (fragnovo.run-fragnovo is not true).")

    params = ProteoBenchParameters(filename=json_file)
    params.software_name = "FragPipe (FragNovo)"
    params.software_version = get_fragpipe_version(fragpipe_version, header, fragpipe_params)
    params.checkpoint = _checkpoint(fragpipe_params, version_info.get("FragNovo"))
    params.precursor_mass_tolerance = _to_number(fragpipe_params.loc["fragnovo.precursor-mass-tol"])
    params.isotope_error_range = str(
        [
            int(fragpipe_params.loc["fragnovo.isotope-error-min"]),
            int(fragpipe_params.loc["fragnovo.isotope-error-max"]),
        ]
    )
    # FragPipe gives FragNovo MSFragger's digest length range (min_length/max_length in the FragNovo
    # config it writes); FragNovo does not report peptides outside it.
    params.min_peptide_length = get_value(fragpipe_params, "msfragger.digest_min_length")
    params.max_peptide_length = get_value(fragpipe_params, "msfragger.digest_max_length")

    params.fill_none()
    return params


if __name__ == "__main__":
    fname = pathlib.Path(__file__).resolve().parents[3] / "test/params/denovo/fragnovo/fragpipe_v25_FragNovo.workflow"
    params = extract_params(fname)
    series = pd.Series(params.__dict__)
    print(series)
    series.to_csv(fname.parent / f"{fname.stem}_extracted_params.csv", lineterminator="\n")
