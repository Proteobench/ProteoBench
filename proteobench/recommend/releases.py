"""Look up the latest released version of each tool from its public release feed."""

import os
import pathlib
import re
from concurrent.futures import ThreadPoolExecutor

import requests
import toml

from proteobench.recommend.stats import parse_version_key

TOOL_METADATA = pathlib.Path(__file__).parent.parent / "io" / "parsing" / "io_parse_settings" / "tool_metadata.toml"
_TIMEOUT = 5
# "DIA-NN-2.7.0-Academia.msi" -> "2.7.0", "DIA-NN.1_9_2.Setup.exe" -> "1_9_2"; dates like 2024-10-31 do not match.
_ASSET_VERSION_RE = re.compile(r"(?<![\d._])(\d+(?:[._]\d+){1,3})(?![\d_])")
_STABLE_RE = re.compile(r"^\d+(\.\d+)*$")  # PyPI: drops 1.0a1, 1.0rc2, 1.0.dev3
_PRERELEASE_RE = re.compile(r"preview|beta|alpha|rc\d", re.IGNORECASE)


def _fetch_versions(source: str, token: str | None) -> list:
    """
    Fetch all stable release versions from one release source.

    Parameters
    ----------
    source : str
        ``github:owner/repo`` (release tags), ``github-assets:owner/repo`` (versions in the file names
        of recent releases, for tools that attach new binaries to an old release) or ``pypi:package``.
    token : str or None
        GitHub token.

    Returns
    -------
    list of str
        Version strings, possibly unsorted and with duplicates; empty for an unknown source kind.
    """
    kind, _, target = source.partition(":")
    if kind == "pypi":
        r = requests.get(f"https://pypi.org/pypi/{target}/json", timeout=_TIMEOUT)
        r.raise_for_status()
        return [v for v in r.json()["releases"] if _STABLE_RE.match(v)]
    if kind not in ("github", "github-assets"):
        return []
    headers = {"Authorization": f"token {token}"} if token else {}
    r = requests.get(f"https://api.github.com/repos/{target}/releases?per_page=100", headers=headers, timeout=_TIMEOUT)
    r.raise_for_status()
    releases = [rel for rel in r.json() if not rel.get("prerelease") and not rel.get("draft")]
    names = [rel["tag_name"] for rel in releases]
    if kind == "github-assets":
        names += [a["name"] for rel in releases for a in rel.get("assets", [])]
    return [
        m.replace("_", ".")
        for name in names
        if not _PRERELEASE_RE.search(name)
        for m in _ASSET_VERSION_RE.findall(name)
    ]


def fetch_release_versions(tools=None, token: str | None = None) -> dict:
    """
    Fetch every stable released version of each tool that has a release source.

    Network or parsing failures are swallowed: that tool is simply left out.

    Parameters
    ----------
    tools : iterable of str, optional
        Restrict the lookup to these software names. Defaults to all configured tools.
    token : str, optional
        GitHub token, to avoid the low anonymous rate limit. Falls back to ``GITHUB_TOKEN``.

    Returns
    -------
    dict
        Mapping of software name to its versions, oldest first, one string per distinct version.
    """
    token = token or os.environ.get("GITHUB_TOKEN")
    sources = toml.load(TOOL_METADATA).get("release_source", {})
    wanted = sources if tools is None else {t: sources[t] for t in tools if t in sources}
    with ThreadPoolExecutor(max_workers=10) as pool:  # one request per tool, in parallel
        futures = {tool: pool.submit(_fetch_versions, source, token) for tool, source in wanted.items()}
    out = {}
    for tool, future in futures.items():
        try:
            versions = future.result()
        except (requests.RequestException, ValueError, KeyError, TypeError):
            continue
        unique = {parse_version_key(v): v for v in versions}
        if unique:
            out[tool] = [unique[k] for k in sorted(unique)]
    return out
