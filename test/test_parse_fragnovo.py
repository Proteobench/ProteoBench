"""FragNovo (FragPipe 25 and later) in the de novo module: loader, parse settings and scoring.

The fixture is the real ``<run>.denovo.tsv`` that FragPipe 25.0 wrote for the module's MGF, converted to mzML
(FragNovo 0.10.0, DDA model, built-in weights), trimmed to 260 spectra with all their candidates:
scans 0-249, some of which have no candidate, plus spectra whose top-ranked prediction carries
each modification FragNovo writes. ``ground_truth_subset.csv`` holds the module's ground-truth
rows for the same spectra, so nothing is downloaded.

``denovo_benchmark_test_tl.fragnovo.denovo.tsv`` holds every candidate of three spectra from FragPipe 25.0's de novo
transfer-learning workflow on the same data (FragNovo's LoRA weights fine-tuned on the run's MSFragger PSMs, whose
variable modifications include the ground truth's N-terminal carbamylation plus ammonia loss, 25.980265). Fine-tuned
FragNovo writes that modification as one token, ``n[25.9803]``, which the built-in weights never do.
``ground_truth_subset_tl.csv`` holds the ground-truth rows of those spectra.
"""

import io
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import proteobench.io.parsing.parse_settings as parse_settings_module
from proteobench.github.gh import GithubProteobotRepo
from proteobench.io.parsing.parse_denovo import _fragnovo_position_scores, load_input_file
from proteobench.io.parsing.parse_settings import (
    ParseSettingsBuilder,
    parse_peptidoform_or_none,
    parse_score_string,
)
from proteobench.modules.constants import MODULE_SETTINGS_DIRS
from proteobench.modules.denovo.denovo_DDA_HCD import DDAHCDDeNovoModule
from proteobench.plotting.plot_generator_denovo import SOFTWARE_COLORS, SOFTWARE_MARKERS
from proteobench.score.denovoscores import DenovoScores

TOOL = "FragPipe (FragNovo)"
MODULE_ID = "denovo_DDA_HCD"
FRAGNOVO_DIR = Path(__file__).parent / "data" / "denovo" / "results" / "fragnovo"
FRAGNOVO_RESULTS = FRAGNOVO_DIR / "denovo_benchmark_test.fragnovo.denovo.tsv"
GROUND_TRUTH_SUBSET = FRAGNOVO_DIR / "ground_truth_subset.csv"
FRAGNOVO_TL_RESULTS = FRAGNOVO_DIR / "denovo_benchmark_test_tl.fragnovo.denovo.tsv"
GROUND_TRUTH_SUBSET_TL = FRAGNOVO_DIR / "ground_truth_subset_tl.csv"
WORKFLOW = Path(__file__).parent / "params" / "denovo" / "fragnovo" / "fragpipe_v25_FragNovo.workflow"

# FragNovo's own columns, the whole of its --output-format native file.
NATIVE_COLUMNS = [
    "spectrum_id",
    "scan_number",
    "prediction",
    "score",
    "experimental_mz",
    "charge",
    "prediction_mz",
    "delta_mz",
    "mass_match",
    "isotope",
    "ptm_count",
    "ptm_sites",
    "candidate_rank",
    "backbone_cleavage_score",
    "AA_post_score",
]

# Top-ranked predictions that equal the ground truth, one or more per modification FragNovo writes.
EXACT_SCANS = {
    0: "GATVHGHSVR",
    2: "AHQRPC[UNIMOD:4]FR",
    22: "[UNIMOD:1]-GATVHGHSVR",
    83: "VHTGM[UNIMOD:35]PEVVK",
    90: "AGQFNN[UNIMOD:7]ASAENTC[UNIMOD:4]AEHEHHH",
    91: "LVGC[UNIMOD:4]M[UNIMOD:35]MHER",
    275: "[UNIMOD:385]-QHLDNVR",
    389: "[UNIMOD:5]-MTFVTGC[UNIMOD:4]K",
    400: "ETGYVN[UNIMOD:7]SVK",
    530: "[UNIMOD:385]-QVEKPAVAPK",
    654: "[UNIMOD:5]-MVAGTVVGDEPK",
    766: "STSGDTHLGGDDFDQ[UNIMOD:7]R",
    2190: "[UNIMOD:1]-MVVEVSK",
}
ABSENT_SCANS = [14, 15, 16, 21, 249]  # no candidate matched the precursor mass
RANK_TWO_RIGHT_SCAN = 25  # rank 1 HEQAAAHAADYQR, rank 2 the ground truth HEQAAAHAADGYAR

