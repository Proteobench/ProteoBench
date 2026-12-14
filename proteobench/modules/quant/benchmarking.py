"""Benchmark quantitative uploads through the same APB path in timed and ordinary runs."""

from pathlib import Path
from time import perf_counter
from typing import Dict, Optional, Tuple

import pandas as pd
from apb_proteobench.api import ProteoBenchAnalysisResult
from pandas import DataFrame

from proteobench.exceptions import DatapointGenerationError
from proteobench.modules.quant.apb_workflow import analyze_quant_upload, quant_datapoint


def run_benchmarking(
    input_file: str,
    input_format: str,
    user_input: dict,
    all_datapoints: Optional[pd.DataFrame],
    parse_settings_dir: str,
    module_id: str,
    precursor_column_name: str,
    default_cutoff_min_feature: int = 3,
    add_datapoint_func=None,
    input_file_secondary: str = None,
    max_nr_observed: int = None,
    parameter_files: tuple[Path, ...] = (),
) -> Tuple[DataFrame, DataFrame, ProteoBenchAnalysisResult]:
    """
    Run the benchmarking workflow.

    Parameters
    ----------
    input_file : str
        Path to the workflow output file.
    input_format : str
        Format of the workflow output file.
    user_input : dict
        User-provided parameters for plotting.
    all_datapoints : Optional[pd.DataFrame]
        DataFrame containing all data points from the repo.
    parse_settings_dir : str
        Directory containing parse settings.
    module_id : str
        Module identifier for configuration.
    precursor_column_name : str
        Name of the precursor column.
    default_cutoff_min_feature : int, optional
        Minimum number of runs a precursor ion must be identified in. Defaults to 3.
    add_datapoint_func : callable, optional
        Function to add the current datapoint to all datapoints. If None, the datapoint won't be added.
    input_file_secondary : str, optional
        Path to a secondary input file (used for some formats like AlphaDIA).
    max_nr_observed : int, optional
        Expected number of cutoffs in the module design.
    parameter_files : tuple of Path, optional
        Original vendor search parameter files.

    Returns
    -------
    Tuple[DataFrame, DataFrame, ProteoBenchAnalysisResult]
        A tuple containing the intermediate data structure, all data points, and the scored APB result.
    """
    return run_benchmarking_with_timing(
        input_file,
        input_format,
        user_input,
        all_datapoints,
        parse_settings_dir,
        module_id,
        precursor_column_name,
        default_cutoff_min_feature,
        add_datapoint_func,
        input_file_secondary,
        max_nr_observed,
        parameter_files,
    )[:3]


def run_benchmarking_with_timing(
    input_file: str,
    input_format: str,
    user_input: dict,
    all_datapoints: Optional[pd.DataFrame],
    parse_settings_dir: str,
    module_id: str,
    precursor_column_name: str,
    default_cutoff_min_feature: int = 3,
    add_datapoint_func=None,
    input_file_secondary: str = None,
    max_nr_observed: int = None,
    parameter_files: tuple[Path, ...] = (),
) -> Tuple[DataFrame, DataFrame, ProteoBenchAnalysisResult, Dict[str, float]]:
    """
    Run the benchmarking workflow with timing information.

    Parameters
    ----------
    input_file : str
        Path to the workflow output file.
    input_format : str
        Format of the workflow output file.
    user_input : dict
        User-provided parameters for plotting.
    all_datapoints : Optional[pd.DataFrame]
        DataFrame containing all data points from the repo.
    parse_settings_dir : str
        Directory containing parse settings.
    module_id : str
        Module identifier for configuration.
    precursor_column_name : str
        Name of the precursor column.
    default_cutoff_min_feature : int, optional
        Minimum number of runs a precursor ion must be identified in. Defaults to 3.
    add_datapoint_func : callable, optional
        Function to add the current datapoint to all datapoints. If None, the datapoint won't be added.
    input_file_secondary : str, optional
        Path to a secondary input file (used for some formats like AlphaDIA).
    max_nr_observed : int, optional
        Expected number of cutoffs in the module design.
    parameter_files : tuple of Path, optional
        Original vendor search parameter files.

    Returns
    -------
    Tuple[DataFrame, DataFrame, ProteoBenchAnalysisResult, Dict[str, float]]
        A tuple containing the intermediate data structure, all data points, the scored APB result,
        and a dictionary of timing information.
    """
    if input_format != "Custom" and not parameter_files and "software_version" not in user_input:
        raise DatapointGenerationError("Missing software_version in submission metadata")
    start = perf_counter()
    result = analyze_quant_upload(
        Path(input_file),
        module_id,
        input_format,
        tuple(Path(path) for path in parameter_files),
        Path(input_file_secondary) if input_file_secondary else None,
    )
    analyzed = perf_counter()
    (layer,) = result.layers.values()
    if max_nr_observed is not None and max_nr_observed != len(layer.analysis.scores.results):
        raise ValueError(f"Cutoff count {max_nr_observed} conflicts with the {module_id} design")
    point = quant_datapoint(result, input_format, user_input, default_cutoff_min_feature)
    generated = perf_counter()
    if add_datapoint_func is not None:
        all_datapoints = add_datapoint_func(point, all_datapoints=all_datapoints)
    timings = {
        "apb_analysis": analyzed - start,
        "generate_datapoint": generated - analyzed,
        "append_datapoint": perf_counter() - generated,
    }
    return layer.analysis.diagnostics.legacy, all_datapoints, result, timings
