"""Regression tests for the observation population in workflow overlap (#1157)."""

from contextlib import nullcontext
from io import BytesIO
from pathlib import Path
import sys
from types import SimpleNamespace

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "webinterface"))
from pages.base_pages.tabs import tab5_compare_results as comparison


class RecordingStreamlit:
    """Capture displayed overlap counts and the downloadable table without a server."""

    def __init__(self, session_state=None):
        self.session_state = session_state or {}
        self.download = None
        self.metrics = {}
        self.captions = []

    def warning(self, *args, **kwargs):
        pass

    def plotly_chart(self, *args, **kwargs):
        pass

    def markdown(self, *args, **kwargs):
        pass

    def caption(self, text):
        self.captions.append(text)

    def columns(self, *args):
        return nullcontext(), nullcontext()

    def metric(self, name, value):
        self.metrics[name] = value

    def download_button(self, **kwargs):
        self.download = pd.read_csv(BytesIO(kwargs["data"]))


class RecordingPlot:
    def plot_precursor_overlap(self, id_1, precursors_1, id_2, precursors_2):
        self.precursors = precursors_1, precursors_2
        return None


@pytest.mark.parametrize(
    "cutoff,expected_1,expected_2",
    [
        (1, {"SHARED/2", "ASYMMETRIC/2", "LOW/2", "LEFT/2"}, {"SHARED/2", "ASYMMETRIC/2", "LOW/2", "RIGHT/2"}),
        (3, {"SHARED/2", "ASYMMETRIC/2", "LEFT/2"}, {"SHARED/2", "RIGHT/2"}),
        (5, set(), set()),
    ],
)
def test_overlap_and_download_use_same_observation_cutoff(monkeypatch, cutoff, expected_1, expected_2):
    """A below-cutoff feature cannot count as shared or remain in the CSV."""
    first = pd.DataFrame(
        {
            "precursor ion": ["SHARED/2", "ASYMMETRIC/2", "LOW/2", "LEFT/2"],
            "nr_observed": [3, 4, 1, 3],
        }
    )
    second = pd.DataFrame(
        {
            "precursor ion": ["SHARED|Z=2", "ASYMMETRIC|Z=2", "LOW|Z=2", "RIGHT/2"],
            "nr_observed": [3, 2, 1, 3],
        }
    )
    originals = first.copy(deep=True), second.copy(deep=True)
    ui, plot = RecordingStreamlit(), RecordingPlot()
    monkeypatch.setattr(comparison, "st", ui)
    comparison._display_precursor_overlap(
        plot,
        "WF1",
        {"metadata": {"old_new": "old"}, "performance_data": first},
        "WF2",
        {"metadata": {"old_new": "old"}, "performance_data": second},
        **({} if cutoff == 3 else {"min_prec": cutoff}),
    )
    assert plot.precursors == (expected_1, expected_2)
    assert ui.metrics == {
        "Workflow 1 Total": len(expected_1),
        "Unique to WF1": len(expected_1 - expected_2),
        "Workflow 2 Total": len(expected_2),
        "Unique to WF2": len(expected_2 - expected_1),
    }
    assert set(ui.download["precursor ion"]) == expected_1 | expected_2
    assert set(ui.download.loc[ui.download["source"] == "Shared", "precursor ion"]) == expected_1 & expected_2
    for column in ("nr_observed_WF1", "nr_observed_WF2"):
        assert (ui.download[column].dropna() >= cutoff).all()
    assert str(cutoff) in ui.captions[0]
    pd.testing.assert_frame_equal(first, originals[0])
    pd.testing.assert_frame_equal(second, originals[1])


@pytest.mark.parametrize(
    "attributes,state,expected",
    [
        ({}, {}, 3),
        ({"default_val_slider": 2}, {}, 2),
        ({"default_val_slider": 2, "slider_id_uuid": "slider"}, {}, 2),
        ({"default_val_slider": 2, "slider_id_uuid": "slider"}, {"slider": "missing"}, 2),
        ({"default_val_slider": 2, "slider_id_uuid": "slider"}, {"slider": "uuid", "uuid": 4}, 4),
    ],
)
def test_comparison_cutoff_resolves_active_slider_or_default(monkeypatch, attributes, state, expected):
    """Both selection and overlap must resolve the same cutoff in partial session state."""
    monkeypatch.setattr(comparison, "st", RecordingStreamlit(state))
    assert comparison._get_min_precursor_quantifications(SimpleNamespace(**attributes)) == expected


@pytest.mark.parametrize("state,expected", [({}, 3), ({"slider": "uuid", "uuid": 4}, 4)])
def test_comparison_dispatch_passes_selected_cutoff_to_overlap(monkeypatch, state, expected):
    """The displayed overlap must receive the active cutoff, not just its default."""
    ui = RecordingStreamlit(state)
    ui.subheader = lambda *args: None
    ui.tabs = lambda titles: [nullcontext() for _ in titles]
    monkeypatch.setattr(comparison, "st", ui)
    workflow = {"metadata": {"old_new": "old"}, "performance_data": pd.DataFrame()}
    monkeypatch.setattr(comparison, "_load_workflow_data", lambda *args: workflow)
    calls = []
    monkeypatch.setattr(
        comparison,
        "_TAB_RENDERERS",
        {
            "precursor_overlap": lambda *args, **kwargs: calls.append(kwargs["min_prec"]),
            "parameter_differences": lambda *args: calls.append("parameters"),
        },
    )
    generator = SimpleNamespace(
        get_comparison_plot_layout=lambda: [
            {"name": "precursor_overlap", "title": "Overlap"},
            {"name": "parameter_differences", "title": "Parameters"},
        ],
        get_comparison_plot_descriptions=lambda: {},
    )
    module = SimpleNamespace(get_plot_generator=lambda **kwargs: generator)
    comparison._compare_workflows(SimpleNamespace(slider_id_uuid="slider"), module, "WF1", "WF2")
    assert calls == [expected, "parameters"]


@pytest.mark.parametrize(
    "attributes,state,expected_calls,cutoff",
    [
        ({}, {}, [], 3),
        ({"slider_id_uuid": "slider", "default_val_slider": 2}, {}, [2], 2),
        ({"slider_id_uuid": "slider"}, {"slider": "uuid", "uuid": 4}, [4], 4),
    ],
)
def test_selection_plot_uses_same_cutoff_and_preserves_no_slider_behavior(
    monkeypatch, attributes, state, expected_calls, cutoff
):
    """Quant slider filtering agrees with overlap; no-slider modules keep their data."""
    state = dict(state, submitted=pd.DataFrame({"id": ["WF1"]}))
    ui = RecordingStreamlit(state)
    ui.subheader = lambda *args: None
    messages = []
    ui.info = lambda text, **kwargs: messages.append(text)
    ui.plotly_chart = lambda *args, **kwargs: {}
    monkeypatch.setattr(comparison, "st", ui)
    calls = []

    def filter_data(data, minimum):
        calls.append(minimum)
        return data

    generator = SimpleNamespace(plot_main_metric=lambda *args, **kwargs: None)
    module = SimpleNamespace(filter_data_point=filter_data, get_plot_generator=lambda **kwargs: generator)
    variables = SimpleNamespace(all_datapoints_submitted="submitted", all_datapoints="all", **attributes)
    assert comparison._display_selection_plot(variables, module) == []
    assert calls == expected_calls
    assert f"= **{cutoff}**" in messages[0]
