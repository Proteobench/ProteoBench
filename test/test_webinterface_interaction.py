"""Interaction tests for the Streamlit web interface.

These go beyond the smoke tests (``test_webinterface_smoke``) by driving real
widgets through ``streamlit.testing.v1.AppTest`` against a realistic public
dataset, and by exercising the submission backend:

* Tab 1 result slider: set it across its range and confirm the
  filter/recompute/plot pipeline survives at the boundary thresholds.
* Tab 2 software selector: change the selected tool and confirm the page
  re-runs cleanly with the new selection.
* Submission: drive the full MaxQuant and Custom flow with local storage and
  mock only GitHub publication.

The whole module is skipped when the streamlit web stack is not installed.
"""

import json
import os
import sys
from pathlib import Path
from unittest import mock

import pandas as pd
import pytest

# Skip the entire module when streamlit is unavailable (core-only dev env).
pytest.importorskip("streamlit", reason="webinterface interaction tests require the streamlit web stack")

# Ensure the sibling helper module is importable regardless of pytest import mode.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from webinterface_apptest_utils import EMPTY_DATAPOINTS, mocked_backend, new_app  # noqa: E402

from proteobench.github.gh import GithubProteobotRepo  # noqa: E402
from proteobench.io.params import ProteoBenchParameters  # noqa: E402
from proteobench.modules.quant.quant_lfq_ion_DDA_QExactive import DDAQuantIonModuleQExactive  # noqa: E402

pytestmark = pytest.mark.usefixtures("quant_fasta_dir")

QEXACTIVE_PAGE = "pages/2_Quant_LFQ_DDA_ion_QExactive.py"
TESTDATA_DIR = os.path.join(os.path.dirname(__file__), "data/quant/quant_lfq_ion_DDA_QExactive")
MAXQUANT_FILE = os.path.join(TESTDATA_DIR, "MaxQuant_evidence_sample.txt")
MAXQUANT_PARAMS_FILE = os.path.join(os.path.dirname(__file__), "params", "mqpar_MQ1.6.3.3_MBR.xml")

# Minimal valid user input for the benchmarking pipeline (mirrors the module test).
USER_INPUT = {
    "software_name": "MaxQuant",
    "software_version": "1.0",
    "search_engine_version": "1.0",
    "search_engine": "MaxQuant",
    "ident_fdr_psm": 0.01,
    "ident_fdr_peptide": 0.05,
    "ident_fdr_protein": 0.1,
    "enable_match_between_runs": 1,
    "precursor_mass_tolerance": "0.02 Da",
    "fragment_mass_tolerance": "0.02 Da",
    "enzyme": "Trypsin",
    "allowed_miscleavages": 1,
    "min_peptide_length": 6,
    "max_peptide_length": 30,
}


@pytest.fixture(scope="module")
def benchmarked_datapoints() -> pd.DataFrame:
    """Run the real QExactive pipeline once to obtain a valid one-row datapoint frame.

    Produces a genuine ``results`` structure (thresholds 1..6) and a real
    ``software_name`` so the public-results plot and table render as in production.
    GitHub access is mocked so no network or clone occurs.
    """
    with (
        mock.patch.object(GithubProteobotRepo, "clone_repo", lambda self: None),
        mock.patch.object(GithubProteobotRepo, "read_results_json_repo", lambda self: EMPTY_DATAPOINTS.copy()),
    ):
        module = DDAQuantIonModuleQExactive("")
        _, all_datapoints, _ = module.benchmarking(MAXQUANT_FILE, "MaxQuant", USER_INPUT, None)
    assert len(all_datapoints) == 1
    return all_datapoints


def test_tab1_slider_drives_recompute_without_error(benchmarked_datapoints, monkeypatch):
    """Driving the Tab 1 result slider across its range re-runs the page cleanly."""
    with mocked_backend(datapoints=benchmarked_datapoints):
        app_test = new_app(QEXACTIVE_PAGE, monkeypatch)
        app_test.run()
        assert not app_test.exception, f"initial render raised: {[e.message for e in app_test.exception]}"

        # The Tab 1 main slider (st.select_slider) is the first select_slider on the page.
        assert len(app_test.select_slider) >= 1, "expected at least one select_slider on the page"
        slider = app_test.select_slider[0]
        options = list(slider.options)
        assert len(options) >= 2, f"slider should expose a range of thresholds, got {options}"

        # Drive to both extremes; each setting recomputes metrics from the results dict.
        # options/value may differ in type (e.g. formatted '1' vs underlying 1), so compare as strings.
        for target in (options[0], options[-1]):
            app_test.select_slider[0].set_value(target).run()
            assert (
                not app_test.exception
            ), f"setting slider to {target} raised: {[e.message for e in app_test.exception]}"
            assert str(app_test.select_slider[0].value) == str(target)


