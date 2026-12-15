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
        self.sliders = []

    def select_slider(self, **kwargs):
        self.sliders.append(kwargs)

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


#: Session key of the Tab 5 slider for variables with ``all_datapoints_submitted="submitted"``.
COMPARE_KEY = "submitted_compare_min_prec"


@pytest.mark.parametrize(
    "attributes,state,expected",
    [
        ({}, {}, 3),
        ({"default_val_slider": 2}, {}, 2),
        ({"default_val_slider": 2}, {COMPARE_KEY: 4}, 4),
        # The Tab 1 slider lives in a fragment that does not rerun Tab 5, so it must be ignored.
        ({"default_val_slider": 2, "slider_id_uuid": "slider"}, {"slider": "uuid", "uuid": 5}, 2),
    ],
)
def test_comparison_cutoff_resolves_tab_slider_or_default(monkeypatch, attributes, state, expected):
    """The cutoff comes from Tab 5's own slider, falling back to the module default."""
    monkeypatch.setattr(comparison, "st", RecordingStreamlit(state))
    variables = SimpleNamespace(all_datapoints_submitted="submitted", **attributes)
    assert comparison._get_min_precursor_quantifications(variables) == expected


@pytest.mark.parametrize("state,expected", [({}, 3), ({COMPARE_KEY: 4}, 4)])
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
    variables = SimpleNamespace(slider_id_uuid="slider", all_datapoints_submitted="submitted")
    comparison._compare_workflows(variables, module, "WF1", "WF2")
    assert calls == [expected, "parameters"]


@pytest.mark.parametrize(
    "attributes,state,expected_calls,cutoff,max_option",
    [
        ({}, {}, [], 3, None),
        ({"slider_id_uuid": "slider", "default_val_slider": 2}, {}, [2], 2, 6),
        (
            {"slider_id_uuid": "slider", "max_nr_observed": 12},
            {COMPARE_KEY: 4, "slider": "uuid", "uuid": 1},
            [4],
            4,
            12,
        ),
    ],
)
def test_selection_plot_renders_own_slider_and_preserves_no_slider_behavior(
    monkeypatch, attributes, state, expected_calls, cutoff, max_option
):
    """Quant modules get a Tab 5 slider that drives filtering; no-slider modules keep their data."""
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
    if max_option is None:
        assert ui.sliders == []
    else:
        (slider,) = ui.sliders
        assert slider["key"] == COMPARE_KEY
        assert slider["options"] == list(range(1, max_option + 1))
        assert slider["value"] == attributes.get("default_val_slider", 3)


@pytest.mark.parametrize("state,cutoff", [({}, 3), ({COMPARE_KEY: 2}, 2), ({COMPARE_KEY: 5}, 5)])
def test_comparison_plots_receive_cutoff_filtered_intermediates(monkeypatch, state, cutoff):
    """Figure-backed tabs (e.g. low-input accuracy vs abundance) use the same cutoff as the overlap."""
    ui = RecordingStreamlit(state)
    ui.subheader = lambda *args: None
    ui.tabs = lambda titles: [nullcontext() for _ in titles]
    monkeypatch.setattr(comparison, "st", ui)
    tables = {
        "WF1": pd.DataFrame({"precursor ion": ["A|Z=2", "B/2", "C/2"], "nr_observed": [1, 3, 5]}),
        "WF2": pd.DataFrame({"precursor ion": ["A/2", "B/2", "D/2"], "nr_observed": [2, 4, 6]}),
    }
    originals = {key: table.copy(deep=True) for key, table in tables.items()}
    monkeypatch.setattr(
        comparison,
        "_load_workflow_data",
        lambda variables, workflow_id: {"metadata": {"old_new": "old"}, "performance_data": tables[workflow_id]},
    )
    received = {}

    def generate(intermediates, **kwargs):
        received.update(intermediates)
        return {"accuracy_vs_abundance": object()}

    generator = SimpleNamespace(
        get_comparison_plot_layout=lambda: [{"name": "accuracy_vs_abundance", "title": "Accuracy"}],
        get_comparison_plot_descriptions=lambda: {},
        generate_comparison_plots=generate,
    )
    module = SimpleNamespace(get_plot_generator=lambda **kwargs: generator)
    variables = SimpleNamespace(slider_id_uuid="slider", all_datapoints_submitted="submitted")
    comparison._compare_workflows(variables, module, "WF1", "WF2")

    for workflow_id, table in tables.items():
        kept = received[workflow_id]
        assert (kept["nr_observed"] >= cutoff).all()
        assert len(kept) == (table["nr_observed"] >= cutoff).sum()
        assert not kept["precursor ion"].str.contains("|Z=", regex=False).any()
        pd.testing.assert_frame_equal(table, originals[workflow_id])
    assert str(cutoff) in ui.captions[0]
