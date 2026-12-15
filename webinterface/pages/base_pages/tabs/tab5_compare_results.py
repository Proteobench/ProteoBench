"""Tab for comparing two selected workflows."""

import glob
import os
import re
import uuid
import zipfile
from typing import Dict, List, Optional

import pandas as pd
import streamlit as st
from pages.base_pages.utils.general import prepare_df_for_display

#: Column identifying a feature in the intermediate tables this tab compares.
_PRECURSOR_COLUMN = "precursor ion"


def _normalize_precursor_ids(performance_data: pd.DataFrame) -> pd.DataFrame:
    """
    Align legacy proforma charge-state notation with the current one before matching.

    Until the server files are resubmitted with the current proforma notation, older
    intermediate tables write the charge state as ``|Z=2`` where the current ones write ``/2``.
    Precursors of the two workflows would otherwise never match.

    Parameters
    ----------
    performance_data : pd.DataFrame
        Intermediate table of a single workflow.

    Returns
    -------
    pd.DataFrame
        A copy with the precursor column rewritten to the current notation.
    """
    performance_data = performance_data.copy()
    performance_data[_PRECURSOR_COLUMN] = performance_data[_PRECURSOR_COLUMN].str.replace("|Z=", "/", regex=False)
    return performance_data


def _filter_by_cutoff(performance_data: pd.DataFrame, min_prec: int) -> pd.DataFrame:
    """
    Keep the precursors observed in at least ``min_prec`` raw files.

    Parameters
    ----------
    performance_data : pd.DataFrame
        Intermediate table of a single workflow.
    min_prec : int
        Minimum total raw-file observations per precursor.

    Returns
    -------
    pd.DataFrame
        The rows with ``nr_observed >= min_prec``.
    """
    return performance_data.loc[performance_data["nr_observed"] >= min_prec]


def _cutoff_caption(min_prec: int) -> str:
    """
    Caption stating the observation cutoff a comparison tab applies.

    Parameters
    ----------
    min_prec : int
        Minimum total raw-file observations per precursor.

    Returns
    -------
    str
        The caption text.
    """
    return f"Uses precursors with at least {min_prec} quantifications (# samples)."


def _compare_slider_key(variables) -> str:
    """
    Session state key of this tab's own observation-cutoff slider.

    Parameters
    ----------
    variables : object
        Module variables; ``all_datapoints_submitted`` makes the key unique per module.

    Returns
    -------
    str
        The widget key.
    """
    return f"{variables.all_datapoints_submitted}_compare_min_prec"


def _get_min_precursor_quantifications(variables) -> int:
    """
    Resolve this tab's observation cutoff, falling back to the module default.

    Parameters
    ----------
    variables : object
        Module variables carrying the default cutoff.

    Returns
    -------
    int
        Minimum total raw-file observations per precursor.
    """
    default = getattr(variables, "default_val_slider", 3)
    return st.session_state.get(_compare_slider_key(variables), default)


def _render_cutoff_slider(variables) -> None:
    """
    Render the observation-cutoff slider that drives both the selection plot and the overlap.

    Parameters
    ----------
    variables : object
        Module variables carrying the default cutoff and the slider range.
    """
    st.select_slider(
        label="Minimal precursor quantifications (# samples)",
        options=list(range(1, getattr(variables, "max_nr_observed", 6) + 1)),
        value=getattr(variables, "default_val_slider", 3),
        key=_compare_slider_key(variables),
        help=(
            "Minimum number of raw files in which a precursor must be quantified. Applies to the plot "
            "below and to the precursor overlap of the selected workflows."
        ),
    )


def _apply_cutoff(variables, ionmodule, datapoints: pd.DataFrame) -> pd.DataFrame:
    """
    Render this tab's cutoff slider and filter the datapoints by its value.

    Parameters
    ----------
    variables : object
        Module variables carrying the default cutoff and the slider range.
    ionmodule : object
        Module providing ``filter_data_point``.
    datapoints : pd.DataFrame
        All datapoints available for comparison.

    Returns
    -------
    pd.DataFrame
        The datapoints with metrics at the selected cutoff.
    """
    _render_cutoff_slider(variables)
    return ionmodule.filter_data_point(datapoints, _get_min_precursor_quantifications(variables))


