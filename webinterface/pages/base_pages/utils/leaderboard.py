"""
Leaderboard utilities for aggregating submitter statistics across all modules.

Discovers data repositories via the module registry and reads submitter
identity from the stored JSON datapoints.
"""

import json
import logging
import os
import tempfile

import pandas as pd
import streamlit as st

logger = logging.getLogger(__name__)


def _read_submitters_from_repo(clone_dir: str) -> list[dict]:
    """Read submitter identity from all JSON files in a cloned repo directory."""
    records = []
    if not os.path.isdir(clone_dir):
        return records
    for fname in os.listdir(clone_dir):
        if not fname.endswith(".json") or fname == "results.json":
            continue
        fpath = os.path.join(clone_dir, fname)
        try:
            with open(fpath, "r") as f:
                data = json.load(f)
            sid = data.get("submitter_id", "")
            if sid:
                records.append(
                    {
                        "submitter_id": sid,
                        "submitter_name": data.get("submitter_name", sid),
                        "submitter_provider": data.get("submitter_provider", ""),
                    }
                )
        except (OSError, json.JSONDecodeError, AttributeError) as e:
            logger.warning(f"Leaderboard: skipping unreadable datapoint {fpath}: {e}")
    return records


@st.cache_data(ttl=3600, show_spinner="Loading leaderboard data...")
def get_leaderboard_data() -> pd.DataFrame:
    """
    Aggregate submitter statistics from all module data repositories.

    Discovers repos from the module registry, clones each, and counts
    submissions per submitter.

    Returns
    -------
    pd.DataFrame
        DataFrame with columns: submitter_id, submitter_name,
        submitter_provider, submissions — sorted descending.

    Raises
    ------
    RuntimeError
        If none of the results repositories could be cloned.
    """
    from pages.utils.module_registry import get_all_data_repo_urls
    from proteobench.github.gh import GithubProteobotRepo

    from proteobench.github.apb import targets, integration_token

    configured = targets()
    repos = (
        {entry["repository"]: entry["base"] for entry in configured.values()}
        if configured
        else {"Proteobench/" + url.split("/")[-1].removesuffix(".git"): None for url in get_all_data_repo_urls()}
    )
    all_records = []
    failed = []

    # A fresh directory per refresh: GithubProteobotRepo reuses existing clones without
    # pulling, so a persistent directory would serve stale data forever.
    with tempfile.TemporaryDirectory(prefix="pb_leaderboard_") as tmp_dir:
        for repo_name, branch in repos.items():
            clone_dir = os.path.join(tmp_dir, repo_name.replace("/", "_"))
            try:
                gh = GithubProteobotRepo(
                    token=integration_token() if configured else st.secrets.get("gh", {}).get("token_read"),
                    clone_dir=clone_dir,
                    proteobench_repo_name=repo_name,
                    proteobot_repo_name=repo_name,
                    branch=branch,
                )
                gh.clone_repo()
            except Exception as e:
                logger.warning(f"Leaderboard: could not clone {repo_name}, its submissions are not counted: {e}")
                failed.append(repo_name)
                continue
            all_records.extend(_read_submitters_from_repo(clone_dir))

    # Raising (not returning empty) keeps st.cache_data from caching the outage for an hour.
    if repos and len(failed) == len(repos):
        raise RuntimeError(f"Leaderboard: could not clone any results repository ({', '.join(failed)})")

    if not all_records:
        return pd.DataFrame(columns=["submitter_id", "submitter_name", "submitter_provider", "submissions"])

    df = pd.DataFrame(all_records)
    leaderboard = (
        df.groupby("submitter_id")
        .agg(
            submitter_name=("submitter_name", "first"),
            submitter_provider=("submitter_provider", "first"),
            submissions=("submitter_id", "count"),
        )
        .sort_values("submissions", ascending=False)
        .reset_index()
    )

    return leaderboard
