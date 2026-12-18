import pandas as pd
import pytest

from proteobench.io.parsing.parse_ion import load_input_file
from proteobench.io.parsing.parse_settings import ParseSettingsBuilder
from proteobench.modules.constants import MODULE_SETTINGS_DIRS


@pytest.mark.parametrize("include_accessions", [True, False])
def test_alphadia_v2_contaminants_and_species(tmp_path, include_accessions):
    """The contaminant prefix is in pg.proteins, while species suffixes are in pg.genes."""
    module = "quant_lfq_DIA_ion_Astral_lowinput"
    settings = ParseSettingsBuilder(MODULE_SETTINGS_DIRS[module], module).build_parser("AlphaDIA")
    rows = [
        ("AAQEEYVK", "ALDOA_RABIT;ALDOA_HUMAN", "Cont_P00883;P04075"),
        ("PEPTIDEK", "ALDOA_HUMAN", "P04075"),
        ("AGLSTVR", "ALDOA_HUMAN", None),
    ]
    data = pd.DataFrame(
        [
            {
                "precursor.sequence": sequence,
                "precursor.charge": 2,
                "precursor.mods": "",
                "precursor.mod_sites": "",
                "precursor.intensity": 100.0,
                "raw.name": run,
                "pg.genes": genes,
                "pg.proteins": proteins,
            }
            for run in settings.condition_mapper
            for sequence, genes, proteins in rows
        ]
    )
    if not include_accessions:
        data = data.drop(columns="pg.proteins")
    path = tmp_path / "precursors.parquet"
    data.to_parquet(path, index=False)

    prepared, _ = settings.convert_to_standard_format(load_input_file(str(path), "AlphaDIA"))
    expected = {"PEPTIDEK/2", "AGLSTVR/2"}
    if not include_accessions:
        expected.add("AAQEEYVK/2")
    assert set(prepared["precursor ion"]) == expected
    assert prepared["HUMAN"].all()
