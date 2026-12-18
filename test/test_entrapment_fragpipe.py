"""FragPipe 25 (FragDIA) output in the entrapment module entrapment_DIA_ion_Astral.

FragPipe 25 quantifies DIA data with FragDIA and writes ``dia-quant-output/combined_precursor.tsv``,
one row per precursor with an experiment-wide ``Global Precursor Q Value``, which the module benchmarks.

The fixtures are verbatim line subsets of two real FragPipe 25.0 (FragDIA 0.13.0) DIA-PredLib
searches of the ProteoBench entrapment Astral runs (entrapment peptide FASTA with peptide-level
pseudo-reversed decoys, enzyme nocleavage, C carbamidomethylation fixed, M oxidation variable,
1% global precursor FDR):

* ``FragPipe_25_combined_precursor_entrapment_sample.tsv``: the default output (no decoys). Its
  rows were picked so that the pairing of each entrapment with its target is known exactly (see the
  constants below), and so that unpaired targets carry C and M modifications.
* ``FragPipe_25_combined_precursor_entrapment_decoys_sample.tsv``: the same precursors from the same
  search run with ``fragdia.report-decoys=true`` (identical target rows), plus 16 of its decoys
  (``Is Decoy`` true, ``Protein`` ``rev_<target protein>``).
* ``FragPipe_25_entrapment_mapping_sample.tsv``: the rows of the module's mapping file
  (``ProteoBenchFASTA_Entrapment_Human_with_contaminants_entrapment_pep.txt.gz``) whose sequence is a
  fixture peptide or modified sequence, plus the other member of each of those pairs. It gives the
  same intermediate as the full mapping file for these fixtures and keeps the tests offline.
"""

import inspect
import os
import re

import numpy as np
import pandas as pd
import pytest

from proteobench.exceptions import EntrapmentError
from proteobench.io.parsing.parse_ion import _decoy_flags_to_bool, load_input_file
from proteobench.io.parsing.parse_settings import ParseSettingsBuilder
from proteobench.modules.constants import MODULE_SETTINGS_DIRS
from proteobench.modules.entrapment.entrapment_base_module import EntrapmentModule
from proteobench.modules.entrapment.entrapment_ion_DIA_Astral import DIAEntrapmentIonModuleAstral
from proteobench.plotting.plot_generator_entrapment import EntrapmentPlotGenerator
from proteobench.score.entrapmentscores import EntrapmentScores

DATA_DIR = os.path.join(os.path.dirname(__file__), "data", "entrapment")
FIXTURE = os.path.join(DATA_DIR, "FragPipe_25_combined_precursor_entrapment_sample.tsv")
DECOY_FIXTURE = os.path.join(DATA_DIR, "FragPipe_25_combined_precursor_entrapment_decoys_sample.tsv")
MAPPING_FILE = os.path.join(DATA_DIR, "FragPipe_25_entrapment_mapping_sample.tsv")
MODULE_ID = "entrapment_DIA_ion_Astral"

# Composition of the fixture. Pairing is per precursor: same peptide_pair_index and same charge.
N_ENTRAP_NO_PAIR = 8  # entrapments whose paired target peptide is not identified at all
N_ENTRAP_OTHER_CHARGE = 2  # entrapments whose paired target is identified only at another charge
N_ENTRAP_LOWER = 6  # entrapments whose paired target has a better (lower) rank: the target wins
N_ENTRAP_HIGHER = 4  # entrapments with a better rank than their paired target: the entrapment wins
NR_ENTRAPMENTS = N_ENTRAP_NO_PAIR + N_ENTRAP_OTHER_CHARGE + N_ENTRAP_LOWER + N_ENTRAP_HIGHER
NR_TARGETS = 184
NR_DECOYS = 16
REPORTED_FDR = 0.00931572  # the largest Global Precursor Q Value in the fixture

USER_INPUT = {
    "software_name": "FragPipe",
    "software_version": "25.0",
    "search_engine": "FragDIA",
    "search_engine_version": "0.13.0",
    "ident_fdr_psm": 0.01,
    "ident_fdr_peptide": 1,
    "ident_fdr_protein": 1,
    "enable_match_between_runs": True,
    "precursor_mass_tolerance": "[-10 ppm, 10 ppm]",
    "fragment_mass_tolerance": "[-20 ppm, 20 ppm]",
    "enzyme": "nocleavage",
    "allowed_miscleavages": 0,
    "min_peptide_length": 7,
    "max_peptide_length": 35,
}


def _parser():
    return ParseSettingsBuilder(parse_settings_dir=MODULE_SETTINGS_DIRS[MODULE_ID], module_id=MODULE_ID).build_parser(
        "FragPipe"
    )


