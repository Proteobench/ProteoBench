"""Check the standard-format pandera schema against the parser test data."""

from pathlib import Path

import pandas as pd
import pandera.errors
import pytest

from proteobench.io.parsing import parse_ion, parse_peptidoform
from proteobench.io.parsing.parse_settings import ParseSettingsBuilder
from proteobench.types import standard_format_schema, standard_format_schema_from_parser

REPO = Path(__file__).resolve().parent.parent
PARSE_SETTINGS = (
    REPO / "proteobench" / "io" / "parsing" / "io_parse_settings" / "Quant" / "lfq"
)
TEST_DATA = Path(__file__).resolve().parent / "data" / "quant"

MODULES = {
    # module_id: (settings sub-dir, test-data dir, loader)
    "quant_lfq_DDA_ion_QExactive": (
        "DDA/ion/QExactive",
        "quant_lfq_ion_DDA_QExactive",
        parse_ion.load_input_file,
    ),
    "quant_lfq_DIA_ion_AIF": (
        "DIA/ion/AIF",
        "quant_lfq_ion_DIA_AIF",
        parse_ion.load_input_file,
    ),
    "quant_lfq_DDA_peptidoform": (
        "DDA/peptidoform",
        "quant_lfq_peptidoform_DDA",
        parse_peptidoform.load_input_file,
    ),
}

KNOWN_DEVIATION = {
    ("quant_lfq_DIA_ion_AIF", "MaxQuant"): "MaxDIA Intensity is int64, not float64",
    # (
    #     "quant_lfq_DIA_ion_AIF",
    #     "MSAID",
    # ): "MSAID rows with Proteins=NaN make contaminant an object column",
}

# MSAID (MSAID_sample.tsv) is deliberately not tested: the sample has rows with Proteins=NaN,
# and the parser's handling of them depends on the pandas version (dropped via an object-typed
# `contaminant` column on pandas 2, kept with Proteins=NaN on pandas 3), so it fails the schema
# either way. Add it back once representative MSAID data and an explicit NaN-protein policy exist.

CASES = [
    ("quant_lfq_DDA_ion_QExactive", "MaxQuant", "MaxQuant_evidence_sample.txt"),
    ("quant_lfq_DDA_ion_QExactive", "FragPipe", "FragPipe_MSFragger_combined_ion.tsv"),
    ("quant_lfq_DDA_ion_QExactive", "AlphaPept", "AlphaPept_subset.csv"),
    ("quant_lfq_DDA_ion_QExactive", "Sage", "sage_sample_input_lfq.tsv"),
    (
        "quant_lfq_DDA_ion_QExactive",
        "ProlineStudio",
        "Proline_DDA_quan_ions_subset.xlsx",
    ),
    ("quant_lfq_DDA_ion_QExactive", "MSAngel", "MSAngel_DDA_quan_ions_subset.xlsx"),
    (
        "quant_lfq_DDA_ion_QExactive",
        "i2MassChroQ",
        "i2MassChroQ_DDA_quant_ions_test_new_random_subset.tsv",
    ),
    (
        "quant_lfq_DDA_ion_QExactive",
        "WOMBAT",
        "WOMBAT_stand_ion_quant_mergedproline.csv",
    ),
    (
        "quant_lfq_DDA_ion_QExactive",
        "quantms",
        "sample_dda_quantms.sdrf_openms_design_msstats_in.csv",
    ),
    ("quant_lfq_DDA_ion_QExactive", "Custom", "CustomFormat_DDA_quant_ions_test.txt"),
    ("quant_lfq_DIA_ion_AIF", "DIA-NN", "DIANN_1.9_beta_sample_report.tsv"),
    ("quant_lfq_DIA_ion_AIF", "AlphaDIA", "AlphaDIA_1.10_sample.tsv"),
    ("quant_lfq_DIA_ion_AIF", "MaxQuant", "MaxDIA_sample_test.txt"),
    (
        "quant_lfq_DIA_ion_AIF",
        "FragPipe (DIA-NN quant)",
        "MSFraggerDIA_sample_test.tsv",
    ),
    ("quant_lfq_DIA_ion_AIF", "Spectronaut", "Spectronaut_test_sample_default_PG.tsv"),
    ("quant_lfq_DIA_ion_AIF", "FragPipe", "Fragpipe_combined_ion.tsv"),
    # ("quant_lfq_DIA_ion_AIF", "MSAID", "MSAID_sample.tsv"),
    ("quant_lfq_DIA_ion_AIF", "PEAKS", "PEAKS.lfq.dia.features.sample5000.csv"),
    ("quant_lfq_DDA_peptidoform", "WOMBAT", "WOMBAT_stand_pep_quant_mergedproline.csv"),
]