def test_tab1_shows_next_submission_suggestion(benchmarked_datapoints, monkeypatch):
    """Tab 1 shows a "What should I submit next?" box, and its button moves to another suggestion."""
    with mocked_backend(datapoints=benchmarked_datapoints):
        app_test = new_app(QEXACTIVE_PAGE, monkeypatch)
        app_test.run()
        assert not app_test.exception
        assert any("What should I submit next?" in e.label for e in app_test.expander)
        before = [m.value for m in app_test.markdown]
        next(b for b in app_test.button if b.label == "Show another suggestion").click().run()
        assert not app_test.exception
        assert [m.value for m in app_test.markdown] != before

        # Past the last suggestion: the easter egg, then a button back to the first one.
        app_test.session_state["_next_submission_idx_tab1"] = 10**6
        app_test.run()
        assert any("all suggestions for this module" in m.value for m in app_test.markdown)
        next(b for b in app_test.button if b.label == "See suggestions again").click().run()
        assert not app_test.exception
        assert any(b.label == "Show another suggestion" for b in app_test.button)


def test_home_shows_next_submission_box(monkeypatch):
    """The home page has its own "What should I submit next?" box below the submissions chart."""
    with mocked_backend(home=True):
        app_test = new_app("Home.py", monkeypatch)
        app_test.run()
        assert not app_test.exception
        headers = [h.value for h in app_test.subheader]
        assert headers.index("What should I submit next?") > headers.index("Submissions per module")
        assert any(b.label == "Show another suggestion" for b in app_test.button)


def test_home_shows_suggestions_and_leaderboard_without_tour(monkeypatch):
    """The optional tour can fail to import without hiding the submission features."""
    monkeypatch.setitem(sys.modules, "streamlit_tour", None)
    leaderboard = pd.DataFrame([{"submitter_name": "Example", "submitter_provider": "github", "submissions": 2}])
    extra = [mock.patch("pages.base_pages.utils.leaderboard.get_leaderboard_data", return_value=leaderboard)]
    with mocked_backend(home=True, extra_patches=extra):
        app_test = new_app("Home.py", monkeypatch)
        app_test.secrets["auth"] = {"github": {"client_id": "test"}}
        app_test.run()
        assert not app_test.exception
        headers = [h.value for h in app_test.subheader]
        assert "What should I submit next?" in headers
        assert "Top Submitters" in headers
        assert any("Get recognized for your benchmark contributions!" in m.value for m in app_test.markdown)


@pytest.mark.parametrize(
    "url,prefix,expected",
    [
        ("http://localhost:8501/module", "", "http://localhost:8501"),
        ("https://preview.example.org/portal/pb/", "portal/pb", "https://preview.example.org/portal/pb/"),
        ("https://preview.example.org/portal/pb/module?x=1", "/portal/pb/", "https://preview.example.org/portal/pb/"),
    ],
)
def test_oauth_returns_to_home(url, prefix, expected):
    from pages.base_pages.utils import auth

    with mock.patch.object(auth, "st") as ui:
        ui.context.url = url
        ui.get_option.return_value = prefix
        assert auth._get_redirect_uri() == expected
        ui.get_option.assert_called_once_with("server.baseUrlPath")