def _module():
    """An EntrapmentModule without the GitHub clone, reading the trimmed mapping fixture."""
    module = EntrapmentModule.__new__(EntrapmentModule)
    module.mapping_file = MAPPING_FILE
    return module


def _standard(path=FIXTURE):
    return _parser().convert_to_standard_format(load_input_file(path, "FragPipe"))


def _intermediate(path=FIXTURE):
    return EntrapmentScores().generate_intermediate(_module()._apply_mapping(_standard(path)))


def _raw(path):
    return pd.read_csv(path, sep="\t", low_memory=False)


class TestFragPipeSettings:
    def test_fragpipe_is_registered_with_the_entrapment_toml(self):
        builder = ParseSettingsBuilder(parse_settings_dir=MODULE_SETTINGS_DIRS[MODULE_ID], module_id=MODULE_ID)
        assert "FragPipe" in builder.INPUT_FORMATS
        toml_path = os.path.normpath(builder.PARSE_SETTINGS_FILES["FragPipe"])
        assert toml_path == os.path.normpath(
            os.path.join(MODULE_SETTINGS_DIRS[MODULE_ID], "parse_settings_fragpipe_DIA.toml")
        )

    def test_upload_info_names_the_fragdia_table_and_workflow(self):
        builder = ParseSettingsBuilder(parse_settings_dir=MODULE_SETTINGS_DIRS[MODULE_ID], module_id=MODULE_ID)
        info = builder.get_upload_info("FragPipe")
        assert info["datapoint_file"] == "combined_precursor.tsv"
        assert "dia-quant-output" in info["datapoint_file_description"]
        assert info["params_file"] == "fragpipe.workflow"

    def test_ionquant_combined_ion_is_rejected(self):
        """Only FragDIA's combined_precursor.tsv has the Global Precursor Q Value the module tests."""
        combined_ion = os.path.join(
            os.path.dirname(__file__), "data", "quant", "quant_lfq_ion_DIA_AIF", "Fragpipe_combined_ion.tsv"
        )
        loaded = load_input_file(combined_ion, "FragPipe")
        with pytest.raises(ValueError, match="Global Precursor Q Value"):
            _parser().convert_to_standard_format(loaded)


class TestFragDIAParsing:
    def test_standard_columns(self):
        raw = _raw(FIXTURE)
        standard = _standard()
        assert len(standard) == len(raw) == NR_TARGETS + NR_ENTRAPMENTS
        assert {"Sequence", "Peptide", "Charge", "Q-Value", "Proteins"} <= set(standard.columns)
        assert standard["Peptide"].tolist() == raw["Peptide Sequence"].tolist()
        assert standard["Charge"].tolist() == raw["Charge"].tolist()

    def test_q_value_is_the_global_precursor_q_value(self):
        raw = _raw(FIXTURE)
        standard = _standard()
        assert standard["Q-Value"].tolist() == raw["Global Precursor Q Value"].tolist()
        # The library and peptide q-values are other columns and must not be used.
        assert standard["Q-Value"].tolist() != raw["Library Precursor Q Value"].tolist()

    def test_modifications_become_mapping_notation(self):
        raw = _raw(FIXTURE)
        assert set(re.findall(r"UniMod:\d+", " ".join(raw["Modified Sequence"]))) == {"UniMod:4", "UniMod:35"}
        expected = (
            raw["Modified Sequence"]
            .str.replace("(UniMod:4)", "[Carbamidomethyl]", regex=False)
            .str.replace("(UniMod:35)", "[Oxidation]", regex=False)
        )
        sequences = _standard()["Sequence"]
        assert sequences.tolist() == expected.tolist()
        assert sequences.str.contains("C[Carbamidomethyl]", regex=False).sum() > 0
        assert sequences.str.contains("M[Oxidation]", regex=False).sum() > 0