# Top-ranked n[25.9803]... predictions of the fine-tuned run that equal the ground truth.
TL_EXACT_SCANS = {
    41566: "[Formula:H-2C1O1]-EVFDYAVLR",
    49669: "[Formula:H-2C1O1]-C[UNIMOD:4]MSNFALGR",
    51881: "[Formula:H-2C1O1]-QQAQQPSDMQAAYQQEQAR",
}


def _scan(spectrum_id: pd.Series) -> pd.Series:
    return spectrum_id.str.extract(r"scan=(\d+)", expand=False).astype(int)


@pytest.fixture(scope="module")
def raw():
    """The fixture as FragNovo wrote it: every candidate of every spectrum, all text."""
    df = pd.read_csv(FRAGNOVO_RESULTS, sep="\t", dtype=str, keep_default_na=False)
    df["scan"] = _scan(df["spectrum_id"])
    return df


@pytest.fixture(scope="module")
def loaded():
    return load_input_file(FRAGNOVO_RESULTS, TOOL)


def _use_ground_truth(subset, tmp_path, monkeypatch):
    """Point the parser at a ground-truth subset instead of the server copy."""
    df = pd.read_csv(subset)
    df.to_csv(tmp_path / parse_settings_module.GROUND_TRUTH_FILENAME, index=False, compression="gzip")
    monkeypatch.setattr(parse_settings_module, "GROUND_TRUTH_DIR_SERVER", str(tmp_path / "server"))
    monkeypatch.setattr(parse_settings_module, "GROUND_TRUTH_DIR_LOCAL_DENOVO", str(tmp_path))
    return df


@pytest.fixture
def ground_truth(tmp_path, monkeypatch):
    return _use_ground_truth(GROUND_TRUTH_SUBSET, tmp_path, monkeypatch)


@pytest.fixture
def no_species_download(monkeypatch):
    """The species peptide sets come from the ProteoBench server; the FASTA category is not tested here."""
    monkeypatch.setattr(DenovoScores, "load_species_sets", lambda self, path=None: {})


@pytest.fixture
def parser():
    return ParseSettingsBuilder(parse_settings_dir=MODULE_SETTINGS_DIRS[MODULE_ID], module_id=MODULE_ID).build_parser(
        TOOL
    )


@pytest.fixture
def standard(ground_truth, parser, loaded):
    return parser.convert_to_standard_format(loaded.copy())


@pytest.fixture
def scored(standard, no_species_download):
    return DenovoScores().generate_intermediate(standard).set_index("spectrum_id")


