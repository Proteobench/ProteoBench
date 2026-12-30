import io
import math
import re
from pathlib import Path

import pandas as pd
import pytest

import proteobench.io.params.fragger as fragger_params
from proteobench.modules.quant.quant_base_module import QuantModule

TESTDATA_DIR = Path(__file__).parent / "params"
JSON_DIR = Path(fragger_params.__file__).parent / "json" / "Quant"
DDA_JSON = JSON_DIR / "quant_lfq_DDA_ion.json"
DIA_JSON = JSON_DIR / "quant_lfq_DIA_ion.json"

# (workflow file, parameter-field JSON its expected CSV was generated with). The expected CSVs are
# written by running `python proteobench/io/params/fragger.py [fixture names]`, which leaves a CSV
# whose rows do not change untouched.
WORKFLOWS = [
    # FragPipe 24 and earlier
    ("fragpipe.workflow", DDA_JSON),
    ("fragpipe_win_paths.workflow", DDA_JSON),
    ("fragpipe_v22.workflow", DDA_JSON),
    ("fragpipe_older.workflow", DDA_JSON),
    ("fragpipe_fdr_test.workflow", DDA_JSON),
    ("fragpipe-version.workflow", DDA_JSON),
    ("fragpipe_v23_noMBR.workflow", DDA_JSON),
    ("fragpipe_diann.workflow", DIA_JSON),
    # FragPipe 25: saved runtime workflows (with a "# Version info:" block) and a built-in template
    ("fragpipe_v25_DDA_LFQ-MBR.workflow", DDA_JSON),
    ("fragpipe_v25_DIA_PredLib.workflow", DIA_JSON),
    ("fragpipe_v25_DIA_TL-PredLib.workflow", DIA_JSON),
    ("fragpipe_v25_DIA_EmpLib_template.workflow", DIA_JSON),
    ("fragpipe_v25_DIA_PredLib_diann.workflow", DIA_JSON),
    ("fragpipe_v25_DIA_entrapment_PredLib.workflow", DIA_JSON),
]

WORKFLOW_IDS = [name for name, _ in WORKFLOWS]


def _read_workflow(name):
    return (TESTDATA_DIR / name).read_bytes()


def _extract(content, json_file=DDA_JSON):
    return fragger_params.extract_params(io.BytesIO(content), json_file=str(json_file))


def _same(actual, expected):
    if isinstance(expected, float) and math.isnan(expected):
        return isinstance(actual, float) and math.isnan(actual)
    return actual == expected


@pytest.mark.parametrize("name", WORKFLOW_IDS)
def test_read_fragpipe_workflow(name):
    file = TESTDATA_DIR / name
    expected = pd.read_csv(file.with_suffix(".csv"), index_col=0)
    with open(file, "rb") as f:
        _, _, _, data = fragger_params.read_fragpipe_workflow(f)
    actual = pd.DataFrame.from_records(data, columns=(fragger_params.Parameter._fields)).set_index(
        fragger_params.Parameter._fields[0]
    )
    actual = pd.read_csv(io.StringIO(actual.to_csv()), index_col=0).squeeze("columns")
    expected = expected.loc[actual.index]
    assert actual.equals(expected)


@pytest.mark.parametrize("name,json_file", WORKFLOWS, ids=WORKFLOW_IDS)
def test_extract_params(name, json_file):
    file = TESTDATA_DIR / name
    expected = pd.read_csv(file.parent / (file.stem + "_extracted_params.csv"), index_col=0).squeeze("columns")
    with open(file, "rb") as f:
        actual = fragger_params.extract_params(f, json_file=str(json_file))
    actual = pd.Series(actual.__dict__)
    actual = pd.read_csv(io.StringIO(actual.to_csv()), index_col=0).squeeze("columns")
    expected = expected.loc[actual.index]
    assert expected.equals(actual)


NAN = float("nan")

