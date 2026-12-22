"""FragPipe (IonQuant ``combined_modified_peptide.tsv``) input for the DDA peptidoform module.

The fixture is a 1,343-row subset of the FragPipe 25.0 ``combined_modified_peptide.tsv`` from an
LFQ-MBR search of the ProteoBench DDA QExactive raw files. Rows were copied verbatim with the original
header. It keeps single-species HUMAN, YEAST and ECOLI peptides, contaminants (``Cont_`` in ``Protein``
and ``Cont_`` only in ``Mapped Proteins``), multi-species peptides, iRT peptides without a species, and
peptides with C carbamidomethylation, M oxidation and protein N-terminal acetylation.
"""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from proteobench.datapoint.quant_datapoint import QuantDatapointHYE
from proteobench.io.parsing.parse_peptidoform import load_input_file
from proteobench.io.parsing.parse_settings import ParseSettingsBuilder
from proteobench.modules.constants import MODULE_SETTINGS_DIRS
from proteobench.modules.quant.quant_lfq_peptidoform_DDA import DDAQuantPeptidoformModule
from proteobench.score.quantscoresHYE import QuantScoresHYE

MODULE_ID = "quant_lfq_DDA_peptidoform"
TESTDATA_DIR = Path(__file__).parent / "data" / "quant" / "quant_lfq_peptidoform_DDA"
FRAGPIPE_FILE = TESTDATA_DIR / "FragPipe_25_combined_modified_peptide_trimmed.tsv"
N_ROWS = 1343
RUNS = [f"LFQ_Orbitrap_DDA_Condition_{c}_Sample_Alpha_0{i}" for c in "AB" for i in (1, 2, 3)]
SPECIES = ["HUMAN", "YEAST", "ECOLI"]

USER_INPUT = {
    "software_name": "FragPipe",
    "software_version": "25.0",
    "search_engine": "MSFragger",
    "search_engine_version": "4.5",
    "ident_fdr_psm": 0.01,
    "ident_fdr_peptide": 0.01,
    "ident_fdr_protein": 0.01,
    "enable_match_between_runs": True,
    "precursor_mass_tolerance": "[-20, 20]",
    "fragment_mass_tolerance": "[-20, 20]",
    "enzyme": "Trypsin",
    "allowed_miscleavages": 2,
    "min_peptide_length": 7,
    "max_peptide_length": 50,
}


@pytest.fixture(scope="module")
def input_df():
    return load_input_file(str(FRAGPIPE_FILE), "FragPipe")


@pytest.fixture(scope="module")
def parse_settings():
    return ParseSettingsBuilder(parse_settings_dir=MODULE_SETTINGS_DIRS[MODULE_ID], module_id=MODULE_ID).build_parser(
        "FragPipe"
    )


@pytest.fixture(scope="module")
def standard_format(input_df, parse_settings):
    return parse_settings.convert_to_standard_format(input_df.copy())


@pytest.fixture(scope="module")
def intermediate(standard_format, parse_settings):
    standard_df, replicate_to_raw = standard_format
    quant_score = QuantScoresHYE("peptidoform", parse_settings.species_expected_ratio(), parse_settings.species_dict())
    return quant_score.generate_intermediate(standard_df.copy(), replicate_to_raw)


