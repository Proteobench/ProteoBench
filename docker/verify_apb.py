"""Verify the installed direct Git dependencies against the integration pins."""

import json
import re
import sys
import tomllib
from importlib.metadata import distribution
from pathlib import Path

if __name__ == "__main__":
    revision = sys.argv[1]
    if not re.fullmatch("[0-9a-f]{40}", revision) or not distribution("proteobench").version.endswith("g" + revision):
        raise SystemExit("Wrong ProteoBench source revision")
    project = tomllib.loads(Path("pyproject.toml").read_text())["project"]
    pins = dict(dep.split(" @ git+", 1) for dep in project["dependencies"] if " @ git+" in dep)
    if set(pins) != {"apb2", "apb-catalog", "apb-fasta", "apb-proteobench"}:
        raise SystemExit("Incomplete set of APB Git pins")
    revisions = {"proteobench": revision}
    for package, pin in pins.items():
        url, commit = pin.rsplit("@", 1)
        origin = json.loads(distribution(package).read_text("direct_url.json"))
        if (
            not re.fullmatch("[0-9a-f]{40}", commit)
            or origin["vcs_info"]["commit_id"] != commit
            or origin["url"] != url
        ):
            raise SystemExit(f"Wrong source revision for {package}")
        revisions[package] = commit
    print(json.dumps(revisions, sort_keys=True))
