import pandas as pd

from proteobench.io.parsing.parse_ion import _load_wombat


def test_wombat_drops_shared_flashlfq_peaks(tmp_path):
    path = tmp_path / "wombat.csv"
    pd.DataFrame(
        {"modified_peptide": ["PEPTIDEK", "PEPAK|PEPBK"], "protein_group": ["P1_HUMAN", "P2_YEAST,P3_ECOLI"]}
    ).to_csv(path, index=False)
    assert _load_wombat(path)["modified_peptide"].tolist() == ["PEPTIDEK"]