# Values checked by hand against the workflow contents and the FragPipe 25 mapping.
V25_EXPECTED = {
    # DDA: Philosopher FDR keys, IonQuant MBR, MSFragger precursor m/z range.
    "fragpipe_v25_DDA_LFQ-MBR.workflow": {
        "software_version": "25.0",
        "search_engine": "MSFragger",
        "search_engine_version": "4.5",
        "ident_fdr_psm": 0.01,
        "ident_fdr_peptide": 0.01,
        "ident_fdr_protein": 0.01,
        "enable_match_between_runs": True,
        "quantification_method": "IonQuant",
        "abundance_normalization_ions": "Normalization enabled",
        "precursor_mass_tolerance": "[-20 ppm, 20 ppm]",
        "fragment_mass_tolerance": "[-20 ppm, 20 ppm]",
        "min_precursor_charge": 1,
        "max_precursor_charge": NAN,
        "min_precursor_mz": 300,
        "max_precursor_mz": 1800,
        "enzyme": "Trypsin/P",
        "allowed_miscleavages": 2,
        "protein_inference": "ProteinProphet: --maxppmdiff 2000000",
    },
    # FragDIA with a FragCast-predicted library; MSFragger and the Validation tab are off.
    "fragpipe_v25_DIA_PredLib.workflow": {
        "software_version": "25.0",
        "search_engine": "FragDIA",
        "search_engine_version": "0.13.0",
        "ident_fdr_psm": 0.01,
        "ident_fdr_peptide": 0.01,
        "ident_fdr_protein": 0.01,
        "enable_match_between_runs": True,
        "quantification_method": "FragDIA (blend), MaxLFQ",
        "abundance_normalization_ions": "Normalization enabled",
        "predictors_library": "FragCast",
        "precursor_mass_tolerance": "[-10 ppm, 10 ppm]",
        "fragment_mass_tolerance": "[-20 ppm, 20 ppm]",
        "min_precursor_charge": 1,
        "max_precursor_charge": 4,
        "min_precursor_mz": 300,
        "max_precursor_mz": 1800,
        # pred-spec-lib.cmd-opts is empty: FragCast keeps its own lowest fragment m/z, not stated.
        "min_fragment_mz": NAN,
        "max_fragment_mz": NAN,
        "enzyme": "Trypsin/P",
        "allowed_miscleavages": 1,
        # FragDIA infers the protein groups (FragPipe runs it with --protein-inference 1).
        "protein_inference": "FragDIA",
    },
    # FragDIA with a library predicted by a FragCast model fine-tuned on MSFragger-DIA results.
    "fragpipe_v25_DIA_TL-PredLib.workflow": {
        "software_version": "25.0",
        "search_engine": "FragDIA",
        "search_engine_version": "0.13.0",
        "ident_fdr_psm": 0.01,
        "ident_fdr_peptide": 0.01,
        "ident_fdr_protein": 0.01,
        "enable_match_between_runs": True,
        "quantification_method": "FragDIA (blend), MaxLFQ",
        "predictors_library": "FragCast (transfer learning)",
        "precursor_mass_tolerance": "[-10 ppm, 10 ppm]",
        "fragment_mass_tolerance": "[-20 ppm, 20 ppm]",
        "min_precursor_charge": 1,
        "max_precursor_charge": 4,
        "min_precursor_mz": 300,
        "max_precursor_mz": 1800,
        # ProteinProphet runs too, but only on the MSFragger-DIA search that trains FragCast.
        "protein_inference": "FragDIA",
    },
    # Built-in template: no version block, so the version comes from workflow.saved-with-ver. The 25.0 release
    # still ships its templates with workflow.saved-with-ver=25.0-build21.
    "fragpipe_v25_DIA_EmpLib_template.workflow": {
        "software_version": "25.0-build21",
        "search_engine": "MSFragger",
        "search_engine_version": NAN,
        "ident_fdr_psm": 0.01,
        "ident_fdr_peptide": 0.01,
        "ident_fdr_protein": 0.01,
        "enable_match_between_runs": True,
        "quantification_method": "FragDIA (blend), MaxLFQ",
        "predictors_library": "Empirical (MSFragger-DIA)",
        "precursor_mass_tolerance": "[-10 ppm, 10 ppm]",
        "fragment_mass_tolerance": "[-20 ppm, 20 ppm]",
        # MSFragger-DIA searches charges 1-4 although msfragger.override_charge is false.
        "min_precursor_charge": 1,
        "max_precursor_charge": 4,
        "min_precursor_mz": 300,
        "max_precursor_mz": 1800,
        "min_fragment_mz": NAN,
        "enzyme": "Trypsin/P",
        # ProteinProphet runs too, but only on the MSFragger-DIA search that builds the library.
        "protein_inference": "FragDIA",
    },
    # The predicted-library workflow quantified with DIA-NN instead of FragDIA.
    "fragpipe_v25_DIA_PredLib_diann.workflow": {
        "software_version": "25.0",
        "search_engine": "DIA-NN",
        "search_engine_version": NAN,  # "# DIA-NN version N/A"
        "ident_fdr_psm": 0.01,
        "ident_fdr_peptide": NAN,
        "ident_fdr_protein": 0.05,
        "enable_match_between_runs": True,
        "quantification_method": "QuantUMS (high precision)",
        "abundance_normalization_ions": "RT-dependent normalization",
        "predictors_library": "FragCast",
        # FragPipe passes no mass accuracy to DIA-NN, and diann.cmd-opts is empty.
        "precursor_mass_tolerance": "Automatic calibration",
        "fragment_mass_tolerance": "Automatic calibration",
        "min_precursor_charge": 1,
        "max_precursor_charge": 4,
        "min_precursor_mz": 300,
        "max_precursor_mz": 1800,
        # diann.redo-protein-inference=true: DIA-NN infers the protein groups from the FASTA. The
        # DIA-NN version is not stated, so it is not known whether FragPipe adds --relaxed-prot-inf.
        "protein_inference": "DIA-NN",
    },
    # Entrapment module run: a peptide-level FASTA digested without cleavage, no peptide or protein
    # filter (q-value threshold 1) and FragCast told to keep fragments down to m/z 100.
    "fragpipe_v25_DIA_entrapment_PredLib.workflow": {
        "software_version": "25.0",
        "search_engine": "FragDIA",
        "search_engine_version": "0.13.0",
        "ident_fdr_psm": 0.01,
        "ident_fdr_peptide": NAN,
        "ident_fdr_protein": NAN,
        "enzyme": "nocleavage",
        "allowed_miscleavages": NAN,
        "min_fragment_mz": 100,
        "max_fragment_mz": NAN,
        "min_precursor_mz": 400,
        "max_precursor_mz": 1000,
        "min_precursor_charge": 1,
        "max_precursor_charge": 5,
        "min_peptide_length": 7,
        "max_peptide_length": 35,
        "predictors_library": "FragCast",
        "protein_inference": "FragDIA",
    },
}