class TestLoader:
    def test_keeps_only_the_top_ranked_candidate(self, raw, loaded):
        assert len(raw) > len(loaded)
        assert set(loaded["candidate_rank"]) == {1}
        assert loaded["spectrum_id"].is_unique
        # Every spectrum with candidates has a top-ranked one.
        assert set(loaded["spectrum_id"]) == set(raw["spectrum_id"])
        rank_one = raw[raw["candidate_rank"] == "1"].set_index("spectrum_id")["prediction"]
        assert loaded.set_index("spectrum_id")["prediction"].equals(rank_one.loc[loaded["spectrum_id"]])

    def test_a_better_lower_rank_is_not_used(self, raw, loaded):
        candidates = raw[raw["scan"] == RANK_TWO_RIGHT_SCAN].set_index("candidate_rank")["prediction"]
        assert candidates["2"] == "HEQAAAHAADGYAR"
        kept = loaded.loc[_scan(loaded["spectrum_id"]) == RANK_TWO_RIGHT_SCAN, "prediction"]
        assert kept.tolist() == [candidates["1"]] == ["HEQAAAHAADYQR"]

    def test_spectra_without_candidates_are_absent(self, loaded):
        assert not set(ABSENT_SCANS) & set(_scan(loaded["spectrum_id"]))

    def test_column_types(self, loaded):
        assert list(loaded.columns) == ["spectrum_id", "prediction", "score", "candidate_rank", "AA_post_score"]
        assert loaded["spectrum_id"].map(type).eq(str).all()
        assert loaded["prediction"].map(type).eq(str).all()
        assert loaded["score"].dtype == np.float64
        assert loaded["score"].between(0, 1).all()
        assert loaded["AA_post_score"].map(lambda s: isinstance(s, list) and all(isinstance(x, float) for x in s)).all()

    def test_one_score_per_residue_and_one_for_a_modified_n_terminus(self, raw, loaded):
        written = raw[raw["candidate_rank"] == "1"].set_index("spectrum_id")["AA_post_score"].map(parse_score_string)
        n_term = loaded["prediction"].str.startswith("n[")
        assert n_term.any() and (~n_term).any()
        for spectrum_id, prediction, scores in zip(
            loaded["spectrum_id"], loaded["prediction"], loaded["AA_post_score"]
        ):
            residues = sum(char.isupper() for char in re.sub(r"\[[^\]]*\]", "", prediction))
            if prediction.startswith("n["):
                # The modified N-terminus takes the score of the residue it sits on.
                assert scores == [written[spectrum_id][0]] + written[spectrum_id]
                assert len(scores) == residues + 1
            else:
                assert scores == written[spectrum_id]
                assert len(scores) == residues

    def test_reads_a_file_object(self, loaded):
        from_buffer = load_input_file(io.BytesIO(FRAGNOVO_RESULTS.read_bytes()), TOOL)
        pd.testing.assert_frame_equal(from_buffer, loaded)

    def test_reads_the_native_output_format(self, raw, loaded, tmp_path):
        native = tmp_path / "run.denovo.tsv"
        raw[NATIVE_COLUMNS].to_csv(native, sep="\t", index=False)
        pd.testing.assert_frame_equal(load_input_file(native, TOOL), loaded)

    def test_another_file_is_rejected(self, tmp_path):
        psm = tmp_path / "psm.tsv"
        psm.write_text("Spectrum\tPeptide\tHyperscore\nrun.00001.00001.2\tPEPTIDE\t30.1\n", encoding="utf-8")
        with pytest.raises(ValueError, match="FragNovo column"):
            load_input_file(psm, TOOL)

    def test_code_in_aa_post_score_is_rejected_not_run(self, raw, tmp_path):
        marker = tmp_path / "pwned"
        tampered = raw.drop(columns="scan")
        tampered.loc[0, "AA_post_score"] = f"__import__('pathlib').Path('{marker.as_posix()}').touch()"
        path = tmp_path / "run.denovo.tsv"
        tampered.to_csv(path, sep="\t", index=False)
        with pytest.raises(ValueError):
            load_input_file(path, TOOL)
        assert not marker.exists()

    @pytest.mark.parametrize("cell", [np.nan, "", "  "])
    def test_missing_aa_post_score_is_left_missing(self, cell):
        assert np.isnan(_fragnovo_position_scores("PEPTIDE", cell))

    def test_scores_that_do_not_line_up_are_left_for_the_parser_to_count(self):
        assert _fragnovo_position_scores("n[42.0106]PEPTIDE", "0.5,0.6") == [0.5, 0.6]
        assert _fragnovo_position_scores("n[42.0106]PEP", "0.5,0.6,0.7") == [0.5, 0.5, 0.6, 0.7]