class TestFragPipeLoad:
    def test_load_keeps_all_rows_and_columns(self, input_df):
        raw = pd.read_csv(FRAGPIPE_FILE, sep="\t", low_memory=False)
        assert len(input_df) == N_ROWS
        assert list(input_df.columns) == list(raw.columns)
        for run in RUNS:
            assert f"{run} Intensity" in input_df.columns
            assert f"{run} MaxLFQ Intensity" in input_df.columns
        assert "Charges" in input_df.columns
        assert "Charge" not in input_df.columns

    def test_protein_includes_mapped_proteins(self, input_df):
        raw = pd.read_csv(FRAGPIPE_FILE, sep="\t", low_memory=False)
        expected = raw["Protein"] + "," + raw["Mapped Proteins"].fillna("")
        assert (input_df["Protein"] == expected).all()
        row = input_df.loc[input_df["Modified Sequence"] == "ALANSLAC[57.0215]QGK", "Protein"].iloc[0]
        assert row == "sp|P04075|ALDOA_HUMAN,sp|Cont_P00883|ALDOA_RABIT"

    def test_decoys_are_removed(self, tmp_path):
        """With phi-report.print-decoys=true IonQuant writes rev_ rows; they keep the target's species suffix."""
        raw = pd.read_csv(FRAGPIPE_FILE, sep="\t", low_memory=False)
        targets = raw[
            ~raw["Modified Sequence"].str.contains("[", regex=False)
            & raw["Protein"].str.endswith("_HUMAN")
            & raw["Mapped Proteins"].isna()
        ].head(5)
        decoys = targets.copy()
        decoys["Peptide Sequence"] = decoys["Peptide Sequence"].map(lambda seq: seq[-2::-1] + seq[-1])
        decoys["Modified Sequence"] = decoys["Peptide Sequence"]
        decoys["Protein"] = "rev_" + decoys["Protein"]
        path = tmp_path / "combined_modified_peptide.tsv"
        pd.concat([raw, decoys], ignore_index=True).to_csv(path, sep="\t", index=False)

        loaded = load_input_file(str(path), "FragPipe")
        assert not loaded["Protein"].str.startswith("rev_").any()
        pd.testing.assert_frame_equal(loaded, load_input_file(str(FRAGPIPE_FILE), "FragPipe"))

        parser = ParseSettingsBuilder(MODULE_SETTINGS_DIRS[MODULE_ID], MODULE_ID).build_parser("FragPipe")
        standard_df, _ = parser.convert_to_standard_format(loaded)
        assert not standard_df["Proteins"].str.startswith("rev_").any()
        assert not set(decoys["Peptide Sequence"]) & set(standard_df["peptidoform"])

    def test_upload_info(self):
        info = ParseSettingsBuilder(MODULE_SETTINGS_DIRS[MODULE_ID], MODULE_ID).get_upload_info("FragPipe")
        assert info["datapoint_file"] == "combined_modified_peptide.tsv"
        assert info["params_file"] == "fragpipe.workflow"
        assert info["datapoint_file_description"]
        assert info["params_file_description"]


class TestFragPipeStandardFormat:
    def test_columns_and_runs(self, standard_format, parse_settings):
        standard_df, replicate_to_raw = standard_format
        for column in ["peptidoform", "proforma", "Sequence", "Proteins", "Raw file", "Intensity", "replicate"]:
            assert column in standard_df.columns
        assert "Charge" not in standard_df.columns
        assert "precursor ion" not in standard_df.columns
        assert set(standard_df["Raw file"]) == {f"{run} Intensity" for run in RUNS}
        assert sorted(replicate_to_raw) == ["A", "B"]
        assert all(len(raws) == 3 for raws in replicate_to_raw.values())
        assert set(standard_df["Raw file"].map(parse_settings.run_mapper)) == {run[17:] for run in RUNS}
        assert (standard_df["Intensity"] > 0).all()
        # One row per modified peptide in the input, so one row per peptidoform and run.
        assert not standard_df.duplicated(["peptidoform", "Raw file"]).any()

    @pytest.mark.parametrize(
        "modified_sequence, proforma",
        [
            ("n[42.0106]AAAAAAGAGPEM[15.9949]VR", "[Acetyl]-AAAAAAGAGPEM[Oxidation]VR"),
            (
                "n[42.0106]ADDLDFETGDAGASATFPM[15.9949]QC[57.0215]SALR",
                "[Acetyl]-ADDLDFETGDAGASATFPM[Oxidation]QC[Carbamidomethyl]SALR",
            ),
            ("AVGIWHC[57.0215]GSC[57.0215]M[15.9949]K", "AVGIWHC[Carbamidomethyl]GSC[Carbamidomethyl]M[Oxidation]K"),
            ("C[57.0215]GFTPQYK", "C[Carbamidomethyl]GFTPQYK"),
            ("LNFSHGTHEYHAETIK", "LNFSHGTHEYHAETIK"),
        ],
    )
    def test_proforma(self, standard_format, modified_sequence, proforma):
        standard_df, _ = standard_format
        peptidoforms = set(standard_df.loc[standard_df["Modified Sequence"] == modified_sequence, "peptidoform"])
        assert peptidoforms == {proforma}

    @pytest.mark.parametrize(
        "modified_sequence, proforma",
        [
            # IonQuant writes FragPipe's pyro-Glu variable modifications with four decimals.
            ("n[-17.0265]QPEPTIDEK", "[Gln->pyro-Glu]-QPEPTIDEK"),
            ("n[-18.0106]EPEPTIDEK", "[Glu->pyro-Glu]-EPEPTIDEK"),
        ],
    )
    def test_pyro_glu_is_named(self, parse_settings, modified_sequence, proforma):
        df = pd.DataFrame({"Modified Sequence": [modified_sequence]})
        df = parse_settings.modification_parser.convert_to_proforma(df, "peptidoform")
        assert df["peptidoform"].tolist() == [proforma]

    def test_all_modifications_mapped_to_names(self, standard_format):
        standard_df, _ = standard_format
        tokens = set(standard_df["peptidoform"].str.findall(r"\[([^\]]+)\]").explode().dropna())
        assert tokens == {"Acetyl", "Carbamidomethyl", "Oxidation"}
        # No FragPipe "n[...]" terminus marker and no "/charge" suffix in the peptidoform.
        assert not standard_df["peptidoform"].str.contains("n[", regex=False).any()
        assert not standard_df["peptidoform"].str.contains("/", regex=False).any()

    def test_contaminants_removed(self, standard_format, input_df):
        standard_df, _ = standard_format
        assert not standard_df["Proteins"].str.contains("Cont_").any()
        # Contaminant flagged only through "Mapped Proteins" is removed as well.
        assert "C[Carbamidomethyl]AVVDVPFGGAK" not in set(standard_df["peptidoform"])
        assert input_df["Protein"].str.contains("Cont_").sum() > 0

    def test_intensity_is_not_maxlfq(self, standard_format):
        standard_df, _ = standard_format
        raw = pd.read_csv(FRAGPIPE_FILE, sep="\t", low_memory=False).set_index("Modified Sequence")
        run = RUNS[0]
        value = standard_df.loc[
            (standard_df["Modified Sequence"] == "AAAFEGELIPASQIDR") & (standard_df["Raw file"] == f"{run} Intensity"),
            "Intensity",
        ]
        assert len(value) == 1
        assert value.iloc[0] == raw.at["AAAFEGELIPASQIDR", f"{run} Intensity"]
        assert value.iloc[0] != raw.at["AAAFEGELIPASQIDR", f"{run} MaxLFQ Intensity"]


