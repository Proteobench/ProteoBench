"""Select vendor-specific curves and align raw evidence in Astral submissions."""

from pathlib import Path
from unittest.mock import Mock

import pandas as pd
import pytest

from proteobench.io.parsing.apb_settings import ENTRAPMENT_MODULE, upload_formats
from proteobench.io.submission_archive import read_metadata
from proteobench.modules import apb_submission as workflow
from proteobench.modules.entrapment.apb_workflow import analyze_entrapment_upload
from proteobench.modules.entrapment.entrapment_ion_DIA_Astral import DIAEntrapmentIonModuleAstral
from proteobench.modules.quant.apb_workflow import module_fasta
from proteobench.utils.server_io import make_submission

COLUMNS = [
    "Raw file",
    "Peptide",
    "Sequence",
    "Charge",
    "Q-Value",
    "Score",
    "PEP",
    "Target or Entrapment",
    "peptide_pair_index",
]


@pytest.fixture
def entrapment(tmp_path, monkeypatch):
    monkeypatch.setenv("PROTEOBENCH_FASTA_DIR", str(tmp_path))
    module_fasta(ENTRAPMENT_MODULE).write_text(
        ">sp|AAAAR_target|AAAAR_target\nAAAAR\n>sp|AAGAR_p_target|AAGAR_p_target\nAAGAR\n"
    )
    custom = tmp_path / "custom.tsv"
    custom.write_text(
        "Peptide\tSequence\tCharge\tQ-Value\nAAAAR\tAAAAR\t2\t0.001\nAAGAR\tAAGAR\t2\t0.001\nAAGAR\tAAGAR\t3\t0.003\n"
    )
    return custom


def test_anonymous_custom_entrapment_and_charge_pairing(apb_store, entrapment, monkeypatch):
    assert set(upload_formats(ENTRAPMENT_MODULE)) == {"Custom", "DIA-NN", "AlphaDIA", "Spectronaut"}
    module = DIAEntrapmentIonModuleAstral.__new__(DIAEntrapmentIonModuleAstral)
    table, points, result = module.benchmarking(entrapment, "Custom", {}, pd.DataFrame())
    assert list(table) == COLUMNS
    assert table["Raw file"].eq("").all() and table.PEP.isna().all()
    assert table.Score.tolist() == [1, 1, 3]
    assert list(result.scores) == ["layers.q_value"]
    assert len(points) == 1 and points.iloc[0].paired_FDP == 1
    assert points.iloc[0].fdp_curve[0.001]["paired_FDP"] == 0.5
    publish = Mock(return_value="https://github.com/proteobench-testing/test-entrapment/pull/1")
    monkeypatch.setattr(workflow, "publish_point", publish)
    make_submission(
        [dict(input_type="Custom", input_file=entrapment, submitter_id="private")], module_name=type(module).__name__
    )
    original = publish.call_args.args[0]
    assert not set(original).intersection(workflow.IDENTITY)
    assert "private" not in str(original)
    (archive,) = apb_store.glob("*/*.zip")
    assert read_metadata(archive)["selection"] == "layers.q_value"
    assert workflow.rescore_upload(archive, apb_store, False)[0] == original


def test_diann_library_evidence_and_custom_agree(entrapment):
    data = entrapment.with_name("report.tsv")
    rows = []
    for run, sequence, charge, library, pep in [
        ("R1", "AAAAR", 2, 0.001, 0.7),
        ("R2", "AAAAR", 2, 0.001, 0.2),
        ("R1", "AAGAR", 2, 0.001, 0.1),
        ("R2", "AAGAR", 3, 0.003, 0.8),
    ]:
        rows.append(
            [
                run,
                sequence,
                sequence,
                charge,
                sequence + str(charge),
                "P1",
                "P1",
                "P1_HUMAN",
                "GENE1",
                1000,
                0.01,
                library,
                0.02,
                pep,
            ]
        )
    pd.DataFrame(
        rows,
        columns=[
            "Run",
            "Modified.Sequence",
            "Stripped.Sequence",
            "Precursor.Charge",
            "Precursor.Id",
            "Protein.Group",
            "Protein.Ids",
            "Protein.Names",
            "Genes",
            "Precursor.Normalised",
            "Q.Value",
            "Lib.Q.Value",
            "Global.Q.Value",
            "PEP",
        ],
    ).to_csv(data, sep="\t", index=False)
    params = data.with_name("report.log.txt")
    params.write_text("DIA-NN 1.8.1 (Data-Independent Acquisition by Neural Networks)\ndiann --unimod4\n")
    table, point, result = analyze_entrapment_upload(data, "DIA-NN", {}, (params,))
    assert list(table) == COLUMNS
    assert len(result.scores) == 3
    assert point.fdp_curve == result.scores["var.library_q_value"].model_dump()["fdp_curve"]
    assert point.fdp_curve == analyze_entrapment_upload(entrapment, "Custom", {})[1].fdp_curve
    target = table[table.Peptide == "AAAAR"].iloc[0]
    assert target["Raw file"] == "R2"
    assert target.PEP == pytest.approx(0.2)


def test_spectronaut_library_value(entrapment):
    source = Path(__file__).parent / "data/quant/quant_lfq_ion_DIA_AIF/Spectronaut_test_sample_default_PG.tsv"
    df = pd.read_csv(source, sep="\t", nrows=1)
    df.loc[0, "PEP.StrippedSequence"] = "AAAAR"
    df.loc[0, "EG.ModifiedSequence"] = "_AAAAR_"
    df.loc[0, "FG.LabeledSequence"] = "_AAAAR_"
    df["EG.LibraryQvalue"] = 0.002
    df["EG.Qvalue"] = 0.01
    df["EG.PEP"] = 0.03
    path = entrapment.with_name("spectronaut.tsv")
    df.to_csv(path, sep="\t", index=False)
    table, point, result = analyze_entrapment_upload(path, "Spectronaut", {})
    assert point.reported_fdr_parsed_from_input == pytest.approx(0.002)
    assert table["Raw file"].iat[0] == df["R.FileName"].iat[0]
    assert table.PEP.iat[0] == pytest.approx(0.03)
