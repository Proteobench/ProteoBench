import json
import logging
import os
import uuid
from dataclasses import dataclass
from typing import Any, Optional

import numpy as np
import streamlit as st
from streamlit_extras.let_it_rain import rain

from proteobench.exceptions import DatasetAlreadyExistsOnServerError
from proteobench.io.parsing.utils import add_maxquant_fixed_modifications

from ..utils.inputs import NEVER_PARSED_KEYS, generate_input_widget, generate_never_parsed_fields_section
from ..utils.validation_ui import render_validation_report, run_submission_validation


def generate_submission_ui_elements(variables, user_input, parsesettingsbuilder=None) -> bool:
    """
    Create the UI elements necessary for data submission,
    including metadata uploader and comments section.
    """
    submission_ready = False
    try:
        copy_dataframes_for_submission(variables)
        submission_ready = True
    except Exception:
        st.error(":x: Please provide a result file", icon="🚨")
    generate_metadata_uploader(variables, user_input, parsesettingsbuilder)
    return submission_ready


logger: logging.Logger = logging.getLogger(__name__)


def load_user_parameters(variables, ionmodule, user_input) -> Any:
    """
    Read and process the parameter files provided by the user.

    Returns
    -------
    Any
        The parsed parameters.
    """
    params = None

    validate_params_files = getattr(ionmodule, "validate_params_files", None)
    if validate_params_files is not None:
        warning = validate_params_files(user_input[variables.meta_data], user_input["input_format"])
        if warning:
            st.warning(warning, icon="⚠️")
            return None

    try:
        params = ionmodule.load_params_file(
            user_input[variables.meta_data],
            user_input["input_format"],
            json_file=variables.additional_params_json,
        )
        st.session_state[variables.params_json_dict] = params.__dict__ if hasattr(params, "__dict__") else params

    except KeyError as e:
        input_f = user_input["input_format"]
        missing_setting = e.args[0] if e.args else None
        if input_f not in getattr(ionmodule, "EXTRACT_PARAMS_DICT", {input_f: None}):
            message = f"Parsing of meta parameters files from {input_f} is not supported yet."
        elif isinstance(missing_setting, str):
            # A parser looked up a setting by name and the file does not have it.
            message = (
                f"The uploaded parameter file lacks an expected setting (`{missing_setting}`). "
                f"It may come from a {input_f} version that is not supported yet, or it may not be "
                f"the parameter file {input_f} writes for this run. Please check that you uploaded the right file."
            )
        else:
            # A parser met a setting value it cannot translate (e.g. an unknown option index).
            message = (
                f"The uploaded parameter file holds a setting value that could not be interpreted "
                f"(`{missing_setting!r}`). Make sure you provided a meta parameters file produced by {input_f}."
            )
        st.error(message, icon="🚨")
    except Exception as e:
        input_f = user_input["input_format"]
        st.error(
            "Unexpected error while parsing file. Make sure you provided a meta "
            f"parameters file produced by {input_f}: {e}",
            icon="🚨",
        )
    return params


def generate_additional_parameters_fields_submission(
    variables,
    user_input,
) -> None:
    """
    Create the additional parameters section of the form and initializes the parameter fields.
    """
    st.markdown(variables.texts.ShortMessages.initial_parameters)

    # Load JSON config
    with open(variables.additional_params_json, encoding="utf-8") as file:
        config = json.load(file)

    # Fields that are never derived from a tool's parameter/log file — the submitter
    # always fills these in manually. Rendered separately, below the parsed parameters.
    parsed_config = {k: v for k, v in config.items() if k not in NEVER_PARSED_KEYS}

    # Check if parsed values exist in session state
    _ = st.session_state.get(variables.params_json_dict, {})

    with st.container(key="tour_param_fields"):
        st_col1, st_col2, st_col3 = st.columns(3)
        input_param_len = int(len(parsed_config.items()) / 3)

        for idx, (key, value) in enumerate(parsed_config.items()):
            if key.lower() == "software_name":
                editable = False
            else:
                editable = True

            if idx < input_param_len:
                with st_col1:
                    user_input[key] = generate_input_widget(
                        variables, user_input["input_format"], value, key, editable=editable
                    )
            elif idx < input_param_len * 2:
                with st_col2:
                    user_input[key] = generate_input_widget(
                        variables, user_input["input_format"], value, key, editable=editable
                    )
            else:
                with st_col3:
                    user_input[key] = generate_input_widget(
                        variables, user_input["input_format"], value, key, editable=editable
                    )

    generate_never_parsed_fields_section(variables, user_input["input_format"], config, user_input)


def generate_comments_section(variables, user_input) -> None:
    """
    Create the text area for submission comments.
    """
    user_input["comments_for_submission"] = st.text_area(
        "Comments for submission",
        placeholder=variables.texts.ShortMessages.parameters_additional,
        height=200,
    )
    st.session_state[variables.meta_data_text] = user_input["comments_for_submission"]