class TestFragDIADecoys:
    def test_fixture_holds_reported_decoys(self):
        raw = _raw(DECOY_FIXTURE)
        assert raw["Is Decoy"].dtype == bool
        decoys = raw[raw["Is Decoy"]]
        assert len(decoys) == NR_DECOYS
        assert decoys["Protein"].str.startswith("rev_").all()
        assert not raw.loc[~raw["Is Decoy"], "Protein"].str.startswith("rev_").any()

    def test_decoys_are_removed_on_loading(self):
        loaded = load_input_file(DECOY_FIXTURE, "FragPipe")
        assert len(loaded) == NR_TARGETS + NR_ENTRAPMENTS
        assert not loaded["Is Decoy"].any()
        assert not loaded["Protein"].str.startswith("rev_").any()
        # The remaining rows are those of the run without decoys. Start and End become float
        # because FragDIA leaves them empty for decoys.
        pd.testing.assert_frame_equal(
            loaded.drop(columns=["Is Decoy"]), load_input_file(FIXTURE, "FragPipe"), check_dtype=False
        )

    def test_rev_proteins_are_removed_without_the_decoy_column(self, tmp_path):
        raw = _raw(DECOY_FIXTURE).drop(columns=["Is Decoy"])
        path = tmp_path / "combined_precursor.tsv"
        raw.to_csv(path, sep="\t", index=False)
        loaded = load_input_file(str(path), "FragPipe")
        pd.testing.assert_frame_equal(loaded, load_input_file(FIXTURE, "FragPipe"), check_dtype=False)

    def test_same_intermediate_with_or_without_reported_decoys(self):
        pd.testing.assert_frame_equal(_intermediate(DECOY_FIXTURE), _intermediate(FIXTURE))

    @pytest.mark.parametrize(
        "flags,expected",
        [
            (pd.Series([True, False]), [True, False]),
            (pd.Series(["true", "false", "TRUE", " True ", "", None]), [True, False, True, True, False, False]),
            (pd.Series([1, 0, np.nan]), [True, False, False]),
            (pd.Series([True, None], dtype=object), [True, False]),
            (pd.Series([True, pd.NA, False], dtype="boolean"), [True, False, False]),
        ],
    )
    def test_decoy_flag_spellings(self, flags, expected):
        assert _decoy_flags_to_bool(flags).tolist() == expected


class TestFragDIAEntrapmentScoring:
    @pytest.fixture(autouse=True)
    def _init(self):
        self.intermediate = _intermediate()

    def test_target_and_entrapment_counts(self):
        counts = self.intermediate["Target or Entrapment"].value_counts()
        assert counts["target"] == NR_TARGETS
        assert counts["entrapment"] == NR_ENTRAPMENTS
        assert self.intermediate["peptide_pair_index"].notna().all()

    def test_entrapments_with_modifications_are_mapped(self):
        entrapments = self.intermediate[self.intermediate["Target or Entrapment"] == "entrapment"]
        assert entrapments["Sequence"].str.contains("[Carbamidomethyl]", regex=False).any()
        assert entrapments["Sequence"].str.contains("[Oxidation]", regex=False).any()

    def test_reported_fdr_is_the_largest_global_precursor_q_value(self):
        assert EntrapmentScores.calculate_reported_fdr(self.intermediate) == pytest.approx(REPORTED_FDR)
        assert _raw(FIXTURE)["Global Precursor Q Value"].max() == pytest.approx(REPORTED_FDR)

    def test_fdp_estimates(self):
        n = NR_TARGETS + NR_ENTRAPMENTS
        assert EntrapmentScores.calculate_lower_bound_fdp(self.intermediate) == pytest.approx(NR_ENTRAPMENTS / n)
        assert EntrapmentScores.calculate_upper_bound_combined_fdp(self.intermediate) == pytest.approx(
            2 * NR_ENTRAPMENTS / n
        )

        # Independent re-derivation of the paired FDP (Wen et al. 2025, eq. 2), at precursor level.
        target_rank = {
            (row.peptide_pair_index, row.Charge): row.Score
            for row in self.intermediate[self.intermediate["Target or Entrapment"] == "target"].itertuples()
        }
        nr_e_s_t = nr_e_t_s = 0
        for row in self.intermediate[self.intermediate["Target or Entrapment"] == "entrapment"].itertuples():
            partner_rank = target_rank.get((row.peptide_pair_index, row.Charge))
            if partner_rank is None:
                nr_e_s_t += 1
            elif row.Score < partner_rank:
                nr_e_t_s += 1
        assert nr_e_s_t == N_ENTRAP_NO_PAIR + N_ENTRAP_OTHER_CHARGE
        assert nr_e_t_s == N_ENTRAP_HIGHER
        expected = (NR_ENTRAPMENTS + nr_e_s_t + 2 * nr_e_t_s) / n
        assert EntrapmentScores.calculate_paired_fdp(self.intermediate) == pytest.approx(expected)

    def test_metrics_and_verdict(self):
        metrics = EntrapmentScores().calculate_metrics(self.intermediate)
        assert metrics["nr_id_features"] == NR_TARGETS + NR_ENTRAPMENTS
        assert metrics["reported_fdr_parsed_from_input"] == pytest.approx(REPORTED_FDR)
        # The fixture over-represents entrapments, so the FDR is clearly underestimated.
        assert metrics["category_combined"] == metrics["category_paired"] == "invalid"
        assert metrics["fdp_curve"]


