"""Exercise real parsing, validation, durable storage and GitHub retries without network access."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pytest
from apb2.api import read_parsed_levels, sidecar_path
from github import UnknownObjectException

import resubmit_datapoints
from proteobench.github import apb
from proteobench.io.submission_archive import input_paths, read_metadata, restore_inputs, stage_inputs
from proteobench.modules import apb_submission as workflow
from proteobench.utils.server_io import make_submission

MODULE = "quant_lfq_DDA_ion_QExactive"
CLASS = "DDAQuantIonModuleQExactive"
ROOT = Path(__file__).parent
DDA = ROOT / "data/quant/quant_lfq_ion_DDA_QExactive"
UPLOAD = dict(
    input_type="MaxQuant",
    input_file=DDA / "MaxQuant_evidence_sample.txt",
    param_file=[ROOT / "params/mqpar_MQ1.6.3.3_MBR.xml"],
    corrections={"software_version": "reviewed"},
    user_comments="Reviewed search",
    submitter_id="user1",
    submitter_name="Example",
    submitter_provider="github",
)
CUSTOM = dict(input_type="Custom", input_file=DDA / "CustomFormat_DDA_quant_ions_test.txt")
URL = f"https://github.com/proteobench-testing/test-{MODULE}/pull/12"


@pytest.fixture
def publish(monkeypatch):
    mocked = Mock(return_value=URL)
    monkeypatch.setattr(workflow, "publish_point", mocked)
    return mocked


def test_original_inputs_alone_regenerate_scores(apb_store, publish, monkeypatch):
    assert make_submission([UPLOAD], module_name=CLASS) == [URL]
    original = publish.call_args.args[0]
    assert original["software_version"] == "reviewed"
    assert "Example (github: user1)" in original["submission_comments"]
    (archive,) = apb_store.glob("*/*.zip")
    assert archive.parent.name == original["intermediate_hash"]
    with ZipFile(archive) as stored:
        assert stored.read("inputs/0/MaxQuant_evidence_sample.txt") == UPLOAD["input_file"].read_bytes()
        assert stored.read("inputs/1/mqpar_MQ1.6.3.3_MBR.xml") == UPLOAD["param_file"][0].read_bytes()
        assert "result_performance.csv" in stored.namelist()
        output = archive.parent / "scored.h5ad"
        stored.extract(output.name, output.parent)
        stored.extract(sidecar_path(output).name, output.parent)
        assert "peptidoform_ion" in read_parsed_levels(output).levels
        output.unlink()
        sidecar_path(output).unlink()
        imports = {k: stored.read(k) for k in stored.namelist() if k.startswith("inputs/") or k == "submission.json"}
    with ZipFile(archive, "w") as stored:
        for name, data in imports.items():
            stored.writestr(name, data)
    assert list(archive.parent.iterdir()) == [archive]
    real_score = workflow.analyze_quant_upload
    scored = Mock(wraps=real_score)
    monkeypatch.setattr(workflow, "analyze_quant_upload", scored)
    old_builder = workflow.quant_datapoint

    def changed_format(*args):
        point = old_builder(*args)
        point["fresh_field"] = "added"
        return point

    monkeypatch.setattr(workflow, "quant_datapoint", changed_format)
    regenerated, url = workflow.rescore_upload(archive, apb_store, True)
    assert regenerated == {**original, "fresh_field": "added"}
    assert scored.call_count == 1
    assert url == URL and publish.call_args.kwargs["replace"]
    assert read_metadata(archive)["corrections"] == UPLOAD["corrections"]
    assert len(list(apb_store.glob("*/*.zip"))) == 1


def test_custom_batch_and_failed_publication_retry(apb_store, publish):
    publish.side_effect = [RuntimeError("GitHub unavailable"), URL]
    with pytest.raises(RuntimeError, match="unavailable"):
        make_submission([CUSTOM], module_name=CLASS)
    (archive,) = apb_store.glob("*/*.zip")
    assert len(read_metadata(archive)["files"]) == 1
    assert make_submission([CUSTOM], module_name=CLASS) == [URL]
    assert publish.call_args_list[0] == publish.call_args_list[1]
    assert not publish.call_args.args[0]["submitter_id"]
    with pytest.raises(ValueError, match="Duplicate"):
        make_submission([{**CUSTOM, "submitter_id": "someone-else"}], module_name=CLASS)
    assert publish.call_count == 2


def test_broken_inputs_withheld_per_submission(apb_store, publish, caplog):
    make_submission([UPLOAD, CUSTOM], module_name=CLASS)
    archives = sorted(apb_store.glob("*/*.zip"))
    with ZipFile(archives[0]) as stored:
        metadata = stored.read("submission.json")
    with ZipFile(archives[0], "w") as stored:
        stored.writestr("submission.json", metadata)
    before = archives[0].read_bytes()
    args = SimpleNamespace(
        hash=None,
        module=None,
        software=None,
        create_pr=True,
        output_dir=None,
        dry_run=False,
        no_zip=False,
        delete_failed=False,
    )
    publish.reset_mock()
    assert resubmit_datapoints.rescore_archives(args, apb_store) == 1
    assert archives[0].parent.name in caplog.text and "withheld" in caplog.text
    assert archives[0].read_bytes() == before
    assert publish.call_count == 1
    assert publish.call_args.args[0]["intermediate_hash"] == archives[1].parent.name


def test_validation_and_storage_failure_prevent_publishing(apb_store, publish, monkeypatch):
    with pytest.raises(ValueError, match="Missing search parameters"):
        make_submission([{**UPLOAD, "param_file": []}], module_name=CLASS)
    with monkeypatch.context() as patch:
        patch.setattr(workflow, "store_submission", Mock(side_effect=OSError("disk full")))
        with pytest.raises(OSError, match="disk full"):
            make_submission([UPLOAD], module_name=CLASS)
    assert not list(apb_store.glob("*/*.zip"))
    publish.assert_not_called()


def test_mixed_originals_preserve_order_and_names(tmp_path):
    sources = []
    for index, name in enumerate(("main.tsv", "other.tsv", "config.xml", "search.txt", "config.xml")):
        path = tmp_path / str(index) / name
        path.parent.mkdir()
        path.write_bytes(bytes([index]))
        sources.append(path)
    files = stage_inputs(tmp_path, *sources[:2], sources[2:])
    assert [item["role"] for item in files] == ["primary", "secondary", "parameter", "parameter", "parameter"]
    archive = tmp_path / "originals.zip"
    with ZipFile(archive, "w") as stored:
        for path in (tmp_path / "inputs").glob("*/*"):
            stored.write(path, path.relative_to(tmp_path))
    restored = tmp_path / "restored"
    restore_inputs(archive, restored, files)
    primary, secondary, params = input_paths(restored, files)
    assert [(p.name, p.read_bytes()) for p in (primary, secondary, *params)] == [
        (p.name, p.read_bytes()) for p in sources
    ]


def test_real_publisher_confirms_url_and_recovers_pending_pr(apb_store, monkeypatch):
    target = apb.destination(MODULE)
    client = Mock()
    repo = client.get_repo.return_value
    repo.full_name = target["repository"]
    repo.default_branch = "main"
    repo.owner.login = "proteobench-testing"
    repo.get_branch.side_effect = [
        Mock(commit=Mock(sha="base")),
        UnknownObjectException(404, {}, {}),
        Mock(commit=Mock(sha="base")),
        Mock(commit=Mock(sha="head")),
    ]
    repo.get_pulls.side_effect = [[], [Mock(html_url=URL)]]
    repo.create_pull.return_value.html_url = "Unable to create PR"
    key = "b" * 40
    point = dict(intermediate_hash=key, id="fresh", submission_comments="reviewed")
    content = (json.dumps(point, indent=2, sort_keys=True) + "\n").encode()
    blob = hashlib.sha1(f"blob {len(content)}\0".encode() + content).hexdigest()
    empty = Mock(truncated=False, tree=[])
    repo.get_git_tree.side_effect = [
        empty,
        empty,
        empty,
        Mock(truncated=False, tree=[Mock(path=key + ".json", sha=blob)]),
    ]
    from contextlib import nullcontext

    monkeypatch.setattr(apb, "Github", lambda **kwargs: nullcontext(client))
    with pytest.raises(ValueError, match="did not confirm"):
        apb.publish_point(point, target)
    assert apb.publish_point(point, target) == URL
    assert repo.create_git_ref.call_count == repo.create_file.call_count == repo.create_pull.call_count == 1
    assert repo.create_file.call_args.args[0] == key + ".json"
    assert json.loads(repo.create_file.call_args.args[2]) == point


@pytest.mark.parametrize(
    "repo",
    [
        "Proteobot/test-apb",
        "Proteobench/test-apb",
        "anndata-omics-bridge/test-apb",
        "other/test-apb",
        "proteobench-testing/production",
        "proteobench-testing/test-apb/other",
    ],
)
def test_reject_unsafe_targets(apb_store, monkeypatch, repo):
    path = apb_store.parent / "targets.json"
    path.write_text(json.dumps({MODULE: dict(repository=repo, base="main", datasets="https://example.org/")}))
    with pytest.raises(ValueError, match="Unsafe"):
        apb.destination(MODULE)


def test_old_sha1_cannot_be_duplicated_by_rescoring(apb_store, publish):
    old = "a" * 40
    folder = apb_store / old
    folder.mkdir(parents=True)
    with ZipFile(folder / f"{old}_data.zip", "w") as stored:
        stored.write(UPLOAD["input_file"], "input_file.txt")
        stored.writestr("result_performance.csv", "unrelated historical output")
    with pytest.raises(ValueError, match=old):
        make_submission([UPLOAD], module_name=CLASS)
    assert len(list(apb_store.glob("*/*.zip"))) == 1
    publish.assert_not_called()


def test_failed_replacement_keeps_the_previous_archive(apb_store, publish):
    make_submission([UPLOAD], module_name=CLASS)
    (archive,) = apb_store.glob("*/*.zip")
    before = archive.read_bytes()
    publish.side_effect = RuntimeError("failed update")
    with pytest.raises(RuntimeError, match="failed update"):
        workflow.rescore_upload(archive, apb_store, True)
    assert archive.read_bytes() == before


def test_plasma_attribution_and_leaderboard(apb_store, publish, quant_fasta_dir, tmp_path, monkeypatch):
    from apb_proteobench.api import load_packaged_module
    from proteobench.github.gh import GithubProteobotRepo
    import pandas as pd

    monkeypatch.setenv("PROTEOBENCH_FASTA_DIR", str(quant_fasta_dir))
    source = tmp_path / "plasma.tsv"
    table = pd.DataFrame(
        {
            "Sequence": ["GVFRRDTHK", "GVIFYESHGK", "LLNVINTQETALNDLK"],
            "Proteins": ["sp|P10001|AAA_HUMAN", "tr|P10002|BBB_YEAST", "sp|P10005|EEE_ECOLI"],
            "Charge": [2, 2, 3],
        }
    )
    table["Modified sequence"] = table["Sequence"]
    for i, sample in enumerate(load_packaged_module("dia_plasma").settings.samples):
        table[sample.raw_file] = [100 + i, 200 + i, 300 + i]
    table.to_csv(source, sep="\t", index=False)
    upload = dict(
        input_type="Custom",
        input_file=source,
        submitter_id="test-user",
        submitter_name="Example",
        submitter_provider="github",
    )
    make_submission([upload], module_name="DIAQuantIonModulePlasma")
    signed = publish.call_args.args[0]
    assert signed["submitter_id"] == "test-user"
    assert len(signed["results"]) == 12
    assert "test-user" not in str(signed["results"])
    other = tmp_path / "other"
    monkeypatch.setenv("PROTEOBENCH_DATA_DIR", str(other))
    make_submission([dict(input_type="Custom", input_file=source)], module_name="DIAQuantIonModulePlasma")
    anonymous = publish.call_args.args[0]
    assert not anonymous["submitter_id"]
    assert anonymous["intermediate_hash"] == signed["intermediate_hash"]
    repo = GithubProteobotRepo(clone_dir=str(tmp_path / "repo"))
    Path(repo.clone_dir).mkdir()
    for i, item in enumerate([signed, anonymous]):
        (Path(repo.clone_dir) / f"{i}.json").write_text(json.dumps(item))
    assert repo.read_submitter_stats().submitter_id.tolist() == ["test-user"]
    assert not set(workflow.IDENTITY).intersection(repo.read_results_json_repo().columns)