def _params(cases):
    params = []
    for module_id, tool, fname in cases:
        marks = []
        if (module_id, tool) in KNOWN_DEVIATION:
            marks.append(
                pytest.mark.xfail(
                    reason=KNOWN_DEVIATION[(module_id, tool)], strict=True
                )
            )
        params.append(
            pytest.param(module_id, tool, fname, marks=marks, id=f"{module_id}-{tool}")
        )
    return params


def _convert(module_id, tool, fname):
    settings_dir, data_dir, loader = MODULES[module_id]
    builder = ParseSettingsBuilder(
        parse_settings_dir=str(PARSE_SETTINGS / settings_dir), module_id=module_id
    )
    parser = builder.build_parser(tool)
    raw = loader(str(TEST_DATA / data_dir / fname), tool)
    standard_df, _ = parser.convert_to_standard_format(raw)
    return parser, standard_df


@pytest.mark.parametrize("module_id, tool, fname", _params(CASES))
def test_standard_format_matches_schema(module_id, tool, fname):
    parser, standard_df = _convert(module_id, tool, fname)
    schema = standard_format_schema_from_parser(parser)
    schema.validate(standard_df, lazy=True)


@pytest.mark.parametrize(
    "module_id, tool, fname",
    [
        pytest.param(m, t, f, id=f"{m}-{t}")
        for m, t, f in CASES
        if (m, t) in KNOWN_DEVIATION
    ],
)
def test_known_deviations_pass_with_coerce(module_id, tool, fname):
    parser, standard_df = _convert(module_id, tool, fname)
    schema = standard_format_schema_from_parser(parser, coerce=True)
    schema.validate(standard_df, lazy=True)


def _minimal_ion_frame():
    return pd.DataFrame(
        {
            "Proteins": ["sp|P1|A_HUMAN", "sp|P2|B_YEAST"],
            "Sequence": ["PEPTIDE", "PEPTIDEK"],
            "proforma": ["PEPTIDE", "PEPTIDEK"],
            "Charge": [2, 3],
            "precursor ion": ["PEPTIDE/2", "PEPTIDEK/3"],
            "Raw file": ["run_A1", "run_B1"],
            "Intensity": [10.0, 20.0],
            "replicate": ["A", "B"],
            "contaminant": [False, False],
            "MULTI_SPEC": [False, False],
            "HUMAN": [True, False],
            "YEAST": [False, True],
            "run_A1": [True, False],
            "run_B1": [False, True],
            "tool_specific_extra": ["x", "y"],
        }
    )


SCHEMA_KWARGS = dict(
    analysis_level="ion",
    species=["HUMAN", "YEAST"],
    condition_mapper={"run_A1": "A", "run_B1": "B"},
    min_count_multispec=1,
)


def test_minimal_frame_is_valid_and_passthrough_allowed():
    standard_format_schema(**SCHEMA_KWARGS).validate(_minimal_ion_frame())


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(lambda df: df.drop(columns="HUMAN"), id="missing-species-column"),
        pytest.param(lambda df: df.drop(columns="run_B1"), id="missing-run-column"),
        pytest.param(lambda df: df.assign(Intensity=[0.0, 1.0]), id="zero-intensity"),
        pytest.param(
            lambda df: df.assign(replicate=["B", "B"]), id="replicate-mismatch"
        ),
        pytest.param(
            lambda df: df.assign(**{"Raw file": ["run_A1", "unknown"]}),
            id="unknown-run",
        ),
        pytest.param(
            lambda df: df.assign(**{"precursor ion": ["PEPTIDE/3", "PEPTIDEK/3"]}),
            id="precursor-ion",
        ),
        pytest.param(
            lambda df: df.assign(contaminant=[True, False]), id="contaminant-left"
        ),
        pytest.param(lambda df: df.assign(YEAST=[True, True]), id="multi-species"),
    ],
)
def test_invalid_frames_are_rejected(mutate):
    with pytest.raises(pandera.errors.SchemaErrors):
        standard_format_schema(**SCHEMA_KWARGS).validate(
            mutate(_minimal_ion_frame()), lazy=True
        )


def test_unsupported_analysis_level():
    with pytest.raises(ValueError):
        standard_format_schema("proteingroup", [], {})