@pytest.mark.parametrize("name", list(V25_EXPECTED))
def test_extract_params_fragpipe_25_values(name):
    actual = _extract(_read_workflow(name), DIA_JSON if "_DIA_" in name else DDA_JSON)
    mismatches = {
        key: (getattr(actual, key, "<missing>"), expected)
        for key, expected in V25_EXPECTED[name].items()
        if not _same(getattr(actual, key, "<missing>"), expected)
    }
    assert not mismatches


def _replace_line(content, old, new):
    """Replace a whole line, whatever the line endings of the fixture."""
    lines = content.decode("utf-8").splitlines()
    assert old in lines
    return "\n".join(new if line == old else line for line in lines).encode("utf-8")


def _replace_setting(content, key, value):
    lines = content.decode("utf-8").splitlines()
    replaced = [f"{key}={value}" if line.startswith(f"{key}=") else line for line in lines]
    assert replaced != lines or f"{key}={value}" in lines
    return "\n".join(replaced).encode("utf-8")


def _drop_lines(content, predicate):
    return "\n".join(line for line in content.decode("utf-8").splitlines() if not predicate(line)).encode("utf-8")


def test_parse_version_info_is_order_independent():
    lines = [
        "# Version info:",
        "# MSFragger version 4.5",
        "# DIA-NN version N/A",
        "# FragPipe version 25.0",
        "# FragDIA version 0.13.0",
    ]
    assert fragger_params.parse_version_info(lines) == {
        "MSFragger": "4.5",
        "FragPipe": "25.0",
        "FragDIA": "0.13.0",
    }
    _, msfragger_version, fragpipe_version, _ = fragger_params.read_fragpipe_workflow(
        io.BytesIO("\n".join(lines).encode("utf-8"))
    )
    assert (msfragger_version, fragpipe_version) == ("4.5", "25.0")


def test_fragpipe_version_after_msfragger_version_line():
    """The FragPipe version is found wherever it sits in the version block."""
    fragpipe_line = "# FragPipe version 25.0"
    lines = _read_workflow("fragpipe_v25_DDA_LFQ-MBR.workflow").decode("utf-8").splitlines()
    lines.remove(fragpipe_line)
    lines.insert(lines.index("# Skyline version N/A") + 1, fragpipe_line)
    assert lines.index(fragpipe_line) > lines.index("# MSFragger version 4.5")
    assert _extract("\n".join(lines).encode("utf-8")).software_version == "25.0"


@pytest.mark.parametrize(
    "line,tool,version",
    [
        ("# DIA-NN version 1.8.2 beta 8", "DIA-NN", "1.8.2 beta 8"),
        ("# DIA-NN version 2.0 Academia", "DIA-NN", "2.0 Academia"),
        ("# DIA-NN version 2.2.0", "DIA-NN", "2.2.0"),
        ("# FragPipe version 25.0-build21 ", "FragPipe", "25.0-build21"),
    ],
)
def test_parse_version_info_keeps_the_whole_version(line, tool, version):
    assert fragger_params.parse_version_info([line]) == {tool: version}


@pytest.mark.parametrize("name,json_file", WORKFLOWS, ids=WORKFLOW_IDS)
def test_crlf_line_endings_parse_the_same(name, json_file):
    """Git may check the fixtures out with CRLF line endings; parsing must not depend on them."""
    content = _read_workflow(name).replace(b"\r\n", b"\n")
    lf = pd.Series(_extract(content, json_file).__dict__).to_csv()
    crlf = pd.Series(_extract(content.replace(b"\n", b"\r\n"), json_file).__dict__).to_csv()
    assert lf == crlf


def test_fragpipe_plus_version():
    content = _read_workflow("fragpipe_v25_DDA_LFQ-MBR.workflow").replace(
        b"# FragPipe version 25.0", b"# FragPipePlus version 25.0"
    )
    assert _extract(content).software_version == "25.0"


