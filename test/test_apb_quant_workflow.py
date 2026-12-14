"""Exercise the APB path with the repository's offline vendor and Custom fixtures."""

import json
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from apb2.api import get_rules
from apb_proteobench.api import load_packaged_module

from proteobench.exceptions import DatapointGenerationError
from proteobench.github.gh import GithubProteobotRepo
from proteobench.io.parsing.apb_settings import QUANT_MODULES, parameter_software, result_software
from proteobench.io.parsing.parse_settings import ParseSettingsBuilder
from proteobench.modules.constants import MODULE_SETTINGS_DIRS
from proteobench.modules.quant.apb_workflow import analyze_quant_upload, quant_parameters, validation_frame
from proteobench.modules.quant.quant_base_module import QuantModule
from proteobench.recommend import supported_tools
from proteobench.utils.server_io import MODULE_CLASSES
from proteobench.validation.checks import check_peptide_length
from proteobench.validation.config import ModuleValidationConfig

HERE = Path(__file__).parent
DATA = HERE / "data/quant"
QEXACTIVE = "quant_lfq_DDA_ion_QExactive"
AIF = "quant_lfq_DIA_ion_AIF"
DDA = DATA / "quant_lfq_ion_DDA_QExactive"
PARAMS = HERE / "params/mqpar_MQ2.1.3.0_noMBR.xml"
DEFINITIONS = Path(__file__).parents[1] / "proteobench/io/params/json/Quant"
QUANT_CLASSES = {cls.module_id: cls for cls in MODULE_CLASSES.values() if issubclass(cls, QuantModule)}


@pytest.fixture
def offline(quant_fasta_dir, monkeypatch):
    monkeypatch.setattr(GithubProteobotRepo, "clone_repo", lambda self: None)


@pytest.mark.parametrize("module_id", QUANT_MODULES)
def test_module_tools_are_supported_and_recommended(module_id):
    assert len(QUANT_MODULES) == 11
    name = QUANT_MODULES[module_id]
    module = load_packaged_module(name)
    builder = ParseSettingsBuilder(MODULE_SETTINGS_DIRS[module_id], module_id)
    available = {r.software_name for r in get_rules(name[:3].upper(), level=module.settings.general.level)}
    assert builder.INPUT_FORMATS
    assert {result_software(label) for label in builder.INPUT_FORMATS} <= available
    assert supported_tools(module_id) == [label for label in builder.INPUT_FORMATS if label != "Custom"]
    assert all(builder.get_upload_info(label) for label in builder.INPUT_FORMATS)
    assert QUANT_CLASSES[module_id].benchmarking is QuantModule.benchmarking
    assert set(module.settings.species_expected_ratio) == (
        {"YEAST", "HUMAN"} if name == "dia_singlecell" else {"YEAST", "ECOLI", "HUMAN"}
    )


def test_tool_aliases_and_module_visibility():
    assert result_software("WOMBAT") == "WOMBAT-P"
    assert result_software("Custom") == "pb_custom"
    assert result_software("FragPipe (DIA-NN quant)") == "DIA-NN"
    assert parameter_software("FragPipe (DIA-NN quant)") == "FragPipe"
    assert "MetaMorpheus" in supported_tools(QEXACTIVE)
    assert "FragPipe (DIA-NN quant)" in supported_tools(AIF)
    assert set(supported_tools(AIF)).isdisjoint({"MSAID", "MuMDIA"})
    assert supported_tools("quant_lfq_DDA_peptidoform") == ["WOMBAT"]


@pytest.mark.parametrize(
    "tool,file", [("MaxQuant", "MaxQuant_evidence_sample.txt"), ("Custom", "CustomFormat_DDA_quant_ions_test.txt")]
)
def test_quant_module_uses_apb_scores_at_every_cutoff(offline, tool, file):
    module = QUANT_CLASSES[QEXACTIVE]("")
    parameters = (PARAMS,) if tool == "MaxQuant" else ()
    metadata = module.load_params_file(list(parameters), tool, str(DEFINITIONS / "quant_lfq_DDA_ion.json"))
    if parameters:
        assert metadata.ident_fdr_psm == 0.01
    wide, points, result = module.benchmarking(
        DDA / file, tool, vars(metadata), pd.DataFrame(), parameter_files=parameters
    )
    (scored,) = result.layers.values()
    assert scored.proteins == "vendor"
    assert wide.equals(scored.analysis.diagnostics.legacy)
    assert len(wide) > 0
    assert {"precursor ion", "species", "nr_observed", "epsilon", "log2_A_vs_B"} <= set(wide)
    point = points.iloc[0]
    assert set(point.results) == set("123456")
    assert point.results == json.loads(scored.analysis.scores.model_dump_json())["results"]
    json.dumps(point.results, allow_nan=False)
    assert point.nr_feature == point.results["3"]["nr_feature"]
    assert point.software_name == tool
    assert point.old_new == "new"
    assert len(point.intermediate_hash) == 40
    assert result.submission(scored.layer_name).matrix.shape[0] == 6