def display_workflow_comparison(variables, ionmodule) -> None:
    """
    Display the workflow comparison interface with interactive selection.

    Parameters
    ----------
    variables : object
        Variables object containing session state keys and configuration.
    ionmodule : object
        Module for accessing data and methods.
    """
    st.header("Workflow Comparison")
    st.markdown(
        """
        **Compare two workflows side-by-side:**
        - Click on points in the plot below to select workflows for comparison
        - Select exactly two points to see detailed comparison of results and parameters
        - **Precursor overlap**: Bar plot showing number of shared and unique precursors
        - **Parameter differences**: Table highlighting what differs between workflows
        """
    )

    # Initialize data
    _initialize_comparison_data(variables, ionmodule)

    # Display the selection plot
    with st.container(key="tour_compare_plot"):
        selected_ids = _display_selection_plot(variables, ionmodule)

    # Show selection status
    _display_selection_status(selected_ids)

    # Comparison results — always rendered so the tour can highlight this area
    with st.container(key="tour_compare_results"):
        if len(selected_ids) == 2:
            st.markdown("---")
            _compare_workflows(variables, ionmodule, selected_ids[0], selected_ids[1])
        else:
            st.markdown(
                "_Select two workflows in the plot above to see precursor overlap and parameter differences here._"
            )


def _initialize_comparison_data(variables, ionmodule) -> None:
    """Initialize the datapoints for comparison if not already loaded."""
    if variables.all_datapoints_submitted not in st.session_state:
        st.session_state[variables.all_datapoints_submitted] = None
        st.session_state[variables.all_datapoints_submitted] = ionmodule.obtain_all_data_points(
            all_datapoints=st.session_state[variables.all_datapoints_submitted]
        )

    # Initialize selection state
    selection_key = f"{variables.all_datapoints_submitted}_compare_selection"
    if selection_key not in st.session_state:
        st.session_state[selection_key] = []


def _display_selection_plot(variables, ionmodule) -> List[str]:
    """
    Display the interactive plot for selecting workflows to compare.

    Returns
    -------
    List[str]
        List of selected ProteoBench IDs
    """
    all_datapoints_submitted = st.session_state.get(variables.all_datapoints_submitted)

    if all_datapoints_submitted is None or all_datapoints_submitted.empty:
        st.warning("No datapoints available for comparison. Please check Tab 1.")
        return []

    has_cutoff = hasattr(variables, "slider_id_uuid")
    filtered_data = (
        _apply_cutoff(variables, ionmodule, all_datapoints_submitted) if has_cutoff else all_datapoints_submitted
    )
    min_prec = _get_min_precursor_quantifications(variables)

    if filtered_data.empty:
        st.warning("No datapoints match the current filter criteria.")
        return []

    # Get metric settings
    metric = "Median"  # Default metric
    mode = "Species-weighted"  # Default mode

    st.subheader("Select Two Workflows to Compare")
    st.markdown("Click on points in the plot below. Your selections will be highlighted.")
    st.info(
        f"Below plot uses default settings: **{metric}** metric, **{mode}** mode, "
        f"min. precursor quantifications = **{min_prec}**" + (" (set with the slider above)." if has_cutoff else "."),
        icon="ℹ️",
    )

    # Create unique key for this plot
    plot_key = f"{variables.all_datapoints}_compare_plot"
    if plot_key not in st.session_state:
        st.session_state[plot_key] = str(uuid.uuid4())

    # Generate the plot
    plot_generator = ionmodule.get_plot_generator(y_axis_title=getattr(variables, "y_axis_title", None))
    fig_metric = plot_generator.plot_main_metric(
        filtered_data,
        metric=metric,
        mode=mode,
        label="None",
        annotation="",
    )

    # Display plot with selection enabled
    event_dict = st.plotly_chart(
        fig_metric,
        on_select="rerun",
        selection_mode="points",
        key=st.session_state[plot_key],
    )

    # Get current accumulated selections from session state
    selection_key = f"{variables.all_datapoints}_compare_selection"
    accumulated_selections = st.session_state.get(selection_key, [])

    # Extract newly clicked point IDs from the current event
    newly_selected_ids = []
    if "selection" in event_dict and "points" in event_dict["selection"]:
        points = event_dict["selection"]["points"]
        for point in points:
            hover = point.get("hovertext", "")
            match = re.search(r"ProteoBench ID: ([^<]+)", hover)
            if match:
                workflow_id = match.group(1)
                if workflow_id not in newly_selected_ids:
                    newly_selected_ids.append(workflow_id)

    # If a new point was clicked, add it to accumulated selections
    if newly_selected_ids:
        for new_id in newly_selected_ids:
            if new_id not in accumulated_selections:
                accumulated_selections.append(new_id)
                # Keep only the last 2 selections
                if len(accumulated_selections) > 2:
                    accumulated_selections = accumulated_selections[-2:]

        # Update session state
        st.session_state[selection_key] = accumulated_selections

    return accumulated_selections