def test_github_signin_across_tabs():
    """Exercise the real auth code with a simulated browser and GitHub responses."""
    import base64
    import hashlib
    from urllib.parse import parse_qs, urlsplit

    from pages.base_pages.utils import auth

    home = "https://preview.example.org/portal/pb/"
    cookies = {}

    def write_cookie(name, value, **options):
        assert options["path"] == "/portal/pb/"
        assert options["secure"]
        cookies[name] = value

    with (
        mock.patch.object(auth, "st") as ui,
        mock.patch.object(auth, "_HANDLED_CODES", set()),
        mock.patch("extra_streamlit_components.CookieManager") as manager,
        mock.patch.object(auth, "requests") as github,
    ):
        ui.secrets = {
            "auth": {
                "github": {"client_id": "app", "client_secret": "test-only"},
                "use_cookies": True,
                "cookie_secret": "a" * 48,
            }
        }
        ui.context.url = home + "module"
        ui.get_option.return_value = "portal/pb"
        ui.session_state = {}
        ui.context.cookies = {}
        manager.return_value.set.side_effect = write_cookie
        link = auth._github_auth_url("_module")
        params = parse_qs(urlsplit(link).query)
        assert params["redirect_uri"] == [home]
        assert "scope" not in params
        assert params["code_challenge_method"] == ["S256"]
        state = params["state"][0]
        verifier = cookies[f"pb_oauth_{state}"]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        assert params["code_challenge"] == [challenge]
        assert verifier not in link

        ui.session_state = {}
        ui.context.url = home
        for bad_state in ("github", "", state):
            ui.query_params = {"code": "trial", "state": bad_state}
            auth.handle_oauth_callback_if_pending()
            assert not ui.query_params
            github.post.assert_not_called()

        ui.context.cookies = cookies.copy()
        github.post.return_value.json.return_value = {"access_token": "provider-token"}
        github.get.return_value.json.return_value = {"login": "example", "name": "Example"}
        ui.query_params = {"code": "trial", "state": state}
        auth.handle_oauth_callback_if_pending()
        assert not ui.query_params
        assert github.post.call_args.kwargs["data"]["redirect_uri"] == home
        assert github.post.call_args.kwargs["data"]["code_verifier"] == verifier
        assert auth.get_current_user()["id"] == "example"
        assert "provider-token" not in str(ui.session_state)

        ui.session_state = {}
        ui.query_params = {"code": "trial", "state": state}
        auth.handle_oauth_callback_if_pending()
        github.post.assert_called_once()
        with mock.patch.object(auth, "_watch_identity", return_value={"token": cookies["pb_auth"]}):
            auth._restore_user_from_cookie("_module")
        assert auth.get_current_user()["id"] == "example"
        with mock.patch.object(auth, "_watch_identity", return_value={"token": ""}):
            auth._restore_user_from_cookie("_home")
        assert auth.get_current_user() is None
        ui.rerun.assert_called_once()
        auth.sign_out()
        assert auth._process_pending_signout()
        assert not cookies["pb_auth"]
        assert manager.return_value.set.call_args.kwargs["max_age"] == 0


def test_module_signin_with_cookies(monkeypatch):
    """All module tab headers must render together without duplicate cookie keys."""
    with mocked_backend():
        app_test = new_app(QEXACTIVE_PAGE, monkeypatch)
        app_test.secrets["auth"] = {"github": {"client_id": "test"}, "cookie_secret": "x" * 48, "use_cookies": True}
        app_test.run()
        assert not app_test.exception
        assert len([p for p in app_test.get("popover") if p.proto.popover.label == "Sign in"]) >= 2


def test_tab2_software_selector_changes_selection(benchmarked_datapoints, monkeypatch):
    """Selecting a different tool in the Tab 2 software selector re-runs cleanly."""
    with mocked_backend(datapoints=benchmarked_datapoints):
        app_test = new_app(QEXACTIVE_PAGE, monkeypatch)
        app_test.run()
        assert not app_test.exception

        selector = app_test.selectbox(key="software_tool_selector")
        options = list(selector.options)
        assert len(options) >= 2, f"expected multiple software options, got {options}"

        # Pick an option different from the current selection.
        target = next(opt for opt in options if opt != selector.value)
        app_test.selectbox(key="software_tool_selector").select(target).run()

        assert not app_test.exception, f"changing software raised: {[e.message for e in app_test.exception]}"
        assert app_test.selectbox(key="software_tool_selector").value == target


def test_precomputed_points_cannot_bypass_archive(benchmarked_datapoints):
    """Only the workflow with original inputs may publish an APB point."""
    with mocked_backend():
        module = DDAQuantIonModuleQExactive("")
        with pytest.raises(ValueError, match="original uploads"):
            module.clone_pr(benchmarked_datapoints.copy(), ProteoBenchParameters(), remote_git="")