def test_missing_version_does_not_crash():
    """A template without a version block or workflow.saved-with-ver is parsed, without a version."""
    content = _drop_lines(
        _read_workflow("fragpipe_v25_DIA_EmpLib_template.workflow"), lambda line: line.startswith("workflow.saved")
    )
    params = _extract(content, DIA_JSON)
    assert math.isnan(params.software_version)
    assert math.isnan(params.search_engine_version)
    assert params.predictors_library == "Empirical (MSFragger-DIA)"


def test_fragpipe_25_dda_fdr_comes_from_the_fdr_keys():
    """In FragPipe 25 phi-report.filter holds only extra flags; the FDRs have their own keys."""
    content = _read_workflow("fragpipe_v25_DDA_LFQ-MBR.workflow")
    content = _replace_setting(content, "phi-report.psm-fdr", "0.02")
    content = _replace_setting(content, "phi-report.pep-fdr", "0.03")
    content = _replace_setting(content, "phi-report.prot-fdr", "0.04")
    params = _extract(content)
    assert (params.ident_fdr_psm, params.ident_fdr_peptide, params.ident_fdr_protein) == (0.02, 0.03, 0.04)


def test_fragdia_run_switch_is_ignored_without_dia_quant():
    """fragdia.run-fragdia is true in every FragPipe 25 template, DDA ones included."""
    params = _extract(_read_workflow("fragpipe_v25_DDA_LFQ-MBR.workflow"))
    assert params.search_engine == "MSFragger"
    assert params.quantification_method == "IonQuant"


@pytest.mark.parametrize("name", ["fragpipe_v23_noMBR.workflow", "fragpipe_v25_DDA_LFQ-MBR.workflow"])
def test_ionquant_is_not_reported_without_label_free_quant(name):
    content = _replace_setting(_read_workflow(name), "quantitation.run-label-free-quant", "false")
    assert math.isnan(_extract(content).quantification_method)


def test_ionquant_is_not_reported_when_freequant_quantifies():
    """FragPipe 24 and earlier can run FreeQuant instead of IonQuant."""
    content = _replace_setting(_read_workflow("fragpipe_v22.workflow"), "ionquant.run-ionquant", "false")
    content = _replace_setting(content, "freequant.run-freequant", "true")
    assert math.isnan(_extract(content).quantification_method)


def test_ionquant_is_not_reported_when_legacy_diann_runs():
    """The result uploaded as "FragPipe (DIA-NN quant)" is DIA-NN's, whatever the label-free switch says."""
    content = _replace_setting(_read_workflow("fragpipe_diann.workflow"), "quantitation.run-label-free-quant", "true")
    assert _extract(content, DIA_JSON).quantification_method != "IonQuant"


def test_fragdia_user_library():
    content = _read_workflow("fragpipe_v25_DIA_PredLib.workflow")
    content = _replace_setting(content, "pred-spec-lib.run-pred-spec-lib", "false")
    content = _replace_setting(content, "fragdia.library", "/data/library.parquet")
    content = _replace_setting(content, "fragdia.maxlfq", "false")
    content = _replace_setting(content, "fragdia.intensity-mode", "ms1")
    params = _extract(content, DIA_JSON)
    assert params.predictors_library == "User defined speclib"
    assert params.search_engine == "FragDIA"
    assert params.quantification_method == "FragDIA (ms1)"
    # The workflow does not state the charges or m/z range of a user library; MSFragger's do not apply.
    for field in ("min_precursor_charge", "max_precursor_charge", "min_precursor_mz", "max_precursor_mz"):
        assert math.isnan(getattr(params, field)), field


def test_diann_user_library_has_no_precursor_range():
    content = _read_workflow("fragpipe_v25_DIA_PredLib_diann.workflow")
    content = _replace_setting(content, "pred-spec-lib.run-pred-spec-lib", "false")
    content = _replace_setting(content, "diann.library", "/data/library.parquet")
    params = _extract(content, DIA_JSON)
    assert params.predictors_library == "User defined speclib"
    assert params.search_engine == "DIA-NN"
    for field in ("min_precursor_charge", "max_precursor_charge", "min_precursor_mz", "max_precursor_mz"):
        assert math.isnan(getattr(params, field)), field


@pytest.mark.parametrize("override_charge", ["true", "false"])
@pytest.mark.parametrize("engine", ["fragdia", "diann"])
def test_empirical_library_charges_ignore_override_charge(override_charge, engine):
    """MSFragger-DIA searches precursor-charge-lo..hi whatever msfragger.override_charge says."""
    content = _read_workflow("fragpipe_v25_DIA_EmpLib_template.workflow")
    content = _replace_setting(content, "msfragger.override_charge", override_charge)
    content = _replace_setting(content, "msfragger.misc.fragger.precursor-charge-lo", "2")
    content = _replace_setting(content, "msfragger.misc.fragger.precursor-charge-hi", "5")
    if engine == "diann":
        content = _replace_setting(content, "fragdia.run-fragdia", "false")
        content = _replace_setting(content, "diann.run-diann", "true")
    params = _extract(content, DIA_JSON)
    assert params.predictors_library == "Empirical (MSFragger-DIA)"
    assert (params.min_precursor_charge, params.max_precursor_charge) == (2, 5)
    assert (params.min_precursor_mz, params.max_precursor_mz) == (300, 1800)