class TestParseSettings:
    @pytest.mark.parametrize(
        "prediction, proforma",
        [
            ("AHQRPC[57.0215]FR", "AHQRPC[UNIMOD:4]FR"),
            ("VHTGM[15.9949]PEVVK", "VHTGM[UNIMOD:35]PEVVK"),
            ("ETGYVN[0.9840]SVK", "ETGYVN[UNIMOD:7]SVK"),
            ("STSGDTHLGGDDFDQ[0.9840]R", "STSGDTHLGGDDFDQ[UNIMOD:7]R"),
            ("n[42.0106]MVVEVSK", "[UNIMOD:1]-MVVEVSK"),
            ("n[43.0058]MTFVTGC[57.0215]K", "[UNIMOD:5]-MTFVTGC[UNIMOD:4]K"),
            ("n[-17.0265]QHLDNVR", "[UNIMOD:385]-QHLDNVR"),
            # Carbamylation plus ammonia loss, as the ground truth writes it: one token from fine-tuned FragNovo,
            # or the two N-terminal modifications stacked.
            ("n[25.9803]QHLDNVR", "[Formula:H-2C1O1]-QHLDNVR"),
            ("n[25.9803]C[57.0215]MSNFALGR", "[Formula:H-2C1O1]-C[UNIMOD:4]MSNFALGR"),
            ("n[43.0058]n[-17.0265]QHLDNVR", "[Formula:H-2C1O1]-QHLDNVR"),
            ("n[-17.0265]n[43.0058]QHLDNVR", "[Formula:H-2C1O1]-QHLDNVR"),
        ],
    )
    def test_modifications_become_the_ground_truth_proforma(self, parser, prediction, proforma):
        assert parser.format_sequence(prediction) == proforma
        assert parse_peptidoform_or_none(proforma) is not None

    @pytest.mark.parametrize("results", [FRAGNOVO_RESULTS, FRAGNOVO_TL_RESULTS], ids=["built-in", "fine-tuned"])
    def test_every_modification_in_the_fixture_is_mapped(self, parser, results):
        predictions = pd.read_csv(results, sep="\t", dtype=str, keep_default_na=False)["prediction"]
        converted = predictions.map(parser.format_sequence)
        assert not converted.str.contains(r"n\[|\[-?\d", regex=True).any()
        assert converted.map(parse_peptidoform_or_none).notna().all()

    def test_upload_info(self):
        builder = ParseSettingsBuilder(parse_settings_dir=MODULE_SETTINGS_DIRS[MODULE_ID], module_id=MODULE_ID)
        assert TOOL in builder.INPUT_FORMATS
        info = builder.get_upload_info(TOOL)
        assert info["datapoint_file"] == "<run>.denovo.tsv"
        assert info["params_file"] == "fragpipe.workflow"
        assert "FragNovo" in info["datapoint_file_description"]
        # FragPipe 25.0 runs FragNovo correctly only on mzML when MSFragger is off: the text must say that
        # the module's MGF has to be converted and which spectrum ids are accepted.
        assert "mzML" in info["datapoint_file_description"]
        assert "controllerType=0 controllerNumber=1 scan=N" in info["datapoint_file_description"]
        assert "index=N" in info["datapoint_file_description"]
        assert "fragpipe.workflow" in info["params_file_description"]

    @pytest.mark.parametrize(
        "spectrum_id,expected",
        [
            ("controllerType=0 controllerNumber=1 scan=0", 0),
            ("controllerType=0 controllerNumber=1 scan=778773", 778773),
            ("index=0", 0),
            ("index=12345", 12345),
        ],
    )
    def test_title_and_msconvert_index_ids_give_the_scan_number(self, parser, spectrum_id, expected):
        # In the module MGF the scan number of every title equals the 0-based spectrum position, so the
        # msconvert "index=N" id of a converted mzML identifies the same ground-truth spectrum.
        assert parser.extract_scan_id(spectrum_id) == expected

    def test_spectrum_ids_join_the_ground_truth(self, standard, ground_truth, loaded):
        assert pd.api.types.is_integer_dtype(standard["spectrum_id"])
        assert sorted(standard["spectrum_id"]) == sorted(ground_truth["spectrum_id"])
        predicted = standard.dropna(subset="peptidoform")
        assert sorted(predicted["spectrum_id"]) == sorted(_scan(loaded["spectrum_id"]))

    def test_modified_predictions_get_the_ground_truth_proforma(self, standard):
        rows = standard.set_index("spectrum_id")
        for scan, proforma in EXACT_SCANS.items():
            assert rows.loc[scan, "proforma"] == proforma
            assert rows.loc[scan, "peptidoform"] == rows.loc[scan, "peptidoform_ground_truth"]

    def test_scores_line_up_with_the_scored_positions(self, standard, parser):
        predicted = standard.dropna(subset="peptidoform")
        expected = predicted["peptidoform"].map(parser.get_length_peptidoform_with_nterm)
        assert predicted["aa_scores"].map(len).equals(expected)

    def test_ptm_flags(self, standard):
        rows = standard.set_index("spectrum_id")
        assert rows.loc[22, "N-term Acetylation (denovo)"] and rows.loc[22, "N-term Acetylation"]
        assert rows.loc[389, "N-term Carbamylation (denovo)"] and rows.loc[389, "N-term Carbamylation"]
        assert rows.loc[275, "N-term Ammonia-loss (denovo)"] and rows.loc[275, "N-term Ammonia-loss"]
        assert rows.loc[83, "M-Oxidation (denovo)"] and rows.loc[83, "M-Oxidation"]
        assert rows.loc[400, "N-Deamidation (denovo)"] and rows.loc[400, "N-Deamidation"]
        assert rows.loc[766, "Q-Deamidation (denovo)"] and rows.loc[766, "Q-Deamidation"]


