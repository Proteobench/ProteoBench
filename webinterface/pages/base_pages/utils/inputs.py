from dataclasses import dataclass
from typing import Any, Optional

import pandas as pd
import streamlit as st

# Fields present in every module's parameter JSON that are never derived from a tool's
# parameter/log file — the submitter always fills these in manually. See docs:
# "Parameters that will never be parsed".
NEVER_PARSED_KEYS = ("postprocessing_performed", "postprocessing_description")


def generate_input_widget(
    variables_quant: dataclass,
    input_format: str,
    content: dict,
    key: str = "",
    editable: bool = True,
) -> Any:
    """
    Generate input fields in the Streamlit UI based on the specified format and content.

    Parameters
    ----------
    input_format : str
        The input format.
    content : dict
        The content of the input fields.
    key : str
        The key of the input fields.
    editable : bool
        Whether the input fields are editable.

    Returns
    -------
    Any
        The input fields.
    """
    field_type = content.get("type")
    if field_type == "text_area":
        return _generate_text_area_widget(input_format, content, editable=editable)
    elif field_type == "text_input":
        return _generate_text_input(variables_quant, input_format, content, key, editable=editable)
    elif field_type == "number_input":
        return _generate_number_input(variables_quant, content, key, editable=editable)
    elif field_type == "selectbox":
        return _generate_selectbox(variables_quant, input_format, content, key, editable=editable)
    elif field_type == "checkbox":
        return _generate_checkbox(variables_quant, content=content, key=key, editable=editable)


def update_parameters_submission_form(
    variables_quant,
    field,
    widget_key,
) -> None:
    """
    Update the session state dictionary with the current value of a widget.

    Registered as a widget's `on_change` callback, so it only runs when Streamlit
    detects that the widget's value actually changed; `widget_key` is looked up at
    that time via `args=`, rather than being pre-computed at render time (which
    would run on every script rerun regardless of whether the widget changed).

    Parameters
    ----------
    variables_quant : dataclass
        The variables quantification dataclass containing the session state keys used.
    field : str
        The field to update.
    widget_key : str
        The session state key of the widget holding the new value.
    """
    value = st.session_state.get(widget_key)
    session_state_key = variables_quant.params_file_dict
    try:
        st.session_state[session_state_key][field] = value
    except KeyError:
        st.session_state[session_state_key] = {}
        st.session_state[session_state_key][field] = value


def _generate_text_area_widget(
    input_format: str,
    content: dict,
    editable: bool = True,
) -> Optional[str]:
    """
    Generate a text area input field.

    Parameters
    ----------
    input_format : str
        The input format.
    content : dict
        The content of the text area.
    editable : bool
        Whether the text area is editable.

    Returns
    -------
    Any
        The text area input field.
    """
    placeholder = content.get("placeholder")
    value = content.get("value", {}).get(input_format)
    height = content.get("height", 200)
    ret = st.text_area(
        content["label"],
        placeholder=placeholder,
        value=value,
        height=height,
        disabled=not editable,
    )
    return ret


def _get_parsed_value(variables_quant, key: str, default: Any) -> Any:
    """
    Return the value parsed from the parameter file, or a default when there is none.

    The parsers store NaN for a parameter they could not read. Streamlit would show it as the text
    "nan" in a text field, which would then be submitted, and as a ticked checkbox.

    Parameters
    ----------
    variables_quant : dataclass
        The variables dataclass containing the session state keys used.
    key : str
        The parameter name.
    default : Any
        The value returned when the parameter was not parsed.

    Returns
    -------
    Any
        The parsed value or the default.
    """
    value = st.session_state[variables_quant.params_file_dict].get(key)
    if value is None or (pd.api.types.is_scalar(value) and pd.isna(value)):
        return default
    return value


def _generate_text_input(
    variables_quant, input_format: str, content: dict, key: str = "", editable: bool = True
) -> Optional[str]:
    """
    Generate a text input field.

    Parameters
    ----------
    input_format : str
        The input format.
    content : dict
        The content of the text input field.
    key : str
        The key of the text input field.

    Returns
    -------
    Any
        The text input field: str or None
    """
    placeholder = content.get("placeholder")
    value = _get_parsed_value(variables_quant, key, default=content.get("value", {}).get(input_format))

    return st.text_input(
        content["label"],
        placeholder=placeholder,
        key=variables_quant.prefix_params + key,
        value=value,
        on_change=update_parameters_submission_form,
        args=(variables_quant, key, variables_quant.prefix_params + key),
        disabled=not editable,
    )