def _display_selection_status(selected_ids: List[str]) -> None:
    """Display the current selection status."""
    st.subheader("Selected Workflows")

    col1, col2, col3 = st.columns([2, 2, 1])

    with col1:
        st.markdown("**Workflow 1:**")
        if len(selected_ids) >= 1:
            st.success(f"✓ {selected_ids[0]}")
        else:
            st.info("Click a point in the plot above")

    with col2:
        st.markdown("**Workflow 2:**")
        if len(selected_ids) >= 2:
            st.success(f"✓ {selected_ids[1]}")
        else:
            st.info("Click another point in the plot above")

    with col3:
        if len(selected_ids) > 0:
            # Use the proper selection key based on variables
            if st.button("Clear", key="clear_comparison_btn"):
                # Find all possible selection keys and clear them
                keys_to_clear = [key for key in st.session_state.keys() if key.endswith("_compare_selection")]
                for key in keys_to_clear:
                    st.session_state[key] = []
                st.rerun()


def _compare_workflows(variables, ionmodule, workflow_1_id: str, workflow_2_id: str) -> None:
    """
    Compare two workflows and display results.

    Parameters
    ----------
    variables : object
        Variables object containing session state keys.
    ionmodule : object
        Module for accessing data and methods. Its plot generator specifies the comparison tabs.
    workflow_1_id : str
        ProteoBench ID of first workflow.
    workflow_2_id : str
        ProteoBench ID of second workflow.
    """
    st.subheader("Comparison Results")

    # Load data for both workflows
    workflow_1_data = _load_workflow_data(variables, workflow_1_id)
    workflow_2_data = _load_workflow_data(variables, workflow_2_id)

    if workflow_1_data is None or workflow_2_data is None:
        st.error("❌ Could not load data for one or both workflows.")
        return

    # The module's plot generator fully specifies which tabs exist, their order, their titles
    # and their descriptions, so there is no module-specific branching here.
    plot_generator = ionmodule.get_plot_generator(y_axis_title=getattr(variables, "y_axis_title", None))
    layout = plot_generator.get_comparison_plot_layout()
    descriptions = plot_generator.get_comparison_plot_descriptions()

    min_prec = _get_min_precursor_quantifications(variables)
    tabs = st.tabs([config["title"] for config in layout])
    figures = None  # generated once, and only if a figure-backed tab is actually declared

    for tab, config in zip(tabs, layout):
        name = config["name"]
        with tab:
            st.markdown(f"### {config['title']}")
            description = descriptions.get(name)
            if description:
                st.markdown(description)

            renderer = _TAB_RENDERERS.get(name)
            if renderer is not None:
                if name == "precursor_overlap":
                    renderer(
                        plot_generator,
                        workflow_1_id,
                        workflow_1_data,
                        workflow_2_id,
                        workflow_2_data,
                        min_prec=min_prec,
                    )
                else:
                    renderer(plot_generator, workflow_1_id, workflow_1_data, workflow_2_id, workflow_2_data)
                continue

            if figures is None:
                figures = plot_generator.generate_comparison_plots(
                    _build_intermediates(workflow_1_id, workflow_1_data, workflow_2_id, workflow_2_data, min_prec),
                    precursor_column_name=_PRECURSOR_COLUMN,
                )

            figure = figures.get(name)
            if figure is None:
                st.warning(f"⚠️ Plot '{name}' is not available for this module.")
                continue
            st.caption(_cutoff_caption(min_prec))
            st.plotly_chart(figure, use_container_width=True)