@pytest.mark.parametrize("override_charge,max_charge", [("true", 4), ("false", NAN)])
def test_dda_charges_follow_override_charge(override_charge, max_charge):
    """In DDA MSFragger takes the charge from the spectrum unless override_charge is set."""
    content = _replace_setting(
        _read_workflow("fragpipe_v25_DDA_LFQ-MBR.workflow"), "msfragger.override_charge", override_charge
    )
    params = _extract(content)
    assert params.min_precursor_charge == 1
    assert _same(params.max_precursor_charge, max_charge)


EMPLIB_DIANN_PROTEIN_PROPHET = "ProteinProphet: --maxppmdiff 2000000 --minprob 0.5"


@pytest.mark.parametrize(
    "name,redo,diann_version,protein_inference",
    [
        # FragPipe gives DIA-NN the FASTA; DIA-NN older than 2.0 also gets --relaxed-prot-inf.
        ("fragpipe_v25_DIA_PredLib_diann.workflow", "true", None, "DIA-NN"),
        ("fragpipe_v25_DIA_PredLib_diann.workflow", "true", "1.8.2 beta 8", "DIA-NN (relaxed)"),
        ("fragpipe_v25_DIA_PredLib_diann.workflow", "true", "1.9.2", "DIA-NN (relaxed)"),
        ("fragpipe_v25_DIA_PredLib_diann.workflow", "true", "2.0 Academia", "DIA-NN"),
        ("fragpipe_v25_DIA_PredLib_diann.workflow", "true", "2.2.0", "DIA-NN"),
        # --no-prot-inf: the proteins come from the library. A predicted library holds the FASTA
        # proteins, and the Validation tab is off, so nothing inferred them.
        ("fragpipe_v25_DIA_PredLib_diann.workflow", "false", None, NAN),
        # An empirical library holds the proteins Philosopher assigned from ProteinProphet's groups.
        ("fragpipe_v25_DIA_EmpLib_template.workflow", "false", None, EMPLIB_DIANN_PROTEIN_PROPHET),
        ("fragpipe_v25_DIA_EmpLib_template.workflow", "true", None, "DIA-NN"),
        ("fragpipe_v25_DIA_EmpLib_template.workflow", "true", "1.8.1", "DIA-NN (relaxed)"),
    ],
)
def test_diann_25_protein_inference(name, redo, diann_version, protein_inference):
    content = _replace_setting(_read_workflow(name), "diann.redo-protein-inference", redo)
    content = _replace_setting(content, "fragdia.run-fragdia", "false")
    content = _replace_setting(content, "diann.run-diann", "true")
    if diann_version is not None:
        lines = content.decode("utf-8").splitlines()
        lines = [line for line in lines if not line.startswith("# DIA-NN version")]
        lines.insert(1, f"# DIA-NN version {diann_version}")
        content = "\n".join(lines).encode("utf-8")
    params = _extract(content, DIA_JSON)
    assert params.search_engine in ("DIA-NN", "MSFragger")
    assert _same(params.protein_inference, protein_inference)


@pytest.mark.parametrize("value,label", [("0", "Legacy (direct)"), ("1", "QuantUMS (high accuracy)")])
def test_diann_25_quantification_strategy(value, label):
    content = _replace_setting(
        _read_workflow("fragpipe_v25_DIA_PredLib_diann.workflow"), "diann.quantification-strategy-2", value
    )
    assert _extract(content, DIA_JSON).quantification_method == label


@pytest.mark.parametrize(
    "diann_version,label",
    [
        # FragPipe runs DIA-NN older than 1.9 with diann.quantification-strategy (3 in the fixture).
        ("1.8.2 beta 8", "Robust LC (high precision)"),
        ("1.8.1", "Robust LC (high precision)"),
        # ... and DIA-NN 1.9 and later with diann.quantification-strategy-2 (2 in the fixture).
        ("1.9", "QuantUMS (high precision)"),
        ("2.0 Academia", "QuantUMS (high precision)"),
        ("2.2.0", "QuantUMS (high precision)"),
    ],
)
def test_diann_25_quantification_strategy_follows_the_diann_version(diann_version, label):
    content = _replace_line(
        _read_workflow("fragpipe_v25_DIA_PredLib_diann.workflow"),
        "# DIA-NN version N/A",
        f"# DIA-NN version {diann_version}",
    )
    params = _extract(content, DIA_JSON)
    assert params.search_engine == "DIA-NN"
    assert params.search_engine_version == diann_version
    assert params.quantification_method == label


