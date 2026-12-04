"""
Command-line entry point: ``python -m proteobench.recommend``.

Prints suggestions for what to submit next, as plain text or JSON (``--json``) for agents.
"""

import argparse
import contextlib
import json
import sys
import warnings

import pandas as pd

from proteobench.modules.constants import MODULE_SETTINGS_DIRS
from proteobench.recommend import (
    archived_module_ids,
    module_label,
    pick_diverse,
    recommend,
    shuffle,
    supported_tools,
)
from proteobench.recommend.releases import fetch_release_versions
from proteobench.utils.server_io import MODULE_CLASSES

HOW_TO_SUBMIT = (
    "Run the suggested workflow on the module's raw files (see the module documentation). Submitting cannot "
    "be automated: a person uploads the results on the module's page in the ProteoBench web app "
    "(https://proteobench.cubimed.rub.de/), in the 'Upload New Results' tab and then the 'Submit New Results' tab."
)


def _load_all() -> dict:
    """
    Load the public datapoints of every registered, non-archived module.

    Returns
    -------
    dict
        ``{module_id: datapoints}``.
    """
    data = {}
    for cls in MODULE_CLASSES.values():
        # No settings dir = unfinished stub (its constructor raises); archived = no new submissions.
        if cls.module_id not in MODULE_SETTINGS_DIRS or cls.module_id in archived_module_ids():
            continue
        try:
            module = cls(token=None)
            datapoints = module.obtain_all_data_points()
            # Flatten the per-threshold metrics where the module supports it (entrapment does not).
            if hasattr(module, "filter_data_point"):
                # De novo's filter is still a stub that returns None: keep the raw datapoints then.
                filtered = module.filter_data_point(datapoints)
                datapoints = filtered if isinstance(filtered, pd.DataFrame) else datapoints
            data[module.module_id] = datapoints
        except Exception as e:  # one broken results repo should not stop the rest
            print(f"warning: could not load {cls.module_id}: {e}", file=sys.stderr)
    return data


def main(argv=None) -> None:
    """
    Run the CLI.

    Parameters
    ----------
    argv : list of str, optional
        Arguments, defaults to ``sys.argv[1:]``.
    """
    parser = argparse.ArgumentParser(description="Suggest which ProteoBench submissions would help most next.")
    parser.add_argument("--module", action="append", help="Module id (repeatable). Default: all modules.")
    parser.add_argument(
        "--n", type=int, default=10, help="Number of suggestions, picked for variety (0 = all, shuffled)."
    )
    parser.add_argument("--seed", type=int, default=None, help="Seed for the suggestion order.")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of text.")
    parser.add_argument("--no-releases", action="store_true", help="Do not look up tool releases.")
    args = parser.parse_args(argv)
    warnings.simplefilter("ignore")

    with contextlib.redirect_stdout(sys.stderr):  # the GitHub loader prints clone progress
        data = _load_all()
    modules = args.module or list(data)
    tools = {t for m in modules for t in supported_tools(m)}
    releases = {} if args.no_releases else fetch_release_versions(tools)

    recs = []
    for module_id in modules:
        recs += recommend(data.get(module_id), module_id, all_modules=data, release_versions=releases)
    # A varied selection (spread over modules, tools and kinds); --n 0 lists everything, shuffled.
    recs = pick_diverse(recs, args.n, seed=args.seed) if args.n else shuffle(recs, args.seed)

    recs = [{**r, "module_label": module_label(r["module_id"])} for r in recs]
    if args.json:
        print(json.dumps({"how_to_submit": HOW_TO_SUBMIT, "recommendations": recs}, indent=2))
    else:
        for r in recs:
            print(f"- [{r['module_label']}] {r['text']}")


if __name__ == "__main__":
    main()
