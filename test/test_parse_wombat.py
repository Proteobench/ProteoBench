import pandas as pd
import pytest

from proteobench.io.parsing import parse_ion, parse_peptidoform


@pytest.mark.parametrize("loader", [parse_ion._load_wombat, parse_peptidoform._load_wombat])
def test_wombat_drops_shared_flashlfq_peaks(tmp_path, loader):
    path = tmp_path / "wombat.csv"
    pd.DataFrame(
        {"modified_peptide": ["PEPTIDEK", "PEPAK|PEPBK"], "protein_group": ["P1_HUMAN", "P2_YEAST,P3_ECOLI"]}
    ).to_csv(path, index=False)
    assert loader(path)["modified_peptide"].tolist() == ["PEPTIDEK"]