def generate_confirmation_checkbox(check_submission: str) -> None:
    """
    Create the confirmation checkbox for metadata correctness.
    """
    st.session_state[check_submission] = st.checkbox(
        "I confirm that the metadata is correct",
    )
    return True


def get_form_values(variables) -> dict[str, Any]:
    """
    Retrieve all user inputs from Streamlit session state and returns them as a dictionary.

    A field left empty is returned as NaN, the value the parsers store for a missing parameter.

    Returns
    -------
    dict[str, Any]
        A dictionary containing all user inputs.
    """
    form_values = {}

    # Load JSON config (same file used to create fields)
    with open(variables.additional_params_json, "r", encoding="utf-8") as file:
        config = json.load(file)

    # Extract values from session state
    for key in config.keys():
        form_key = variables.prefix_params + key  # Ensure correct session key
        value = st.session_state.get(form_key)
        form_values[key] = np.nan if _is_empty(value) else value

    return form_values


def submit_to_repository(
    variables,
    ionmodule,
    user_input,
    params_from_file,
    params,
    submission_source: str = "unknown",
) -> Optional[str]:
    """
    Handle the submission process of the benchmark results to the ProteoBench repository.

    Parameters
    ----------
    params : ProteoBenchParameters
        The parameters for the submission.

    Returns
    -------
    str, optional
        The URL of the pull request if the submission was successful.
    """
    st.session_state[variables.submit] = True
    button_pressed = generate_submission_button(
        button_submission_uuid=variables.button_submission_uuid
    )  # None or 'button_pressed'

    if not button_pressed:  # if button_pressed is None
        return None

    # Run automated submission checks (results vs parameters vs reference FASTA).
    # These never block submission: the findings are shown to the submitter and
    # included in the pull-request description for the reviewers.
    validation_report = run_submission_validation(
        variables=variables,
        ionmodule=ionmodule,
        user_input=user_input,
        params=params,
    )
    render_validation_report(validation_report)
    validation_summary = validation_report.summary()

    # MaxQuant fixed modification handling
    if user_input["input_format"] == "MaxQuant":
        st.session_state[variables.result_perf] = add_maxquant_fixed_modifications(
            params, st.session_state[variables.result_perf]
        )
        # Overwrite the dataframes for submission
        # ? done a second time?
        copy_dataframes_for_submission(
            variables=variables,
        )

    clear_highlight_column(all_datapoints_submission=variables.all_datapoints_submission)

    pr_url = create_pull_request(
        variables=variables,
        ionmodule=ionmodule,
        user_input=user_input,
        params_from_file=params_from_file,
        params=params,
        submission_source=submission_source,
        validation_summary=validation_summary,
    )

    if pr_url:
        save_intermediate_submission_data(
            variables=variables,
            ionmodule=ionmodule,
            user_input=user_input,
        )

    return pr_url


def show_submission_success_message(variables, pr_url) -> None:
    """
    Handle the UI updates and notifications after a successful submission.

    Parameters
    ----------
    pr_url : str
        The URL of the pull request.
    """
    if st.session_state[variables.submit]:
        st.subheader("SUCCESS")
        st.markdown(variables.texts.ShortMessages.submission_processing_warning)
        try:
            st.write(f"Follow your submission approval here: [{pr_url}]({pr_url})")
        except UnboundLocalError:
            pass

        st.session_state[variables.submit] = False
        rain(emoji="🎈", font_size=54, falling_speed=5, animation_length=1)


########################################################################################
# helper functions for:

# generate_submission_ui_elements


def copy_dataframes_for_submission(variables) -> None:
    """
    Create copies of the dataframes before submission.
    """
    if st.session_state[variables.all_datapoints_submitted] is not None:
        st.session_state[variables.all_datapoints_submission] = st.session_state[
            variables.all_datapoints_submitted
        ].copy()
    if st.session_state[variables.input_df] is not None:
        st.session_state[variables.input_df_submission] = st.session_state[variables.input_df].copy()
    if st.session_state[variables.result_perf] is not None:
        st.session_state[variables.result_performance_submission] = st.session_state[variables.result_perf].copy()


def generate_metadata_uploader(variables, user_input, parsesettingsbuilder=None) -> None:
    """
    Create the file uploader for meta data.
    """
    if parsesettingsbuilder is not None:
        upload_info = parsesettingsbuilder.get_upload_info(user_input.get("input_format", ""))
        params_desc = upload_info.get("params_file_description", "")
        if params_desc:
            st.info(params_desc)
    if variables.meta_file_uploader_uuid not in st.session_state:
        st.session_state[variables.meta_file_uploader_uuid] = uuid.uuid4()
    with st.container(key="tour_meta_uploader"):
        user_input[variables.meta_data] = st.file_uploader(
            "Meta data for searches",
            key=st.session_state[variables.meta_file_uploader_uuid],
            help=variables.texts.Help.meta_data_file,
            accept_multiple_files=True,
        )