@pytest.mark.parametrize(
    "tool,filename", [("MaxQuant", "MaxQuant_evidence_sample.txt"), ("Custom", "CustomFormat_DDA_quant_ions_test.txt")]
)
def test_tab2_file_upload_runs_benchmarking(monkeypatch, tool, filename):
    """Upload a result file through the real file_uploader and run the Tab 2 benchmarking flow.

    Exercises the full upload path: file_uploader -> temp-file write -> parse ->
    ionmodule.benchmarking -> submitted datapoint, ending in the success message.
    streamlit>=1.58's AppTest supports driving st.file_uploader directly.
    """
    source = Path(TESTDATA_DIR) / filename
    content = source.read_bytes()
    with mocked_backend():
        app_test = new_app(QEXACTIVE_PAGE, monkeypatch)
        app_test.run()

        # The software selector is outside the form; set it before submitting.
        app_test.selectbox(key="software_tool_selector").set_value(tool).run()
        assert not app_test.exception

        # Upload the result file to the main uploader and submit the form.
        app_test.file_uploader[0].upload(filename, content)
        submit = next(b for b in app_test.button if b.label == "Parse and bench")
        submit.click().run()

    assert not app_test.exception, f"submission run raised: {[e.message for e in app_test.exception]}"
    assert any(
        "submitted successfully" in str(info.value) for info in app_test.info
    ), f"expected success message; infos seen: {[info.value for info in app_test.info]}"

    with mocked_backend():
        module = DDAQuantIonModuleQExactive("")
        param_files = (Path(MAXQUANT_PARAMS_FILE),) if tool == "MaxQuant" else ()
        wide, points, result = module.benchmarking(source, tool, {}, pd.DataFrame(), parameter_files=param_files)
    if param_files:
        assert points.iloc[-1].ident_fdr_psm == 0.01
    ui_point = app_test.session_state["all_datapoints_submitted"].iloc[-1]
    assert set(ui_point.results) == set("123456")
    assert ui_point.results == points.iloc[-1].results
    assert (
        ui_point.results == json.loads(next(iter(result.layers.values())).analysis.scores.model_dump_json())["results"]
    )
    pd.testing.assert_frame_equal(app_test.session_state["result_perf"], wide)


def test_tab6_full_submission_via_ui(monkeypatch, apb_store):
    """Drive the complete submission UI: benchmark -> metadata upload -> confirm -> submit.

    Exercises Tab 2 (result upload + benchmark) followed by Tab 6 (parameter-file
    upload, parameter form, confirmation checkbox, and the final upload button),
    ending in the pull-request creation. GitHub I/O (`clone_pr`) and the
    FASTA-backed submission validation are mocked so no network is touched.

    Uses MaxQuant so the run also exercises the MaxQuant-specific fixed-modification
    rewriting in submit_to_repository (the path that previously crashed).
    """
    res_content = Path(MAXQUANT_FILE).read_bytes()
    params_content = Path(MAXQUANT_PARAMS_FILE).read_bytes()
    clone_pr = mock.Mock(return_value="https://github.com/proteobench-testing/test-quant/pull/777")

    extra = [
        mock.patch("proteobench.modules.apb_submission.publish_point", clone_pr),
    ]
    with mocked_backend(extra_patches=extra):
        app_test = new_app(QEXACTIVE_PAGE, monkeypatch)
        app_test.run()

        # Tab 2: benchmark a MaxQuant result file (provides the datapoint to submit).
        app_test.selectbox(key="software_tool_selector").set_value("MaxQuant").run()
        app_test.file_uploader[0].upload("MaxQuant_evidence_sample.txt", res_content)
        next(b for b in app_test.button if b.label == "Parse and bench").click().run()
        assert not app_test.exception, f"benchmark step raised: {[e.message for e in app_test.exception]}"

        # Tab 6: upload the parameter file -> parameter form + confirmation checkbox appear.
        meta_uploader = next(u for u in app_test.file_uploader if u.label == "Meta data for searches")
        meta_uploader.upload("mqpar.xml", params_content).run()
        assert not app_test.exception, f"metadata upload raised: {[e.message for e in app_test.exception]}"

        # Confirm metadata correctness -> the final upload button is rendered.
        confirm = next(c for c in app_test.checkbox if "confirm that the metadata is correct" in c.label)
        confirm.set_value(True).run()
        assert not app_test.exception

        # Click the final "I really want to upload it" button -> pull request creation.
        next(b for b in app_test.button if "really want to upload" in b.label).click().run()

    assert not app_test.exception, f"submission raised: {[e.message for e in app_test.exception]}"
    assert clone_pr.called, [err.value for err in app_test.error]
    assert not clone_pr.call_args.args[0]["submitter_id"]
    assert list(apb_store.glob("*/*.zip"))


def test_suggestions_page_opens_the_linked_module(monkeypatch):
    """A module page links to the suggestions page with ?module=...; that module's section comes first, open."""
    with mocked_backend(home=True):
        app_test = new_app("pages/15_Submission_suggestions.py", monkeypatch)
        app_test.query_params["module"] = "quant_lfq_DIA_ion_diaPASEF"
        app_test.run()
        assert not app_test.exception
        module_sections = [e for e in app_test.tabs[1].expander]
        assert module_sections[0].label == "Quant LFQ DIA ion diaPASEF"
        assert module_sections[0].proto.expanded
        assert not any(e.proto.expanded for e in module_sections[1:])