def test_maxdia_upload_and_parameter_fields(offline):
    module = QUANT_CLASSES[AIF]("")
    params = HERE / "params/mqpar_maxdia.xml"
    fields = module.load_params_file(
        [BytesIO(params.read_bytes())], "MaxQuant", str(DEFINITIONS / "quant_lfq_DIA_ion.json")
    )
    assert (fields.min_peptide_length, fields.max_peptide_length) == (6, 40)
    assert (fields.min_precursor_charge, fields.max_precursor_charge) == (1, 4)
    assert fields.predictors_library == "Predicted by MaxQuant"
    assert fields.precursor_mass_tolerance == "[-10 ppm, 10 ppm]"
    source = DATA / "quant_lfq_ion_DIA_AIF/MaxDIA_sample_test.txt"
    wide, _, result = module.benchmarking(source, "MaxQuant", vars(fields), pd.DataFrame(), parameter_files=(params,))
    assert not wide.empty
    frame = validation_frame(result)
    assert {"proforma", "Sequence", "Proteins", "Charge", "contaminant"} <= set(frame)


def test_peptide_length_ignores_apb_proforma_annotations(quant_fasta_dir):
    source = DATA / "quant_lfq_ion_DIA_AIF/DIANN_1.9_beta_sample_report.tsv"
    frame = validation_frame(analyze_quant_upload(source, AIF, "DIA-NN"))
    modified = frame[frame.proforma.str.contains(r"\[")].iloc[:1]
    assert not modified.empty
    n = len(modified.Sequence.iloc[0])
    assert not check_peptide_length(
        modified, SimpleNamespace(min_peptide_length=n, max_peptide_length=n), ModuleValidationConfig()
    )
    issues = check_peptide_length(
        modified, SimpleNamespace(min_peptide_length=n + 1, max_peptide_length=None), ModuleValidationConfig()
    )
    assert [issue.code for issue in issues] == ["peptide_length_out_of_range"]


def test_missing_or_incompatible_inputs_fail(offline, monkeypatch):
    with pytest.raises(ValueError, match="not supported"):
        analyze_quant_upload(DDA / "MaxQuant_evidence_sample.txt", QEXACTIVE, "MuMDIA")
    with pytest.raises(ValueError, match="Missing search parameters"):
        quant_parameters([], "MaxQuant", QEXACTIVE, str(DEFINITIONS / "quant_lfq_DDA_ion.json"))
    monkeypatch.delenv("PROTEOBENCH_FASTA_DIR")
    with pytest.raises(ValueError, match="PROTEOBENCH_FASTA_DIR"):
        analyze_quant_upload(DDA / "MaxQuant_evidence_sample.txt", QEXACTIVE, "MaxQuant")


def test_dda_peptidoform_workflow(offline, tmp_path):
    source = DATA / "quant_lfq_peptidoform_DDA/WOMBAT_stand_pep_quant_mergedproline.csv"
    subset = tmp_path / source.name
    with source.open() as stream:
        subset.write_text(stream.readline() + stream.readline())
    module = QUANT_CLASSES["quant_lfq_DDA_peptidoform"]("")
    wide, points, result = module.benchmarking(subset, "WOMBAT", {"software_version": ""}, pd.DataFrame())
    assert result.configuration.general.level == "peptidoform"
    assert "peptidoform" in wide
    assert set(points.iloc[0].results) == set("123456")


def test_reference_without_matching_proteins_cannot_create_empty_point(offline, tmp_path, monkeypatch):
    reference = tmp_path / "ProteoBenchFASTA_MixedSpecies_HYE.fasta"
    reference.write_text(">sp|P10001|AAA_HUMAN\nGVFRRDTHK\n")
    monkeypatch.setenv("PROTEOBENCH_FASTA_DIR", str(tmp_path))
    source = DATA / "quant_lfq_ion_DIA_AIF/DIANN_1.9_beta_sample_report.tsv"
    with pytest.raises(DatapointGenerationError, match="No quantifiable features"):
        analyze_quant_upload(source, AIF, "DIA-NN")