@pytest.mark.parametrize("value,label", [("0", "Any LC (high accuracy)"), ("1", "Any LC (high precision)")])
def test_diann_25_old_quantification_strategy_is_zero_based(value, label):
    content = _replace_line(
        _read_workflow("fragpipe_v25_DIA_PredLib_diann.workflow"), "# DIA-NN version N/A", "# DIA-NN version 1.8.2"
    )
    content = _replace_setting(content, "diann.quantification-strategy", value)
    assert _extract(content, DIA_JSON).quantification_method == label


@pytest.mark.parametrize(
    "cmd_opts,precursor,fragment",
    [
        ("", "Automatic calibration", "Automatic calibration"),
        ("--mass-acc 15 --mass-acc-ms1 8", "[-8 ppm, 8 ppm]", "[-15 ppm, 15 ppm]"),
        ("--mass-acc-ms1 12.5 --smart-profiling", "[-12.5 ppm, 12.5 ppm]", "Automatic calibration"),
        ("--mass-acc 20", "Automatic calibration", "[-20 ppm, 20 ppm]"),
    ],
)
def test_diann_25_mass_accuracy(cmd_opts, precursor, fragment):
    """DIA-NN calibrates its mass accuracies unless diann.cmd-opts sets them; MSFragger's do not apply."""
    content = _replace_setting(_read_workflow("fragpipe_v25_DIA_PredLib_diann.workflow"), "diann.cmd-opts", cmd_opts)
    params = _extract(content, DIA_JSON)
    assert (params.precursor_mass_tolerance, params.fragment_mass_tolerance) == (precursor, fragment)


FDR_KEYS = {
    # Philosopher (DDA)
    "fragpipe_v25_DDA_LFQ-MBR.workflow": {
        "phi-report.psm-fdr": "ident_fdr_psm",
        "phi-report.pep-fdr": "ident_fdr_peptide",
        "phi-report.prot-fdr": "ident_fdr_protein",
    },
    # FragDIA
    "fragpipe_v25_DIA_PredLib.workflow": {
        "fragdia.run-precursor-q": "ident_fdr_psm",
        "fragdia.run-peptide-q": "ident_fdr_peptide",
        "fragdia.global-protein-q": "ident_fdr_protein",
    },
    # DIA-NN
    "fragpipe_v25_DIA_PredLib_diann.workflow": {
        "diann.run-specific-precursor-qvalue": "ident_fdr_psm",
        "diann.run-specific-protein-qvalue": "ident_fdr_protein",
    },
}


@pytest.mark.parametrize("threshold", ["1", "1.0", "5"])
@pytest.mark.parametrize("name", list(FDR_KEYS))
def test_fragpipe_25_q_value_of_one_is_no_filter(name, threshold):
    """A q-value threshold of 1 or more filters nothing: it is missing, not read as a percentage (0.01)."""
    content = _read_workflow(name)
    for key in FDR_KEYS[name]:
        content = _replace_setting(content, key, threshold)
    params = _extract(content, DIA_JSON if "_DIA_" in name else DDA_JSON)
    values = {field: getattr(params, field) for field in FDR_KEYS[name].values()}
    assert all(math.isnan(value) for value in values.values()), values


@pytest.mark.parametrize("name", list(FDR_KEYS))
def test_fragpipe_25_q_value_below_one_is_kept(name):
    content = _read_workflow(name)
    for key in FDR_KEYS[name]:
        content = _replace_setting(content, key, "0.99")
    params = _extract(content, DIA_JSON if "_DIA_" in name else DDA_JSON)
    assert {getattr(params, field) for field in FDR_KEYS[name].values()} == {0.99}


@pytest.mark.parametrize(
    "enzyme,cut,termini,miscleavages",
    [
        ("nocleavage", "@", "2", NAN),
        ("nonspecific", "@", "2", NAN),
        ("NoCleavage", "@", "2", NAN),
        ("nonspecific", "KR", "2", NAN),  # the name alone says it does not cleave
        ("custom", "@", "2", NAN),  # a custom enzyme without cut residues
        # Cleavage: NONSPECIFIC digests nonspecifically, whichever enzyme is named.
        ("stricttrypsin", "KR", "0", NAN),
        ("stricttrypsin", "KR", " 0 ", NAN),
        ("trypsin", "KR", "2", 2),
        ("custom", "KR", "2", 2),
        ("stricttrypsin", "KR", "1", 2),  # SEMI
        ("stricttrypsin", "KR", "3", 2),  # SEMI_N_TERM
    ],
)
def test_fragpipe_25_no_missed_cleavages_without_cleavage(enzyme, cut, termini, miscleavages):
    content = _read_workflow("fragpipe_v25_DDA_LFQ-MBR.workflow")
    content = _replace_setting(content, "msfragger.search_enzyme_name_1", enzyme)
    content = _replace_setting(content, "msfragger.search_enzyme_cut_1", cut)
    content = _replace_setting(content, "msfragger.num_enzyme_termini", termini)
    assert _same(_extract(content).allowed_miscleavages, miscleavages)