def test_tab6_submission_stamps_signed_in_submitter(monkeypatch, apb_store):
    """A signed-in user's identity ends up on the submitted datapoint row.

    Regression test: the datapoint row is created back in Tab 2 at upload time
    (ionmodule.benchmarking), before generate_submitter_identity ever runs (it
    only runs in Tab 6, right before the final submit). Setting submitter_id/
    submitter_name/submitter_provider on the live ``user_input`` dict in Tab 6
    has no effect on that already-created row unless something writes the
    identity back into it -- previously nothing did, so every submission went
    out with an empty submitter regardless of sign-in state. See
    create_pull_request's identity-stamping step.
    """
    res_content = Path(MAXQUANT_FILE).read_bytes()
    params_content = Path(MAXQUANT_PARAMS_FILE).read_bytes()
    clone_pr = mock.Mock(return_value="https://github.com/proteobench-testing/test-quant/pull/778")
    signed_in_user = {"provider": "github", "id": "rodvrees", "name": "Robbin Bouwmeester", "avatar_url": None}

    extra = [
        mock.patch("proteobench.modules.apb_submission.publish_point", clone_pr),
        mock.patch("pages.base_pages.utils.auth.get_current_user", lambda: signed_in_user),
    ]
    with mocked_backend(extra_patches=extra):
        app_test = new_app(QEXACTIVE_PAGE, monkeypatch)
        app_test.run()

        app_test.selectbox(key="software_tool_selector").set_value("MaxQuant").run()
        app_test.file_uploader[0].upload("MaxQuant_evidence_sample.txt", res_content)
        next(b for b in app_test.button if b.label == "Parse and bench").click().run()
        assert not app_test.exception, f"benchmark step raised: {[e.message for e in app_test.exception]}"

        meta_uploader = next(u for u in app_test.file_uploader if u.label == "Meta data for searches")
        meta_uploader.upload("mqpar.xml", params_content).run()
        assert not app_test.exception, f"metadata upload raised: {[e.message for e in app_test.exception]}"

        confirm = next(c for c in app_test.checkbox if "confirm that the metadata is correct" in c.label)
        confirm.set_value(True).run()
        assert not app_test.exception

        next(b for b in app_test.button if "really want to upload" in b.label).click().run()

    assert not app_test.exception, f"submission raised: {[e.message for e in app_test.exception]}"
    assert clone_pr.called, [err.value for err in app_test.error]
    new_row = clone_pr.call_args.args[0]
    assert "Robbin Bouwmeester (github: rodvrees)" in new_row["submission_comments"]
    assert new_row["submitter_id"] == "rodvrees"
    assert new_row["submitter_name"] == "Robbin Bouwmeester"
    assert new_row["submitter_provider"] == "github"


@pytest.mark.parametrize("page", [QEXACTIVE_PAGE, "pages/12_Entrapment_DIA_ion_Astral.py"])
def test_parameterless_custom_submission(monkeypatch, apb_store, page, tmp_path):
    """Custom results reach the confirmation and publication steps without parameters."""
    if page == QEXACTIVE_PAGE:
        source = Path(TESTDATA_DIR) / "CustomFormat_DDA_quant_ions_test.txt"
    else:
        from proteobench.modules.quant.apb_workflow import module_fasta
        from proteobench.io.parsing.apb_settings import ENTRAPMENT_MODULE

        module_fasta(ENTRAPMENT_MODULE).write_text(
            ">sp|AAAAR_target|AAAAR_target\nAAAAR\n>sp|AAGAR_p_target|AAGAR_p_target\nAAGAR\n"
        )
        source = tmp_path / "custom.tsv"
        source.write_text("Peptide\tSequence\tCharge\tQ-Value\nAAAAR\tAAAAR\t2\t0.001\nAAGAR\tAAGAR\t2\t0.002\n")
    publish = mock.Mock(return_value="https://github.com/proteobench-testing/test-custom/pull/1")
    with mocked_backend(extra_patches=[mock.patch("proteobench.modules.apb_submission.publish_point", publish)]):
        app = new_app(page, monkeypatch)
        app.run()
        app.selectbox(key="software_tool_selector").set_value("Custom").run()
        app.file_uploader[0].upload(source.name, source.read_bytes())
        next(b for b in app.button if b.label == "Parse and bench").click().run()
        assert not app.exception, [err.message for err in app.exception]
        confirm = next((c for c in app.checkbox if "confirm that the metadata is correct" in c.label), None)
        assert confirm is not None, [err.value for err in app.error]
        confirm.set_value(True).run()
        next(b for b in app.button if "really want to upload" in b.label).click().run()
        assert not app.exception, [err.message for err in app.exception]
        assert publish.call_count == 1, [err.value for err in app.error]
        if page != QEXACTIVE_PAGE:
            assert "submitter_id" not in publish.call_args.args[0]
