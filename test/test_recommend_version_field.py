"""The recommender names the tool version in version suggestions, so agents need not parse the text."""

import pandas as pd

import proteobench.recommend as rec


def test_version_field(monkeypatch):
    # Module labels and archived flags come from the web app's page files; not needed here.
    monkeypatch.setattr(rec, "_page_variables", lambda: {})
    df = pd.DataFrame(
        [
            {"software_name": "DIA-NN", "software_version": "1.9.2", "median_abs_epsilon_global": 0.2},
            {"software_name": "AlphaDIA", "software_version": "1.10.0", "median_abs_epsilon_global": 0.2},
        ]
    )
    other = pd.DataFrame([{"software_name": "AlphaDIA", "software_version": "1.12.0"}])
    recs = rec.recommend(
        df,
        "quant_lfq_DIA_ion_Astral",
        all_modules={"quant_lfq_DIA_ion_Astral": df, "quant_lfq_DIA_ion_AIF": other},
        release_versions={"DIA-NN": ["1.9.2", "2.0.2", "v2.3.2"]},
    )
    by_kind = {(r["kind"], r["tool"], r["version"]) for r in recs if r["kind"] in {"new_release", "new_version"}}
    assert ("new_release", "DIA-NN", "2.0.2") in by_kind
    assert ("new_release", "DIA-NN", "2.3.2") in by_kind
    assert ("new_version", "AlphaDIA", "1.12.0") in by_kind
    assert all("version" in r for r in recs)