class TestFragPipeScoring:
    def test_intermediate_has_all_species(self, intermediate):
        assert len(intermediate) > 0
        assert set(intermediate["species"]) == set(SPECIES)
        counts = intermediate.loc[intermediate["nr_observed"] >= 3, "species"].value_counts()
        for species in SPECIES:
            assert counts.get(species, 0) > 100
        # iRT peptides (no species flag) are not scored.
        assert not {"DGLDAASYYAPVR", "LGGNEQVTR", "VEATFGVDESNAK"} & set(intermediate["peptidoform"])

    def test_datapoint_metrics(self, intermediate):
        datapoint = QuantDatapointHYE.generate_datapoint(
            intermediate, "FragPipe", dict(USER_INPUT), default_cutoff_min_feature=3
        )
        results = datapoint["results"][3]
        assert results["nr_feature"] == (intermediate["nr_observed"] >= 3).sum()
        assert datapoint["nr_feature"] == results["nr_feature"]
        for species in SPECIES:
            assert np.isfinite(results[f"median_abs_epsilon_{species}"])
            assert np.isfinite(results[f"median_log2_empirical_{species}"])
        # Expected A/B ratios: HUMAN 1, YEAST 2, ECOLI 0.25.
        assert abs(results["median_log2_empirical_HUMAN"]) < 0.5
        assert 0.5 < results["median_log2_empirical_YEAST"] < 1.5
        assert -2.5 < results["median_log2_empirical_ECOLI"] < -1.5
        assert 0 < results["median_abs_epsilon_global"] < 0.5

    def test_module_benchmarking(self, monkeypatch, intermediate):
        monkeypatch.setattr("proteobench.github.gh.GithubProteobotRepo.clone_repo", lambda *a, **kw: None)
        module = DDAQuantPeptidoformModule(token="")
        intermediate_module, all_datapoints, input_df = module.benchmarking(
            str(FRAGPIPE_FILE), "FragPipe", dict(USER_INPUT), all_datapoints=pd.DataFrame()
        )
        assert len(input_df) == N_ROWS
        assert len(all_datapoints) == 1
        pd.testing.assert_frame_equal(intermediate_module, intermediate)
        assert all_datapoints.iloc[0]["software_name"] == "FragPipe"
        assert all_datapoints.iloc[0]["results"][3]["nr_feature"] > 0
