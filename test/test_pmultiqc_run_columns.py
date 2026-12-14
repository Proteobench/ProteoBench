"""
Tests for tagging per-run intensity columns before handing intermediate data to pMultiQC
(``_tag_run_columns_for_pmultiqc`` in ``webinterface/pages/base_pages/tabs/tab3_view_single_result.py``).

pMultiQC only recognises run columns containing ``_Condition_`` or ``abundance_``. Modules whose
raw file names lack ``_Condition_`` (Plasma, low input) crashed pMultiQC, so the web interface
prefixes the run columns with ``abundance_``. It locates them positionally: the pivoted
``Raw file`` columns sit between ``log2_A_vs_B`` and ``nr_observed`` in the intermediate.
The contract test below guards that ordering in ``QuantScoresHYE``.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from proteobench.score.quantscoresHYE import QuantScoresHYE

# Plasma-like raw file names: no "_Condition_" substring.
RUNS_A = ["A9_G_DIA_nLC_tTOF_R1", "A9_G_DIA_nLC_tTOF_R2", "A9_G_DIA_nLC_tTOF_R3"]
RUNS_B = ["B9_G_DIA_nLC_tTOF_R1", "B9_G_DIA_nLC_tTOF_R2", "B9_G_DIA_nLC_tTOF_R3"]
RUNS = RUNS_A + RUNS_B
SPECIES_EXPECTED_RATIO = {
    "HUMAN": {"A_vs_B": 1.0, "color": "green"},
    "YEAST": {"A_vs_B": 1 / 3, "color": "red"},
    "ECOLI": {"A_vs_B": 2.0, "color": "blue"},
}


def _plasma_like_intermediate(n_per_species: int = 20) -> pd.DataFrame:
    """Build an intermediate with the real scoring code from synthetic long-format input."""
    rng = np.random.default_rng(0)
    rows = []
    for species, info in SPECIES_EXPECTED_RATIO.items():
        for i in range(n_per_species):
            precursor = f"PEPTIDE{species}{i}/{2 + i % 3}"
            base = rng.uniform(1e5, 1e7)
            for run in RUNS:
                factor = info["A_vs_B"] if run in RUNS_A else 1.0
                rows.append(
                    {
                        "Raw file": run,
                        "precursor ion": precursor,
                        "Intensity": base * factor * rng.uniform(0.9, 1.1),
                        **{s: s == species for s in SPECIES_EXPECTED_RATIO},
                    }
                )
    filtered_df = pd.DataFrame(rows)
    # generate_intermediate checks that every run also appears as a column of the input.
    for run in RUNS:
        filtered_df[run] = np.nan
    scores = QuantScoresHYE("precursor ion", SPECIES_EXPECTED_RATIO, {s: s for s in SPECIES_EXPECTED_RATIO})
    return scores.generate_intermediate(filtered_df, {"A": RUNS_A, "B": RUNS_B})


def test_run_columns_sit_between_log2_A_vs_B_and_nr_observed():
    """Contract relied on by the pMultiQC tagging: if this fails, update ``_tag_run_columns_for_pmultiqc``."""
    cols = list(_plasma_like_intermediate().columns)
    between = cols[cols.index("log2_A_vs_B") + 1 : cols.index("nr_observed")]
    assert sorted(between) == sorted(RUNS)


# --- Helper tests (need streamlit to import the web tab module) ---


@pytest.fixture(scope="module")
def tag():
    pytest.importorskip("streamlit")
    web_dir = Path(__file__).resolve().parent.parent / "webinterface"
    if str(web_dir) not in sys.path:
        sys.path.insert(0, str(web_dir))
    from pages.base_pages.tabs.tab3_view_single_result import _tag_run_columns_for_pmultiqc

    return _tag_run_columns_for_pmultiqc


def test_tags_exactly_the_run_columns(tag):
    tagged = tag(_plasma_like_intermediate())
    assert sorted(c for c in tagged.columns if c.startswith("abundance_")) == sorted(f"abundance_{r}" for r in RUNS)


def test_leaves_condition_named_runs_alone(tag):
    df = _plasma_like_intermediate().rename(
        columns={r: f"LFQ_Orbitrap_DDA_Condition_A_Sample_Alpha_0{i}" for i, r in enumerate(RUNS_A)}
    )
    assert tag(df) is df


def test_unchanged_when_anchor_columns_missing(tag):
    df = _plasma_like_intermediate().drop(columns=["nr_observed"])
    assert tag(df) is df


@pytest.mark.skipif(shutil.which("multiqc") is None, reason="multiqc/pmultiqc not installed")
def test_pmultiqc_report_builds_for_plasma_like_data(tag, tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    tag(_plasma_like_intermediate()).to_csv(data / "result_performance.csv", index=False)
    ret = subprocess.run(
        ["multiqc", "--proteobench-plugin", str(data), "-o", str(tmp_path), "-f", "--clean-up"],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert ret.returncode == 0, ret.stderr
    assert (tmp_path / "multiqc_report.html").exists()


@pytest.mark.parametrize(
    "design",
    [
        "dda_qexactive",
        "dda_astral",
        "dia_aif",
        "dia_astral",
        "dia_diapasef",
        "dia_singlecell",
        "dia_zenotof",
        "dia_plasma",
        "dia_astral_lowinput",
        "dia_timstof_lowinput",
    ],
)
def test_apb_run_columns(tag, quant_fasta_dir, tmp_path, design):
    """Feed the actual APB wide table to the same helper used for public CSVs."""
    from apb_proteobench.api import load_packaged_module

    from proteobench.io.parsing.apb_settings import QUANT_MODULES
    from proteobench.modules.quant.apb_workflow import analyze_quant_upload, quant_datapoint

    module_id = next(key for key, name in QUANT_MODULES.items() if name == design)
    samples = load_packaged_module(design).settings.samples
    runs = [sample.raw_file for sample in samples]
    custom = pd.DataFrame(
        {
            "Sequence": ["GVFRRDTHK", "GVIFYESHGK", "LLNVINTQETALNDLK"],
            "Proteins": ["sp|P10001|AAA_HUMAN", "tr|P10002|BBB_YEAST", "sp|P10005|EEE_ECOLI"],
            "Charge": [2, 2, 3],
        }
    )
    custom["Modified sequence"] = custom["Sequence"]
    for i, run in enumerate(runs):
        custom[run] = [100 + i, 200 + i, 300 + i]
    if design == "dia_singlecell":
        custom = custom.iloc[:2]
    source = tmp_path / "custom.tsv"
    custom.to_csv(source, sep="\t", index=False)
    result = analyze_quant_upload(source, module_id, "Custom")
    (layer,) = result.layers.values()
    wide = layer.analysis.diagnostics.legacy
    expected_species = {"HUMAN", "YEAST"} if design == "dia_singlecell" else {"HUMAN", "YEAST", "ECOLI"}
    assert set(wide.species) == expected_species
    depth = 12 if design in {"dia_plasma", "dia_astral_lowinput", "dia_timstof_lowinput"} else 6
    assert len(runs) == depth
    tagged = tag(wide)
    assert all((run in tagged if "_Condition_" in run else f"abundance_{run}" in tagged) for run in runs)
    point = quant_datapoint(result, "Custom", {}, 6)
    assert set(point.results) == {str(i) for i in range(1, depth + 1)}
    assert point.nr_feature == point.results["6"]["nr_feature"]
    if design == "dia_plasma":
        assert point.nr_quantified_spike_ins == point.results["6"]["nr_quantified_changed"]