def _load_workflow_data(variables, workflow_id: str) -> Optional[Dict]:
    """
    Load workflow data from all_datapoints and storage.
    Metadata = Parameters and summary metrics from the workflow submission
    Performance data = Intermediate file for workflow
    Hash = Unique identifier of workflow

    Returns
    -------
    Optional[Dict]
        Dictionary with 'metadata', 'performance_data', and 'intermediate_hash' keys
    """
    all_datapoints_submitted = st.session_state.get(variables.all_datapoints_submitted)

    if all_datapoints_submitted is None or all_datapoints_submitted.empty:
        return None

    matching_rows = all_datapoints_submitted[all_datapoints_submitted["id"] == workflow_id]
    if matching_rows.empty:
        st.error(f"Could not find workflow: {workflow_id}")
        return None

    # something has to happen here in case the selected point is the local upload
    workflow_metadata = matching_rows.iloc[0]
    intermediate_hash = workflow_metadata["intermediate_hash"]

    if workflow_metadata["old_new"] == "new":
        # Load performance data from session state for new submissions
        performance_data = st.session_state[variables.result_perf]
    else:
        # Load performance data from storage
        performance_data = _load_performance_data_from_storage(intermediate_hash)

    if performance_data is None:
        return None

    return {
        "metadata": workflow_metadata,
        "performance_data": performance_data,
        "intermediate_hash": intermediate_hash,
    }


def _load_performance_data_from_storage(intermediate_hash: str) -> Optional[pd.DataFrame]:
    """Load performance data from storage."""
    if "storage" not in st.secrets or st.secrets["storage"].get("dir") is None:
        st.warning("⚠️ Storage directory not configured.")
        return None

    dataset_path = os.path.join(st.secrets["storage"]["dir"], intermediate_hash)
    pattern = os.path.join(dataset_path, "*_data.zip")
    zip_files = glob.glob(pattern)

    if not zip_files:
        st.warning(f"⚠️ Data files not found for hash: {intermediate_hash}")
        return None

    try:
        with zipfile.ZipFile(zip_files[0]) as z:
            with z.open("result_performance.csv") as f:
                return pd.read_csv(f)
    except Exception as e:
        st.error(f"❌ Error loading data: {e}")
        return None