def test_legacy_parsing_is_unchanged():
    """The FragPipe 25 rules do not reach FragPipe 24 and earlier workflows: earlier submissions keep their values."""
    content = _read_workflow("fragpipe_diann.workflow")
    content = _replace_setting(content, "diann.q-value", "1")
    content = _replace_setting(content, "msfragger.search_enzyme_name_1", "nocleavage")
    content = _replace_setting(content, "msfragger.search_enzyme_cut_1", "@")
    content = _replace_setting(content, "msfragger.num_enzyme_termini", "0")
    params = _extract(content, DIA_JSON)
    assert (params.ident_fdr_psm, params.ident_fdr_protein) == (0.01, 0.01)
    assert params.allowed_miscleavages == 1
    assert params.protein_inference == "ProteinProphet: --maxppmdiff 2000000 --minprob 0.5"
    # MSFragger-DIA searched charges 1-5, but FragPipe 24 datapoints keep the charge range they were
    # submitted with (override_charge=false: 1 to unknown).
    assert params.min_precursor_charge == 1
    assert math.isnan(params.max_precursor_charge)


@pytest.mark.parametrize(
    "value,label",
    [
        # FragPipe stores the index 0-based in every version.
        ("3", "Robust LC (high precision)"),
        ("2", "Robust LC (high accuracy)"),
        ("1", "Any LC (high precision)"),
        ("0", "Any LC (high accuracy)"),
    ],
)
def test_legacy_diann_quantification_strategy(value, label):
    content = _replace_setting(_read_workflow("fragpipe_diann.workflow"), "diann.quantification-strategy", value)
    assert _extract(content, DIA_JSON).quantification_method == label


@pytest.mark.parametrize(
    "version_line,diann_path,label",
    [
        # The stated version decides, whatever the path says.
        (b"# DIA-NN version 2.6.1 Academia\n", "/tools/diann/1.8.2_beta_8/linux/diann", "QuantUMS (high precision)"),
        (b"# DIA-NN version 1.8.2 beta 8\n", "/DIA-NN/2.6.1/diann.exe", "Robust LC (high precision)"),
        # FragPipe 22 and earlier state no version: it is read from the path.
        (b"", r"C\:\\FragPipe-22.0\\tools\\diann\\1.8.2_beta_8\\win\\DiaNN.exe", "Robust LC (high precision)"),
        (b"", r"C\:\\DIA-NN\\2.6.1\\diann.exe", "QuantUMS (high precision)"),
        # No version at all: the bundled DIA-NN 1.8.2 beta 8.
        (b"", "", "Robust LC (high precision)"),
    ],
)
def test_legacy_diann_version_selects_the_strategy_setting(version_line, diann_path, label):
    content = _read_workflow("fragpipe_diann.workflow")
    content, n_versions = re.subn(rb"(?m)^# DIA-NN version .*\r?\n", version_line, content)
    content, n_paths = re.subn(
        rb"(?m)^fragpipe-config\.bin-diann=.*$", lambda _: f"fragpipe-config.bin-diann={diann_path}".encode(), content
    )
    assert (n_versions, n_paths) == (1, 1)
    assert _extract(content, DIA_JSON).quantification_method == label


@pytest.mark.parametrize(
    "cmd_opts,min_fragment_mz",
    [
        ("", NAN),
        ("--min-frag-mz 100", 100),
        ("--max-memory 64 --min-frag-mz 150 --top-n 12", 150),
        ("--min-frag-mz 100 --min-frag-mz 250", 250),  # the last one wins
        ("--min-frag-mz=100", NAN),  # FragCast refuses this form
        ("--min-frag-mz inf", NAN),
        ("--top-n 12", NAN),
        # MSBooster drops the quotes before it passes the options to FragCast.
        ('--min-frag-mz "120"', 120),
        ("--min-frag-mz '130'", 130),
        ('--model "C:\\models\\my model" --min-frag-mz 140', 140),
        ("--min-frag-mz\t110", 110),
        ('--min-frag-mz "120', NAN),  # MSBooster refuses a quote left open
    ],
)
def test_fragcast_min_fragment_mz(cmd_opts, min_fragment_mz):
    """FragPipe passes pred-spec-lib.cmd-opts to FragCast, which has no option for a highest fragment m/z."""
    content = _replace_setting(_read_workflow("fragpipe_v25_DIA_PredLib.workflow"), "pred-spec-lib.cmd-opts", cmd_opts)
    params = _extract(content, DIA_JSON)
    assert _same(params.min_fragment_mz, min_fragment_mz)
    assert math.isnan(params.max_fragment_mz)


