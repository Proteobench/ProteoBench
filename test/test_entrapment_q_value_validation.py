"""Regression tests for validating entrapment q-values before scoring."""

import numpy as np
import pandas as pd
import pytest

from proteobench.exceptions import ParseError
from proteobench.score.entrapmentscores import EntrapmentScores


def _mapped_precursors(q_values):
    return pd.DataFrame(
        {
            "Peptide": ["PEPTIDEK", "PEPTIDER"],
            "Sequence": ["PEPTIDEK", "PEPTIDER"],
            "Charge": [2, 2],
            "Target or Entrapment": ["target", "entrapment"],
            "peptide_pair_index": [1, 1],
            "Q-Value": q_values,
        }
    )


@pytest.mark.parametrize(
    "invalid_q",
    [-0.01, 1.2, np.inf, -np.inf, np.nan, pd.NA, "0.01", True, 0.1j],
)
def test_invalid_q_value_is_rejected_at_scoring_entry_points(invalid_q):
    df = _mapped_precursors([0.001, invalid_q])
    scores = EntrapmentScores()

    with pytest.raises(ParseError, match=r"Q-Value.*\[0, 1\]"):
        scores.generate_intermediate(df)
    with pytest.raises(ParseError, match=r"Q-Value.*\[0, 1\]"):
        scores.calculate_reported_fdr(df)
    with pytest.raises(ParseError, match=r"Q-Value.*\[0, 1\]"):
        scores.calculate_fdp_at_fdr_thresholds(df)


def test_malformed_duplicate_is_rejected_before_it_can_be_removed():
    df = _mapped_precursors([0.001, 0.01])
    duplicate = df.iloc[[0]].assign(**{"Q-Value": 1.2})

    with pytest.raises(ParseError, match="Q-Value"):
        EntrapmentScores().generate_intermediate(pd.concat([df, duplicate]))


@pytest.mark.parametrize("dtype", ["float64", "Float64", "Int64", "object"])
def test_valid_q_values_keep_existing_metrics(dtype):
    df = _mapped_precursors(pd.Series([0, 1], dtype=dtype))
    df["Unselected Q"] = [np.inf, np.nan]
    original = df.copy(deep=True)
    scores = EntrapmentScores()

    intermediate = scores.generate_intermediate(df)
    metrics = scores.calculate_metrics(intermediate)

    assert intermediate["Score"].tolist() == [1, 2]
    assert metrics["reported_fdr_parsed_from_input"] == 1
    assert metrics["paired_FDP"] == 0.5
    assert metrics["fdp_curve"][1.0]["nr_id_features"] == 2
    pd.testing.assert_frame_equal(df, original)


def test_reported_fdr_validates_the_selected_score_column():
    df = pd.DataFrame({"Q-Value": [np.inf], "Peptide q-value": [0.01]})
    assert EntrapmentScores.calculate_reported_fdr(df, "Peptide q-value") == 0.01

    df["Peptide q-value"] = pd.Series([None], dtype="Float64")
    with pytest.raises(ParseError, match="Peptide q-value"):
        EntrapmentScores.calculate_reported_fdr(df, "Peptide q-value")


def test_reported_fdr_reports_missing_or_empty_score_column():
    with pytest.raises(ParseError, match="Q-Value"):
        EntrapmentScores.calculate_reported_fdr(pd.DataFrame({"other": [0.01]}))
    with pytest.raises(ParseError, match="Q-Value"):
        EntrapmentScores.calculate_reported_fdr(pd.DataFrame({"Q-Value": []}))