def _display_precursor_overlap(
    plot_generator,
    workflow_1_id: str,
    workflow_1_data: Dict,
    workflow_2_id: str,
    workflow_2_data: Dict,
    min_prec: int = 3,
) -> None:
    """
    Display precursor overlap using a bar chart, plus summary metrics and a download.

    Parameters
    ----------
    plot_generator : PlotGeneratorBase
        Plot generator of the module, which builds the overlap figure.
    workflow_1_id : str
        ProteoBench ID of the first workflow.
    workflow_1_data : Dict
        Data dictionary of the first workflow, as returned by ``_load_workflow_data``.
    workflow_2_id : str
        ProteoBench ID of the second workflow.
    workflow_2_data : Dict
        Data dictionary of the second workflow, as returned by ``_load_workflow_data``.
    min_prec : int, optional
        Minimum total raw-file observations per precursor, matching the selection plot.
        Defaults to 3.
    """
    if ("MaxQuant" in workflow_1_id and workflow_1_data["metadata"]["old_new"] == "new") or (
        "MaxQuant" in workflow_2_id and workflow_2_data["metadata"]["old_new"] == "new"
    ):
        st.warning(
            "⚠️ Precursor overlaps calculated on private MaxQuant data might be inaccurate. If you want to "
            "benchmark local MaxQuant workflows, please submit them in a public submission. Reason: Fixed "
            "modifications are not included in MaxQuant output and are parsed from the parameter file during "
            "submission."
        )

    perf_1 = _normalize_precursor_ids(workflow_1_data["performance_data"])
    perf_2 = _normalize_precursor_ids(workflow_2_data["performance_data"])

    perf_1 = _filter_by_cutoff(perf_1, min_prec)
    perf_2 = _filter_by_cutoff(perf_2, min_prec)
    st.caption(_cutoff_caption(min_prec))

    precursors_1 = set(perf_1[_PRECURSOR_COLUMN].dropna().unique())
    precursors_2 = set(perf_2[_PRECURSOR_COLUMN].dropna().unique())

    fig = plot_generator.plot_precursor_overlap(workflow_1_id, precursors_1, workflow_2_id, precursors_2)
    st.plotly_chart(fig)

    # create a merged table for download
    merged_precursors = pd.merge(
        perf_1,
        perf_2,
        on=_PRECURSOR_COLUMN,
        how="outer",
        suffixes=(f"_{workflow_1_id}", f"_{workflow_2_id}"),
        indicator="source",
    )
    # Give more descriptive names to the source categories
    merged_precursors["source"] = merged_precursors["source"].map(
        {"left_only": f"Unique to {workflow_1_id}", "right_only": f"Unique to {workflow_2_id}", "both": "Shared"}
    )
    # move source column next to precursor column
    cols = merged_precursors.columns.tolist()
    source_col = cols.pop(cols.index("source"))
    cols.insert(1, source_col)
    merged_precursors = merged_precursors[cols]

    st.download_button(
        label="Download merged precursor table",
        data=merged_precursors.to_csv(index=False).encode("utf-8"),
        file_name=f"precursor_merge_{workflow_1_id}_{workflow_2_id}.csv",
        mime="text/csv",
        key=f"download_precursor_merge_{workflow_1_id}_{workflow_2_id}",
    )

    # Summary statistics
    st.markdown("#### Summary Statistics")
    col1, col2 = st.columns(2)

    with col1:
        st.metric("Workflow 1 Total", len(precursors_1))
        st.metric(f"Unique to {workflow_1_id}", len(precursors_1 - precursors_2))

    with col2:
        st.metric("Workflow 2 Total", len(precursors_2))
        st.metric(f"Unique to {workflow_2_id}", len(precursors_2 - precursors_1))


def _build_intermediates(
    workflow_1_id: str, workflow_1_data: Dict, workflow_2_id: str, workflow_2_data: Dict, min_prec: int = 3
) -> Dict[str, pd.DataFrame]:
    """
    Collect the two workflows' intermediate tables in the form the plot generator expects.

    Parameters
    ----------
    workflow_1_id : str
        ProteoBench ID of the first workflow.
    workflow_1_data : Dict
        Data dictionary of the first workflow, as returned by ``_load_workflow_data``.
    workflow_2_id : str
        ProteoBench ID of the second workflow.
    workflow_2_data : Dict
        Data dictionary of the second workflow, as returned by ``_load_workflow_data``.
    min_prec : int, optional
        Minimum total raw-file observations per precursor, matching the precursor overlap.
        Defaults to 3.

    Returns
    -------
    Dict[str, pd.DataFrame]
        Mapping of workflow ID to its intermediate table, with precursor identifiers normalized
        and only the precursors that pass the observation cutoff.
    """
    return {
        workflow_1_id: _filter_by_cutoff(_normalize_precursor_ids(workflow_1_data["performance_data"]), min_prec),
        workflow_2_id: _filter_by_cutoff(_normalize_precursor_ids(workflow_2_data["performance_data"]), min_prec),
    }


