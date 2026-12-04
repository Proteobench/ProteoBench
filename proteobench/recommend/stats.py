"""Small statistics helpers shared by the recommender and the post-hoc analysis tab."""

import re

import numpy as np
import pandas as pd
from scipy import stats as _scipy_stats

MIN_SPEARMAN_OBS = 5

# Preferred "main" metric per module family, first match wins.
_MAIN_METRIC_PREFERENCE = (
    "median_abs_epsilon_global",
    "median_abs_epsilon",
    "peptide_mass_auc",  # de novo: peptide-level, mass-based AUC (see recommend._add_denovo_auc)
    "precision_peptide",
    "recall_peptide",
)
_LOWER_IS_BETTER_HINTS = ("epsilon", "cv", "error")


def parse_version_key(v: str) -> tuple:
    """
    Return a sortable tuple from a version string.

    Tries semver (``1.2.3[-suffix]``) first, then falls back to extracting
    any sequence of integers (e.g. ``"v2b4"`` -> ``(2, 4)``).

    Parameters
    ----------
    v : str
        Version string.

    Returns
    -------
    tuple
        Tuple of ints usable as a sort key.
    """
    s = str(v).strip()
    m = re.match(r"^v?(\d+)(?:\.(\d+))?(?:\.(\d+))?", s)
    if m:
        return tuple(int(x) if x else 0 for x in m.groups())
    nums = re.findall(r"\d+", s)
    return tuple(int(n) for n in nums) if nums else (0,)


def compute_spearman(df: pd.DataFrame, param_cols: list, metric_cols: list) -> tuple:
    """
    Compute Spearman correlations for every parameter x metric pair.

    Cells with fewer than ``MIN_SPEARMAN_OBS`` paired observations stay NaN.

    Parameters
    ----------
    df : pd.DataFrame
        Datapoints.
    param_cols : list
        Parameter columns (coerced to numeric).
    metric_cols : list
        Metric columns (coerced to numeric).

    Returns
    -------
    tuple
        ``(corr, pval, nobs)`` DataFrames indexed ``param_cols`` x ``metric_cols``.
    """
    corr = pd.DataFrame(np.nan, index=param_cols, columns=metric_cols, dtype=float)
    pval = pd.DataFrame(np.nan, index=param_cols, columns=metric_cols, dtype=float)
    nobs = pd.DataFrame(0, index=param_cols, columns=metric_cols, dtype=int)

    for metric in metric_cols:
        y = pd.to_numeric(df[metric], errors="coerce")
        for param in param_cols:
            x = pd.to_numeric(df[param], errors="coerce")
            mask = x.notna() & y.notna()
            n = int(mask.sum())
            if n < MIN_SPEARMAN_OBS:
                continue
            r, p = _scipy_stats.spearmanr(x[mask].values, y[mask].values)
            corr.loc[param, metric] = float(r)
            pval.loc[param, metric] = float(p)
            nobs.loc[param, metric] = n

    return corr, pval, nobs


def lower_is_better(metric: str) -> bool:
    """
    Tell whether a lower value of ``metric`` is better, from its name.

    Parameters
    ----------
    metric : str
        Metric column name.

    Returns
    -------
    bool
        True for error-like metrics (epsilon, CV, error), False otherwise.
    """
    name = metric.lower()
    return any(h in name for h in _LOWER_IS_BETTER_HINTS)


def main_metric(df: pd.DataFrame) -> str | None:
    """
    Pick the module's headline metric from the datapoint columns.

    Parameters
    ----------
    df : pd.DataFrame
        Datapoints (flattened, e.g. after ``filter_data_point``).

    Returns
    -------
    str or None
        Column name, or None when no known metric is present.
    """
    for col in _MAIN_METRIC_PREFERENCE:
        if col in df.columns and pd.to_numeric(df[col], errors="coerce").notna().any():
            return col
    return None
