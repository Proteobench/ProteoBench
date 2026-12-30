"""Parameters missing from an uploaded parameter file stay missing through the submission form (Tab 6).

The parsers store NaN for them. Streamlit renders NaN as the text "nan" in a text field and as a ticked
checkbox, and the form values are what is submitted.
"""

import json
import math
import sys
from pathlib import Path

import pytest

pytest.importorskip("streamlit", reason="submission form tests require the streamlit web stack")
pytest.importorskip("streamlit_extras", reason="submission form tests require the streamlit web stack")

# Ensure the sibling helper module is importable regardless of pytest import mode.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from streamlit.testing.v1 import AppTest  # noqa: E402
from webinterface_apptest_utils import REPO_ROOT  # noqa: E402

DDA_JSON = REPO_ROOT / "proteobench" / "io" / "params" / "json" / "Quant" / "quant_lfq_DDA_ion.json"

PARSED = {
    "software_name": "FragPipe",
    "quantification_method": "IonQuant",
    "protein_inference": float("nan"),
    "max_mods": 3,
    "enable_match_between_runs": float("nan"),
    "semi_enzymatic": True,
}


def _form_app(parsed, json_path):
    import streamlit as st
    from pages.base_pages.tabs import tab6_submit_results as tab6

    from types import SimpleNamespace

    variables = SimpleNamespace(
        additional_params_json=json_path,
        params_json_dict="params_json",
        params_file_dict="params_file",
        prefix_params="form_",
        texts=SimpleNamespace(ShortMessages=SimpleNamespace(initial_parameters="Parameters")),
    )
    st.session_state["params_file"] = dict(parsed)
    tab6.generate_additional_parameters_fields_submission(variables, {"input_format": "FragPipe"})
    st.session_state["submitted"] = tab6.get_form_values(variables)


@pytest.fixture
def form():
    app = AppTest.from_function(_form_app, args=(PARSED, str(DDA_JSON)), default_timeout=60).run()
    assert not app.exception, [e.message for e in app.exception]
    return app


def test_missing_text_parameter_is_shown_empty(form):
    assert form.text_input(key="form_protein_inference").value is None
    assert "nan" not in [field.value for field in form.text_input]


def test_parsed_parameters_are_shown(form):
    assert form.text_input(key="form_quantification_method").value == "IonQuant"
    assert form.text_input(key="form_max_mods").value == "3"
    assert form.checkbox(key="form_semi_enzymatic").value is True


def test_missing_checkbox_parameter_is_not_ticked(form):
    assert form.checkbox(key="form_enable_match_between_runs").value is False


def test_missing_parameters_are_submitted_as_nan(form):
    submitted = form.session_state["submitted"]
    assert set(submitted) == set(json.loads(DDA_JSON.read_text(encoding="utf-8")))
    assert submitted["quantification_method"] == "IonQuant"
    assert math.isnan(submitted["protein_inference"])


def test_edited_and_cleared_fields_are_submitted(form):
    form.text_input(key="form_protein_inference").input("ProteinProphet")
    form.text_input(key="form_quantification_method").input("")
    form.run()
    submitted = form.session_state["submitted"]
    assert submitted["protein_inference"] == "ProteinProphet"
    assert math.isnan(submitted["quantification_method"])