class TestUnsupportedModifications:
    """Only M oxidation and C carbamidomethylation are in the mapping; others fail as for DIA-NN."""

    def _with_modified_row(self, tmp_path, rewrite):
        raw = _raw(FIXTURE)
        row = raw.index[~raw["Modified Sequence"].str.contains("(", regex=False)][0]
        raw.at[row, "Modified Sequence"] = rewrite(raw.at[row, "Modified Sequence"])
        path = tmp_path / "combined_precursor.tsv"
        raw.to_csv(path, sep="\t", index=False)
        return str(path)

    def test_n_terminal_acetyl_is_named_and_rejected(self, tmp_path):
        standard = _standard(self._with_modified_row(tmp_path, lambda seq: "n(UniMod:1)" + seq))
        assert standard["Sequence"].str.startswith("[Acetyl]-").sum() == 1
        with pytest.raises(EntrapmentError, match="Acetyl"):
            _module()._apply_mapping(standard)

    def test_unknown_unimod_is_rejected(self, tmp_path):
        standard = _standard(self._with_modified_row(tmp_path, lambda seq: seq[:1] + "(UniMod:21)" + seq[1:]))
        # Kept as the tag, as for DIA-NN results.
        assert standard["Sequence"].str.contains("[(unimod:21)]", regex=False).sum() == 1
        with pytest.raises(EntrapmentError, match="unimod:21"):
            _module()._apply_mapping(standard)

    @pytest.mark.parametrize(
        "rewrite", [lambda seq: seq[:1] + "[+100.0000]" + seq[1:], lambda seq: "n[+100.0000]" + seq]
    )
    def test_mass_tag_is_rejected(self, tmp_path, rewrite):
        """FragDIA writes a modification without a UniMod accession as its mass; it must not pass as unmodified."""
        standard = _standard(self._with_modified_row(tmp_path, rewrite))
        assert standard["Sequence"].str.contains("[+100.0000]", regex=False).sum() == 1
        with pytest.raises(EntrapmentError, match=r"\+100\.0000"):
            _module()._apply_mapping(standard)


class TestModuleBenchmarking:
    @pytest.fixture(autouse=True)
    def _mock_github(self, monkeypatch):
        monkeypatch.setattr("proteobench.github.gh.GithubProteobotRepo.clone_repo", lambda *a, **k: None)
        monkeypatch.setattr(
            "proteobench.github.gh.GithubProteobotRepo.read_results_json_repo", lambda *a, **k: pd.DataFrame()
        )

    def _benchmark(self, path):
        module = DIAEntrapmentIonModuleAstral("")
        module.mapping_file = MAPPING_FILE
        return module.benchmarking(path, "FragPipe", dict(USER_INPUT), None)

    def test_benchmarking(self):
        intermediate, all_datapoints, input_df = self._benchmark(FIXTURE)
        assert len(input_df) == NR_TARGETS + NR_ENTRAPMENTS
        assert len(intermediate) == NR_TARGETS + NR_ENTRAPMENTS
        datapoint = all_datapoints.iloc[-1]
        assert datapoint["software_name"] == "FragPipe"
        assert datapoint["nr_id_features"] == NR_TARGETS + NR_ENTRAPMENTS
        assert datapoint["reported_fdr_parsed_from_input"] == pytest.approx(REPORTED_FDR)
        assert datapoint["lower_bound_FDP"] == pytest.approx(NR_ENTRAPMENTS / (NR_TARGETS + NR_ENTRAPMENTS))
        assert datapoint["category_paired"] == "invalid"

    def test_reported_decoys_do_not_change_the_datapoint(self):
        _, without_decoys, _ = self._benchmark(FIXTURE)
        _, with_decoys, input_df = self._benchmark(DECOY_FIXTURE)
        assert len(input_df) == NR_TARGETS + NR_ENTRAPMENTS
        for key in ("intermediate_hash", "nr_id_features", "lower_bound_FDP", "combined_FDP", "paired_FDP"):
            assert with_decoys.iloc[-1][key] == without_decoys.iloc[-1][key]


class TestFragPipeMarker:
    VERDICT_SYMBOLS = {"circle", "triangle-up", "x"}  # valid, inconclusive, invalid

    def test_fragpipe_marker_is_not_a_verdict_symbol_and_not_shared(self):
        markers = inspect.signature(EntrapmentPlotGenerator.plot_main_metric).parameters["software_markers"].default
        assert markers["FragPipe"] not in self.VERDICT_SYMBOLS
        others = {tool: marker for tool, marker in markers.items() if tool != "FragPipe"}
        assert markers["FragPipe"] not in others.values()

    def test_colorblind_mode_draws_the_fragpipe_marker(self):
        result_df = pd.DataFrame(
            {
                "software_name": ["FragPipe"],
                "software_version": ["25.0"],
                "lower_bound_FDP": [0.01],
                "paired_FDP": [0.02],
                "nr_id_features": [100],
                "category_paired": ["invalid"],
            }
        )
        fig = EntrapmentPlotGenerator().plot_main_metric(result_df, colorblind_mode=True)
        trace = next(trace for trace in fig.data if trace.name == "FragPipe")
        assert trace.marker.symbol == ("bowtie",)
