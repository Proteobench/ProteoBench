"""
Tests for MetaMorpheus (FlashLFQ ``AllQuantifiedPeaks.tsv``) protein handling:
``UNDEFINED`` protein-group placeholders and decoy filtering.
"""

import os

import pandas as pd
import pytest

from proteobench.io.parsing.parse_ion import load_input_file
from proteobench.io.parsing.parse_settings import ParseSettingsBuilder
from proteobench.validation import FastaReference, ModuleValidationConfig, Severity
from proteobench.validation.checks import check_protein_ids

HERE = os.path.dirname(__file__)
FASTA_FIXTURE = os.path.join(HERE, "data", "validation", "ProteoBench_validation_reference.fasta")
SETTINGS_DIR = os.path.abspath(
    os.path.join(
        HERE, "..", "proteobench", "io", "parsing", "io_parse_settings", "Quant", "lfq", "DDA", "ion", "QExactive"
    )
)
MODULE_ID = "quant_lfq_DDA_ion_QExactive"
RUN_A = "LFQ_Orbitrap_DDA_Condition_A_Sample_Alpha_01"
RUN_B = "LFQ_Orbitrap_DDA_Condition_B_Sample_Alpha_01"

# (Protein Group, Decoy Peptide, Base Sequence)
ROWS = [
    ("P10001", False, "AAAPEPTIDEK"),  # target
    ("P49327", False, "FASPEPTIDEK"),  # target
    ("DECOY_P10003", True, "KEDITPEPCCCR"),  # decoy
    ("UNDEFINED", False, "NOPROTEINK"),  # target without a protein group
    ("UNDEFINED", True, "KNIETORPON"),  # decoy without a protein group
]


def _write_tsv(path, rows):
    records = []
    for protein_group, decoy, seq in rows:
        for run in (RUN_A, RUN_B):
            records.append(
                {
                    "File Name": run,
                    "Base Sequence": seq,
                    "Full Sequence": seq,
                    "Protein Group": protein_group,
                    "Precursor Charge": 2,
                    "Peak intensity": 1.0e6,
                    "Full Sequences Mapped": 1,
                    "Decoy Peptide": decoy,
                }
            )
    pd.DataFrame(records).to_csv(path, sep="\t", index=False)
    return str(path)


@pytest.fixture
def metamorpheus_tsv(tmp_path):
    return _write_tsv(tmp_path / "AllQuantifiedPeaks.tsv", ROWS)


def _standardize(raw_df, tool="MetaMorpheus"):
    parser = ParseSettingsBuilder(parse_settings_dir=SETTINGS_DIR, module_id=MODULE_ID).build_parser(tool)
    standard_df, _ = parser.convert_to_standard_format(raw_df)
    return standard_df


def test_loader_drops_undefined_protein_groups(metamorpheus_tsv):
    raw = load_input_file(metamorpheus_tsv, "MetaMorpheus")
    assert "UNDEFINED" not in set(raw["Protein Group"])
    assert set(raw["Base Sequence"]) == {"AAAPEPTIDEK", "FASPEPTIDEK", "KEDITPEPCCCR"}


def test_loader_handles_missing_protein_group(tmp_path):
    path = _write_tsv(tmp_path / "AllQuantifiedPeaks.tsv", [ROWS[0], (None, False, "EMPTYK")])
    raw = load_input_file(path, "MetaMorpheus")
    assert set(raw["Base Sequence"]) == {"AAAPEPTIDEK"}


def test_decoys_removed_from_standard_format(metamorpheus_tsv):
    raw = load_input_file(metamorpheus_tsv, "MetaMorpheus")
    standard_df = _standardize(raw)
    assert not standard_df["Proteins"].str.contains("DECOY_").any()
    assert not standard_df["Reverse"].any()
    assert set(standard_df["Sequence"]) == {"AAAPEPTIDEK", "FASPEPTIDEK"}


def test_protein_check_passes_for_metamorpheus(metamorpheus_tsv):
    raw = load_input_file(metamorpheus_tsv, "MetaMorpheus")
    standard_df = _standardize(raw)
    config = ModuleValidationConfig.from_parse_settings(SETTINGS_DIR, MODULE_ID, "MetaMorpheus")
    issues = check_protein_ids(standard_df, FastaReference.from_path(FASTA_FIXTURE), config)

    assert not [i for i in issues if i.severity == Severity.ERROR]
    assert issues[0].code == "protein_ids_ok"
    assert issues[0].observed["n_unique"] == 2


ALPHAPEPT_FILE = os.path.join(HERE, "data", "quant", "quant_lfq_ion_DDA_QExactive", "AlphaPept_subset.csv")


def test_alphapept_decoys_removed_from_standard_format():
    """AlphaPept maps ``decoy`` to ``Reverse``; its REV__ decoys must not reach the standardized data."""
    raw = load_input_file(ALPHAPEPT_FILE, "AlphaPept")
    assert raw["decoy"].any()
    standard_df = _standardize(raw, "AlphaPept")
    assert not standard_df["Proteins"].str.startswith("REV__").any()


@pytest.mark.parametrize("instrument", ["QExactive", "Astral"])
def test_alphapept_decoy_filter_per_module(instrument):
    """The decoy filter must be active for every AlphaPept parse-settings file."""
    settings_dir = os.path.join(os.path.dirname(SETTINGS_DIR), instrument)
    module_id = f"quant_lfq_DDA_ion_{instrument}"
    parser = ParseSettingsBuilder(parse_settings_dir=settings_dir, module_id=module_id).build_parser("AlphaPept")
    raw = load_input_file(ALPHAPEPT_FILE, "AlphaPept")
    filtered = parser._filter_decoys(parser._validate_and_rename_columns(raw))
    assert len(filtered) == len(raw) - int(raw["decoy"].sum())
    assert not filtered["Proteins"].str.startswith("REV__").any()