def _display_parameter_differences(
    plot_generator, workflow_1_id: str, workflow_1_data: Dict, workflow_2_id: str, workflow_2_data: Dict
) -> None:
    """
    Display parameter and metric differences between the two workflows.

    Parameters
    ----------
    plot_generator : PlotGeneratorBase
        Plot generator of the module. Unused here, present so that every tab renderer shares one
        signature and can be dispatched uniformly.
    workflow_1_id : str
        ProteoBench ID of the first workflow.
    workflow_1_data : Dict
        Data dictionary of the first workflow, as returned by ``_load_workflow_data``.
    workflow_2_id : str
        ProteoBench ID of the second workflow.
    workflow_2_data : Dict
        Data dictionary of the second workflow, as returned by ``_load_workflow_data``.
    """
    metadata_1 = workflow_1_data["metadata"]
    metadata_2 = workflow_2_data["metadata"]

    # Parameter columns to compare
    param_columns = [
        "software_name",
        "software_version",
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
        "fixed_mods",
        "variable_mods",
        "max_mods",
        "min_precursor_charge",
        "max_precursor_charge",
        "quantification_method",
        "protein_inference",
        "abundance_normalization_ions",
    ]

    existing_params = [col for col in param_columns if col in metadata_1.index and col in metadata_2.index]

    if not existing_params:
        st.warning("⚠️ No parameter columns found for comparison.")
        return

    # Build comparison table
    comparison_data = []
    for param in existing_params:
        val_1 = str(metadata_1.get(param, "N/A")) if pd.notna(metadata_1.get(param)) else "N/A"
        val_2 = str(metadata_2.get(param, "N/A")) if pd.notna(metadata_2.get(param)) else "N/A"

        is_different = val_1 != val_2

        comparison_data.append(
            {
                "Parameter": param.replace("_", " ").title(),
                workflow_1_id: val_1,
                workflow_2_id: val_2,
                "Different": "✓" if is_different else "",
            }
        )

    comparison_df = pd.DataFrame(comparison_data)

    # Filter option
    show_all = st.checkbox("Show all parameters", value=False)
    if not show_all:
        comparison_df = comparison_df[comparison_df["Different"] == "✓"]

    if comparison_df.empty:
        st.info("✓ All compared parameters are identical.")
    else:
        if not show_all:
            st.markdown(f"**{len(comparison_df)} parameter(s) differ:**")
        st.dataframe(prepare_df_for_display(comparison_df), hide_index=True)

    # Performance metrics comparison
    st.markdown("#### Performance Metrics Comparison")
    _display_metrics_comparison(workflow_1_id, metadata_1, workflow_2_id, metadata_2)


def _display_metrics_comparison(
    workflow_1_id: str, metadata_1: pd.Series, workflow_2_id: str, metadata_2: pd.Series
) -> None:
    """Display performance metrics comparison."""
    metric_keys = [
        ("median_abs_epsilon_global", "Median Abs Epsilon (Global)"),
        ("mean_abs_epsilon_global", "Mean Abs Epsilon (Global)"),
        ("median_abs_epsilon_eq_species", "Median Abs Epsilon (Species-weighted)"),
        ("mean_abs_epsilon_eq_species", "Mean Abs Epsilon (Species-weighted)"),
    ]

    metrics_comparison = []
    for key, label in metric_keys:
        val_1 = _extract_metric(metadata_1, key)
        val_2 = _extract_metric(metadata_2, key)

        if val_1 is not None and val_2 is not None:
            diff = val_2 - val_1
            diff_pct = (diff / val_1 * 100) if val_1 != 0 else 0

            metrics_comparison.append(
                {
                    "Metric": label,
                    workflow_1_id: f"{val_1:.4f}",
                    workflow_2_id: f"{val_2:.4f}",
                    "Difference": f"{diff:+.4f} ({diff_pct:+.1f}%)",
                }
            )

    if metrics_comparison:
        metrics_df = pd.DataFrame(metrics_comparison)
        st.dataframe(prepare_df_for_display(metrics_df), hide_index=True)
    else:
        st.info("Metrics data not available for comparison.")


def _extract_metric(metadata: pd.Series, key: str) -> Optional[float]:
    """Extract a metric value from metadata."""
    # Check if directly available
    if key in metadata.index and pd.notna(metadata[key]):
        return float(metadata[key])

    # Try to extract from results dict (default min_prec=3)
    if "results" in metadata.index:
        results = metadata["results"]
        if isinstance(results, dict) and 3 in results and key in results[3]:
            return float(results[3][key])

    return None


#: Comparison tabs the web interface renders itself, because they combine a figure with
#: Streamlit widgets rather than being a plain figure from the plot generator. Keyed by the
#: ``name`` of the entry in ``get_comparison_plot_layout``; every other name is looked up in
#: ``generate_comparison_plots``. All renderers share one signature.
_TAB_RENDERERS = {
    "precursor_overlap": _display_precursor_overlap,
    "parameter_differences": _display_parameter_differences,
}