# submit_to_repository


def generate_submission_button(button_submission_uuid) -> Optional[str]:
    """
    Create a button for public submission and returns the PR URL if the button is pressed.

    Returns
    -------
    Optional[str]
        The URL of the pull request.
    """
    if button_submission_uuid not in st.session_state.keys():
        _button_submission_uuid = uuid.uuid4()
        st.session_state[button_submission_uuid] = _button_submission_uuid

    submit_pr = st.button(
        "I really want to upload it",
        key=st.session_state[button_submission_uuid],
    )
    if not submit_pr:
        return None

    return "button_pressed"


def clear_highlight_column(all_datapoints_submission: str) -> None:
    """
    Remove the highlight and keyword columns from the submission data if they exist.

    These columns are for UI/session purposes only and should not be included
    in public submissions to the repository.
    """
    df = st.session_state[all_datapoints_submission]
    columns_to_remove = ["Highlight", "Keyword"]

    for col in columns_to_remove:
        if col in df.columns:
            df.drop(col, inplace=True, axis=1)


def _is_empty(value) -> bool:
    """Return True for values that all mean "not set" (None, NaN, "", "[MISSING]")."""
    return value is None or str(value) in ("", "nan", "None", "[MISSING]")


def compare_dictionaries(old_dict, new_dict):
    """
    Generate a human-readable string describing differences between two dictionaries.

    Parameters
    ----------
    old_dict : dict
        The old dictionary.
    new_dict : dict
        The new dictionary.

    Returns
    -------
    str
        The human-readable string describing the differences between the two dictionaries.
    """
    changes = []

    # Get all unique keys across both dictionaries
    all_keys = set(old_dict.keys()).union(set(new_dict.keys()))

    for key in all_keys:
        old_value = old_dict.get(key, "[MISSING]")
        new_value = new_dict.get(key, "[MISSING]")
        if str(old_value) != str(new_value) and not (_is_empty(old_value) and _is_empty(new_value)):
            changes.append(f"- **{key}**: `{old_value}` → `{new_value}`")

    if changes:
        return "\n ### Parameter changes detected:\n" + "\n".join(changes)
    else:
        return "\n ### No parameter changes detected. \n"


def create_pull_request(
    variables,
    ionmodule,
    user_input,
    params_from_file: dict[str, Any],
    params: dataclass,
    submission_source: str = "unknown",
    validation_summary: str = "",
) -> Optional[str]:
    """
    Submit the pull request with the benchmark results and returns the PR URL.

    Parameters
    ----------
    params : Any
        The parameters object.
    validation_summary : str, optional
        A Markdown summary of the submission-validation report (warnings/info),
        appended to the PR description for curator visibility.

    Returns
    -------
    Optional[str]
        The URL of the pull request.
    """
    user_comments = user_input["comments_for_submission"]

    changed_params_str = compare_dictionaries(params_from_file, params.__dict__)

    submission_comments = user_comments + "\n" + changed_params_str
    if validation_summary:
        submission_comments += "\n\n" + validation_summary

    try:
        pr_url = ionmodule.clone_pr(
            st.session_state[variables.all_datapoints_submission],
            params,
            remote_git=variables.github_link_pr,
            submission_comments=submission_comments,
            submission_source=submission_source,
        )
    except DatasetAlreadyExistsOnServerError:
        # Let the dedicated handler in the UI objects surface this to the user.
        if variables.submit in st.session_state:
            del st.session_state[variables.submit]
        raise
    except Exception as e:
        st.error(f"Unable to create the pull request: {e}", icon="🚨")
        pr_url = None

    if not pr_url:
        del st.session_state[variables.submit]

    return pr_url


def save_intermediate_submission_data(variables, ionmodule, user_input) -> None:
    """
    Store intermediate and input data to the storage directory if available.
    """
    _id = str(
        st.session_state[variables.all_datapoints_submission][
            st.session_state[variables.all_datapoints_submission]["old_new"] == "new"
        ].iloc[-1, :]["intermediate_hash"]
    )

    user_input["input_csv"].getbuffer()

    if "storage" in st.secrets.keys():
        extension_input_file = os.path.splitext(user_input["input_csv"].name)[1]
        extension_input_parameter_file = os.path.splitext(
            user_input[variables.meta_data][0].name,
        )[1]
        logger.info("Save intermediate raw")
        df_result_performance_submission = st.session_state[variables.result_performance_submission]
        ionmodule.write_intermediate_raw(
            directory=st.secrets["storage"]["dir"],
            ident=_id,
            input_file_obj=user_input["input_csv"],
            result_performance=df_result_performance_submission,
            param_loc=user_input[variables.meta_data],
            comment=st.session_state[variables.meta_data_text],
            extension_input_file=extension_input_file,
            extension_input_parameter_file=extension_input_parameter_file,
            input_file_secondary_obj=user_input.get("input_csv_secondary"),
        )
