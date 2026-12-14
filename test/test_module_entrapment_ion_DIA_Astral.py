import os
import tomllib

import pandas as pd
import pytest

from proteobench.io.parsing.parse_ion import load_input_file
from proteobench.io.parsing.parse_settings import ParseSettingsBuilder
from proteobench.modules.entrapment.entrapment_base_module import EntrapmentModule
from proteobench.score.entrapmentscores import EntrapmentScores

TESTDATA_DIR = os.path.join(os.path.dirname(__file__), "data/entrapment")
TESTDATA_FILE = os.path.join(TESTDATA_DIR, "entrapment_test_subset.parquet")
PARSE_SETTINGS_DIR = os.path.abspath(
    os.path.join(
        os.path.dirname(__file__),
        "..",
        "proteobench",
        "io",
        "parsing",
        "io_parse_settings",
        "entrapment",
        "DIA",
        "ion",
        "Astral",
    )
)

# Full mapping file, as configured for the module (no local subset fixture is kept
# around; matching against the full mapping is equivalent for this fixture's peptides).
with open(os.path.join(PARSE_SETTINGS_DIR, "module_settings.toml"), "rb") as f:
    MAPPING_FILE = tomllib.load(f)["general"]["mapping_file"]

# Ground truth baked into the fixture: a 100-row DIA-NN report subset built so that
# the target/entrapment composition, and the pairing of entrapments to their real
# target counterpart, are known exactly. See testfolder/aaaaah.ipynb for how it was
# generated from a full DIA-NN report and the ProteoBench entrapment mapping file.
# Pairing is per precursor: same peptide_pair_index (modification-specific) and same charge.
N_TARGETS_UNPAIRED = 85  # targets with no identified entrapment counterpart
N_ENTRAP_NO_PAIR = 5  # entrapments whose paired target peptide is not identified at all
N_ENTRAP_OTHER_CHARGE = 1  # entrapments whose paired target is identified only at another charge
N_ENTRAP_LOWER = 2  # entrapments whose paired target has a lower (better) score, i.e. the target wins
N_ENTRAP_HIGHER = 2  # entrapments whose paired target has a higher (worse) score, i.e. the entrapment wins
N_TARGETS_PAIRED = N_ENTRAP_OTHER_CHARGE + N_ENTRAP_LOWER + N_ENTRAP_HIGHER  # paired targets included alongside

NR_TARGETS = N_TARGETS_UNPAIRED + N_TARGETS_PAIRED
NR_ENTRAPMENTS = N_ENTRAP_NO_PAIR + N_ENTRAP_OTHER_CHARGE + N_ENTRAP_LOWER + N_ENTRAP_HIGHER


def _build_intermediate() -> pd.DataFrame:
    """Run the fixture through the real entrapment parsing/mapping/scoring pipeline."""
    input_df = load_input_file(TESTDATA_FILE, "DIA-NN")

    parse_settings = ParseSettingsBuilder(
        parse_settings_dir=PARSE_SETTINGS_DIR, module_id="entrapment_DIA_ion_Astral"
    ).build_parser("DIA-NN")
    standard_format = parse_settings.convert_to_standard_format(input_df)

    # Bypass EntrapmentModule.__init__ (GitHub clone, remote mapping-file download)
    # and point at the small local mapping fixture instead.
    module = EntrapmentModule.__new__(EntrapmentModule)
    module.mapping_file = MAPPING_FILE
    mapped_df = module._apply_mapping(standard_format)

    return EntrapmentScores().generate_intermediate(mapped_df)


class TestEntrapmentFDPCalculation:
    @pytest.fixture(autouse=True)
    def _init(self):
        self.intermediate = _build_intermediate()
        self.scores = EntrapmentScores()

    def test_target_and_entrapment_counts_match_fixture_design(self):
        counts = self.intermediate["Target or Entrapment"].value_counts()
        assert counts["target"] == NR_TARGETS
        assert counts["entrapment"] == NR_ENTRAPMENTS

    def test_combined_fdp_matches_expected_upper_bound(self):
        combined_fdp = self.scores.calculate_upper_bound_combined_fdp(self.intermediate)
        expected = (NR_ENTRAPMENTS * 2) / (NR_TARGETS + NR_ENTRAPMENTS)
        assert combined_fdp == pytest.approx(expected)
        assert combined_fdp == pytest.approx(0.2)

    def test_lower_bound_fdp_matches_expected_value(self):
        lower_fdp = self.scores.calculate_lower_bound_fdp(self.intermediate)
        expected = NR_ENTRAPMENTS / (NR_TARGETS + NR_ENTRAPMENTS)
        assert lower_fdp == pytest.approx(expected)
        assert lower_fdp == pytest.approx(0.1)

    def test_paired_fdp_matches_independently_computed_value(self):
        paired_fdp = self.scores.calculate_paired_fdp(self.intermediate)

        # Independent re-derivation of the paired FDP (Wen et al. 2025, eq. 2), written
        # separately from EntrapmentScores._paired_fdp_from_merged so this is a genuine
        # correctness check rather than calling the same implementation twice. Like
        # FDRBench's precursor mode, each entrapment precursor is looked up against the
        # target precursor with the same pair index and the same charge.
        target_rank = {
            (row.peptide_pair_index, row.Charge): row.Score
            for row in self.intermediate[self.intermediate["Target or Entrapment"] == "target"].itertuples()
        }
        nr_e_s_t = 0
        nr_e_t_s = 0
        for row in self.intermediate[self.intermediate["Target or Entrapment"] == "entrapment"].itertuples():
            partner_rank = target_rank.get((row.peptide_pair_index, row.Charge))
            if partner_rank is None:
                nr_e_s_t += 1
            elif row.Score < partner_rank:
                # Lower rank is better: the entrapment out-competed its paired target.
                nr_e_t_s += 1

        # These two counts are guaranteed by how the fixture was constructed. The
        # entrapment whose target is identified only at another charge has no paired
        # precursor, so it counts towards nr_e_s_t, not nr_e_t_s.
        assert nr_e_s_t == N_ENTRAP_NO_PAIR + N_ENTRAP_OTHER_CHARGE
        assert nr_e_t_s == N_ENTRAP_HIGHER

        expected = (NR_ENTRAPMENTS + nr_e_s_t + 2 * nr_e_t_s) / (NR_TARGETS + NR_ENTRAPMENTS)
        assert paired_fdp == pytest.approx(expected)
        assert paired_fdp == pytest.approx(0.20)


class TestPairedFDPPrecursorPairing:
    """Small synthetic cases for the precursor-level pairing in the paired FDP."""

    @staticmethod
    def _frame(rows):
        return pd.DataFrame(rows, columns=["Target or Entrapment", "Score", "peptide_pair_index", "Charge"])

    def test_target_at_other_charge_is_not_a_partner(self):
        # Target identified only at z=2, entrapment only at z=3: the entrapment has no
        # identified paired precursor. (1 entrapment + 1 unpaired) / 2 precursors.
        df = self._frame([("target", 1, 1, 2), ("entrapment", 2, 1, 3)])
        assert EntrapmentScores._paired_fdp_from_merged(df) == pytest.approx(1.0)

    def test_each_charge_state_is_paired_separately(self):
        # z=2: entrapment (rank 1) beats its target (rank 3); z=3: entrapment (rank 4)
        # has no target. (2 entrapments + 1 unpaired + 2 * 1 entrapment win) / 3 precursors.
        df = self._frame([("entrapment", 1, 1, 2), ("target", 3, 1, 2), ("entrapment", 4, 1, 3)])
        assert EntrapmentScores._paired_fdp_from_merged(df) == pytest.approx(5 / 3)