def _generate_number_input(
    variables_quant,
    content: dict,
    key: str = "",
    editable: bool = True,
) -> Any:
    """
    Generate a number input field.

    Parameters
    ----------
    content : dict
        The content of the number input field.
    key : str
        The key of the number input field.
    editable : bool
        Whether the number input field is editable.

    Returns
    -------
    Any
        The number input field: int or float or None
    """
    if key in st.session_state[variables_quant.params_file_dict].keys():
        value = st.session_state[variables_quant.params_file_dict].get(key)  # Get parsed value if available
    else:
        value = content.get("value", {}).get("min_value")
    return st.number_input(
        content["label"],
        value=value,
        key=variables_quant.prefix_params + key,
        format=content["format"],
        min_value=content["min_value"],
        max_value=content["max_value"],
        on_change=update_parameters_submission_form,
        args=(variables_quant, key, variables_quant.prefix_params + key),
        disabled=not editable,
    )


def _generate_selectbox(
    variables_quant,
    input_format: str,
    content: dict,
    key: str = "",
    editable: bool = True,
) -> Any:
    """
    Generate a selectbox input field.

    Parameters
    ----------
    input_format : str
        The input format.
    content : dict
        The content of the selectbox.
    key : str
        The key of the selectbox.
    editable : bool
        Whether the selectbox is editable.

    Returns
    -------
    Any
        The selectbox input field or None.
    """
    options = content.get("options", [])
    if key in st.session_state[variables_quant.params_file_dict].keys():
        value = st.session_state[variables_quant.params_file_dict].get(key)  # Get parsed value if available
    else:
        value = content.get("value", {}).get(input_format)
    index = options.index(value) if value in options else 0

    return st.selectbox(
        content["label"],
        options,
        key=variables_quant.prefix_params + key,
        index=index,
        on_change=update_parameters_submission_form,
        args=(variables_quant, key, variables_quant.prefix_params + key),
        disabled=not editable,
    )


def _generate_checkbox(variables_quant, content: dict, key: str = "", editable: bool = True) -> bool:
    """
    Generate a checkbox input field.

    Parameters
    ----------
    content : dict
        The content of the checkbox.
    key : str
        The key of the checkbox.
    editable : bool
        Whether the checkbox is editable.

    Returns
    -------
    Any
        The checkbox input field.
    """
    value = _get_parsed_value(variables_quant, key, default=content.get("value", False))
    return st.checkbox(
        content["label"],
        key=variables_quant.prefix_params + key,
        value=value,
        on_change=update_parameters_submission_form,
        args=(variables_quant, key, variables_quant.prefix_params + key),
        disabled=not editable,
    )


def generate_never_parsed_fields_section(variables_quant, input_format: str, config: dict, user_input: dict) -> None:
    """
    Render the "never parsed" fields (e.g. postprocessing) in their own section.

    These fields are present in every module's parameter JSON but are never derived
    from a tool's parameter/log file — the submitter always fills them in manually.
    Rendered separately, below the parsed-parameter grid, so it is clear they are not
    part of the automatically parsed metadata.

    Parameters
    ----------
    variables_quant : dataclass
        The variables dataclass containing the session state keys used.
    input_format : str
        The selected software tool.
    config : dict
        The full parameter JSON config for the module.
    user_input : dict
        The dict collecting submitted form values; updated in place.
    """
    never_parsed_fields = {k: v for k, v in config.items() if k in NEVER_PARSED_KEYS}
    if not never_parsed_fields:
        return

    st.markdown("##### Postprocessing")
    st.caption("These fields are never derived from a tool's parameter or log file — " "please fill them in manually.")
    columns = st.columns(len(never_parsed_fields))
    for column, (key, content) in zip(columns, never_parsed_fields.items()):
        with column:
            user_input[key] = generate_input_widget(variables_quant, input_format, content, key, editable=True)
