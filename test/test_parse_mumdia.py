import os

import pandas as pd
import pytest

from proteobench.io.parsing.parse_ion import load_input_file
from proteobench.io.parsing.parse_settings import ParseSettingsBuilder

TEST_DIR = os.path.dirname(__file__)
QUANT_FILE = os.path.join(TEST_DIR, "data/quant/quant_lfq_ion_DIA_AIF/MuMDIA_0.17.0_precursors_sample.tsv")
ENTRAPMENT_FILE = os.path.join(TEST_DIR, "data/entrapment/MuMDIA_0.17.0_precursors_entrapment_sample.tsv")
SETTINGS = os.path.abspath(os.path.join(TEST_DIR, "..", "proteobench", "io", "parsing", "io_parse_settings"))
RUN = "LFQ_Orbitrap_AIF_Condition_A_Sample_Alpha_01"


def test_normalised_columns_are_read_under_the_run_name():
    raw = pd.read_csv(QUANT_FILE, sep="\t")
    loaded = load_input_file(QUANT_FILE, "MuMDIA")
    assert not [c for c in loaded.columns if c.startswith(("quantity_", "normalised_"))]
    pd.testing.assert_series_equal(loaded[RUN], raw["normalised_" + RUN], check_names=False)


def test_recipe_columns_are_preferred(tmp_path):
    """Newer MuMDIA versions add recipe_<run>, the value of its default quantification recipe."""
    raw = pd.read_csv(QUANT_FILE, sep="\t")
    runs = [c[len("quantity_") :] for c in raw.columns if c.startswith("quantity_")]
    for run in runs:
        raw["recipe_" + run] = raw["quantity_" + run] * 0.5
    path = tmp_path / "precursors.tsv"
    raw.to_csv(path, sep="\t", index=False)
    loaded = load_input_file(str(path), "MuMDIA")
    assert not [c for c in loaded.columns if c.startswith(("recipe_", "quantity_", "normalised_"))]
    pd.testing.assert_series_equal(loaded[RUN], raw["recipe_" + RUN], check_names=False)


def test_quantity_columns_are_read_without_normalised_ones(tmp_path):
    raw = pd.read_csv(QUANT_FILE, sep="\t")
    path = tmp_path / "precursors.tsv"
    raw[[c for c in raw.columns if not c.startswith("normalised_")]].to_csv(path, sep="\t", index=False)
    loaded = load_input_file(str(path), "MuMDIA")
    pd.testing.assert_series_equal(loaded[RUN], raw["quantity_" + RUN], check_names=False)


def test_file_without_run_quantities_is_refused(tmp_path):
    path = tmp_path / "peptides.tsv"
    pd.DataFrame({"precursor": ["PEPTIDEK"], "charge": [2]}).to_csv(path, sep="\t", index=False)
    with pytest.raises(ValueError, match="precursors.tsv"):
        load_input_file(str(path), "MuMDIA")


def test_contaminants_are_removed_and_species_assigned():
    """Entry names carry the species suffix, accessions the contaminant prefix: both must be seen."""
    raw = pd.read_csv(QUANT_FILE, sep="\t")
    contaminants = set(raw.loc[raw["protein_ids"].str.contains("Cont_"), "precursor"])
    assert contaminants
    parse_settings = ParseSettingsBuilder(
        parse_settings_dir=os.path.join(SETTINGS, "Quant", "lfq", "DIA", "ion", "AIF"),
        module_id="quant_lfq_DIA_ion_AIF",
    ).build_parser("MuMDIA")
    prepared, replicate_to_raw = parse_settings.convert_to_standard_format(load_input_file(QUANT_FILE, "MuMDIA"))
    assert len(replicate_to_raw) == 2
    assert not prepared.empty
    assert not contaminants & set(prepared["proforma"])
    assert prepared[["HUMAN", "YEAST", "ECOLI"]].any(axis=1).all()
    assert prepared["precursor ion"].str.fullmatch(r".+/\d+").all()


def test_entrapment_table_maps_to_the_standard_columns():
    parse_settings = ParseSettingsBuilder(
        parse_settings_dir=os.path.join(SETTINGS, "entrapment", "DIA", "ion", "Astral"),
        module_id="entrapment_DIA_ion_Astral",
    ).build_parser("MuMDIA")
    standard = parse_settings.convert_to_standard_format(load_input_file(ENTRAPMENT_FILE, "MuMDIA"))
    assert {"Sequence", "Peptide", "Charge", "Q-Value"} <= set(standard.columns)
    assert standard["Q-Value"].between(0, 0.01).all()