@pytest.mark.parametrize(
    "name,settings,min_fragment_mz",
    [
        ("fragpipe_v25_DIA_TL-PredLib.workflow", {}, 120),
        ("fragpipe_v25_DIA_PredLib_diann.workflow", {}, 120),
        # FragPipe does not pass the options to a prediction server.
        ("fragpipe_v25_DIA_PredLib.workflow", {"fragpipe-config.use-prediction-server": "true"}, NAN),
        # No library is predicted.
        ("fragpipe_v25_DIA_EmpLib_template.workflow", {}, NAN),
        (
            "fragpipe_v25_DIA_PredLib.workflow",
            {"pred-spec-lib.run-pred-spec-lib": "false", "fragdia.library": "/data/library.parquet"},
            NAN,
        ),
    ],
)
def test_fragcast_min_fragment_mz_needs_a_fragcast_library(name, settings, min_fragment_mz):
    content = _replace_setting(_read_workflow(name), "pred-spec-lib.cmd-opts", "--min-frag-mz 120")
    for key, value in settings.items():
        content = _replace_setting(content, key, value)
    assert _same(_extract(content, DIA_JSON).min_fragment_mz, min_fragment_mz)


@pytest.mark.parametrize(
    "cmd_opts,protein_inference",
    [
        ("", "FragDIA"),
        ("--protein-inference 1", "FragDIA"),
        # FragPipe then leaves the flag to the user: FragDIA takes the library's protein groups,
        # here the FASTA proteins of a predicted library.
        ("--protein-inference 0", NAN),
        ("--inference-q 0.01 --protein-inference=0", NAN),
        ('--protein-inference "0"', NAN),
        ("--protein-inference '1'", "FragDIA"),
        ("--protein-inference 0 --protein-inference 1", "FragDIA"),
    ],
)
def test_fragdia_protein_inference(cmd_opts, protein_inference):
    content = _replace_setting(_read_workflow("fragpipe_v25_DIA_TL-PredLib.workflow"), "fragdia.cmd-opts", cmd_opts)
    assert _same(_extract(content, DIA_JSON).protein_inference, protein_inference)


EMPLIB_PROTEIN_PROPHET = "ProteinProphet: --maxppmdiff 2000000 --minprob 0.5"


@pytest.mark.parametrize(
    "cmd_opts,settings,protein_inference",
    [
        ("", {}, "FragDIA"),
        # FragDIA keeps the library's proteins, which Philosopher assigned from ProteinProphet's
        # groups (--protxml ... --razor) for FragSpecLib.
        ("--protein-inference 0", {}, EMPLIB_PROTEIN_PROPHET),
        ('--protein-inference "0"', {}, EMPLIB_PROTEIN_PROPHET),
        # Without ProteinProphet, or without its prot.xml in Philosopher's filter, nothing inferred them.
        ("--protein-inference 0", {"protein-prophet.run-protein-prophet": "false"}, NAN),
        ("--protein-inference 0", {"run-validation-tab": "false"}, NAN),
        ("--protein-inference 0", {"phi-report.dont-use-prot-proph-file": "true"}, NAN),
    ],
)
def test_fragdia_protein_inference_with_an_empirical_library(cmd_opts, settings, protein_inference):
    content = _replace_setting(
        _read_workflow("fragpipe_v25_DIA_EmpLib_template.workflow"), "fragdia.cmd-opts", cmd_opts
    )
    for key, value in settings.items():
        content = _replace_setting(content, key, value)
    params = _extract(content, DIA_JSON)
    assert params.predictors_library == "Empirical (MSFragger-DIA)"
    assert _same(params.protein_inference, protein_inference)


def test_fragdia_protein_inference_off_with_a_user_library():
    """A user library's proteins come from whoever built it: no inference is reported."""
    content = _read_workflow("fragpipe_v25_DIA_EmpLib_template.workflow")
    content = _replace_setting(content, "speclibgen.run-speclibgen", "false")
    content = _replace_setting(content, "fragdia.library", "/data/library.parquet")
    content = _replace_setting(content, "fragdia.cmd-opts", "--protein-inference 0")
    params = _extract(content, DIA_JSON)
    assert params.predictors_library == "User defined speclib"
    assert math.isnan(params.protein_inference)


def test_extract_params_accepts_a_path():
    path = TESTDATA_DIR / "fragpipe_v25_DIA_PredLib.workflow"
    from_path = fragger_params.extract_params(path, json_file=str(DIA_JSON)).__dict__
    from_bytes = _extract(path.read_bytes(), DIA_JSON).__dict__
    assert pd.Series(from_path).to_csv() == pd.Series(from_bytes).to_csv()


@pytest.mark.parametrize(
    "input_format,name,json_file",
    [
        ("FragPipe", "fragpipe_v25_DDA_LFQ-MBR.workflow", DDA_JSON),
        ("FragPipe (DIA-NN quant)", "fragpipe_v25_DIA_PredLib_diann.workflow", DIA_JSON),
    ],
)
def test_load_params_file_dispatch(input_format, name, json_file):
    assert QuantModule.EXTRACT_PARAMS_DICT[input_format] is fragger_params.extract_params
    module = object.__new__(QuantModule)  # skips __init__, which clones the results repositories
    with open(TESTDATA_DIR / name, "rb") as f:
        params = module.load_params_file([f], input_format, json_file=str(json_file))
    assert params.software_name == input_format
    assert params.software_version == "25.0"