class TestScoring:
    @pytest.mark.parametrize("scan", sorted(EXACT_SCANS))
    def test_correct_predictions_are_exact_matches(self, scored, scan):
        assert scored.loc[scan, "match_type"] == "exact"
        assert scored.loc[scan, "aa_exact_dn"].all()

    def test_isoleucine_for_leucine_is_a_mass_match(self, scored):
        # Rank 1 SSQM[15.9949]QALR against SSQM[UNIMOD:35]QAIR.
        assert scored.loc[3, "match_type"] == "mass"
        assert scored.loc[3, "match_type_il"] == "exact"

    def test_spectra_without_a_prediction_are_mismatches(self, scored):
        for scan in ABSENT_SCANS:
            assert scored.loc[scan, "match_type"] == "mismatch"

    def test_the_top_ranked_candidate_is_scored(self, scored):
        assert scored.loc[RANK_TWO_RIGHT_SCAN, "match_type"] != "exact"


class TestFineTunedFragNovo:
    """Fine-tuned FragNovo's n[25.9803] predictions are read, not dropped as unparsable and counted as missing."""

    @pytest.fixture
    def tl_standard(self, tmp_path, monkeypatch, parser):
        _use_ground_truth(GROUND_TRUTH_SUBSET_TL, tmp_path, monkeypatch)
        return parser.convert_to_standard_format(load_input_file(FRAGNOVO_TL_RESULTS, TOOL))

    def test_top_ranked_predictions_get_the_ground_truth_proforma(self, tl_standard):
        rows = tl_standard.set_index("spectrum_id")
        assert sorted(rows.index) == sorted(TL_EXACT_SCANS)
        for scan, proforma in TL_EXACT_SCANS.items():
            assert rows.loc[scan, "proforma"] == proforma
            assert rows.loc[scan, "peptidoform"] == rows.loc[scan, "peptidoform_ground_truth"]

    def test_scores_line_up_with_the_scored_positions(self, tl_standard, parser):
        predicted = tl_standard.dropna(subset="peptidoform")
        assert len(predicted) == len(TL_EXACT_SCANS)
        expected = predicted["peptidoform"].map(parser.get_length_peptidoform_with_nterm)
        assert predicted["aa_scores"].map(len).equals(expected)

    def test_scored_as_exact_matches(self, tl_standard, no_species_download):
        scored = DenovoScores().generate_intermediate(tl_standard).set_index("spectrum_id")
        for scan in TL_EXACT_SCANS:
            assert scored.loc[scan, "match_type"] == "exact"
            assert scored.loc[scan, "aa_exact_dn"].all()


def test_benchmarking_end_to_end(monkeypatch, ground_truth, no_species_download):
    monkeypatch.setattr(GithubProteobotRepo, "clone_repo", lambda *a, **k: None)
    module = DDAHCDDeNovoModule(token=None)
    user_input = dict(vars(module.load_params_file([WORKFLOW], TOOL)))

    intermediate, all_datapoints, input_df = module.benchmarking(
        FRAGNOVO_RESULTS, TOOL, user_input, all_datapoints=pd.DataFrame()
    )

    assert len(intermediate) == len(ground_truth)
    assert len(input_df) == intermediate["peptidoform"].notna().sum()
    datapoint = all_datapoints.iloc[-1]
    assert datapoint["software_name"] == TOOL
    assert datapoint["software_version"] == "25.0"

    results = datapoint["results"]
    predicted = intermediate.dropna(subset="peptidoform")
    n_exact = int((predicted["match_type"] == "exact").sum())
    n_mass = int(predicted["match_type"].isin(["exact", "mass"]).sum())
    assert results["peptide"]["exact"]["precision"] == pytest.approx(n_exact / len(predicted))
    assert results["peptide"]["exact"]["recall"] == pytest.approx(n_exact / len(intermediate))
    assert results["peptide"]["mass"]["precision"] == pytest.approx(n_mass / len(predicted))
    assert results["peptide"]["mass"]["coverage"] == pytest.approx(len(predicted) / len(intermediate))
    assert datapoint["precision_peptide"] == results["peptide"]["mass"]["precision"]
    assert 0 < results["aa"]["exact"]["precision"] <= results["aa"]["mass"]["precision"] <= 1

    ptm = results["in_depth"]["PTM"]
    for label in (
        "M-Oxidation",
        "Q-Deamidation",
        "N-Deamidation",
        "N-term Acetylation",
        "N-term Carbamylation",
        "N-term Ammonia-loss",
    ):
        assert ptm[label]["correct_dn"] >= 2, label


def test_plot_colour_and_marker():
    assert SOFTWARE_COLORS[TOOL] not in {color for tool, color in SOFTWARE_COLORS.items() if tool != TOOL}
    assert SOFTWARE_MARKERS[TOOL] not in {marker for tool, marker in SOFTWARE_MARKERS.items() if tool != TOOL}
