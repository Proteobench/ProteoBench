"""Isolated APB integration destinations and idempotent result pull requests."""

import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from github import Auth, Github, UnknownObjectException

from proteobench.io.parsing.apb_settings import ENTRAPMENT_MODULE, QUANT_MODULES


def targets() -> dict:
    """
    Read the test-only destination map shared by previews, submissions and leaderboards.

    Returns
    -------
    dict
        One dedicated repository, base branch and dataset URL per enabled module.
    """
    path = os.getenv("PROTEOBENCH_APB_TARGETS")
    if not path:
        return {}
    entries = json.loads(Path(path).read_text())
    seen = set()
    if not entries:
        raise ValueError("No APB test destinations configured.")
    for module, entry in entries.items():
        repo = entry["repository"]
        owner, _, name = repo.partition("/")
        url = urlsplit(entry["datasets"])
        if (
            module not in {*QUANT_MODULES, ENTRAPMENT_MODULE}
            or owner.lower() in {"proteobench", "proteobot"}
            or not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repo)
            or "test" not in re.split(r"[-_.]", name.lower())
            or repo.lower() in seen
            or not entry["base"]
            or url.scheme != "https"
            or not url.hostname
            or url.hostname.rstrip(".").endswith(("cubimed.rub.de", "proteobench.org"))
            or url.username is not None
            or url.query
            or url.fragment
        ):
            raise ValueError(f"Unsafe or duplicate APB test destination for {module}.")
        seen.add(repo.lower())
    return entries


def destination(module_id: str) -> dict:
    """
    Require a configured test repository for this module.

    Parameters
    ----------
    module_id : str
        ProteoBench module identifier.

    Returns
    -------
    dict
        Validated test destination.
    """
    entry = targets().get(module_id)
    if not entry:
        raise ValueError(f"No APB test destination for {module_id}.")
    return entry


def integration_token() -> str:
    """
    Require a separate token for test repositories.

    Returns
    -------
    str
        Token provided by the integration deployment.
    """
    token = os.getenv("PROTEOBENCH_APB_TOKEN")
    if not token:
        raise ValueError("Missing PROTEOBENCH_APB_TOKEN.")
    return token


def publish_point(point: dict, target: dict, replace: bool = False) -> str:
    """
    Submit one fresh result to a dedicated test repository.

    Parameters
    ----------
    point : dict
        Validated point whose inputs and outputs are already archived.
    target : dict
        Validated module destination.
    replace : bool, optional
        Update the same hash after rescoring retained inputs.

    Returns
    -------
    str
        Verified URL of the new or already pending result pull request.
    """
    repo_name = target["repository"]
    base = target["base"]
    key = point["intermediate_hash"]
    path = f"{key}.json"
    body = json.dumps(point, indent=2, sort_keys=True, allow_nan=False) + "\n"
    content = body.encode()
    blob = hashlib.sha1(f"blob {len(content)}\0".encode() + content).hexdigest()
    branch = f"apb/{key}" + (f"-{blob}" if replace else "")
    with Github(auth=Auth.Token(integration_token())) as client:
        repo = client.get_repo(repo_name)
        if repo.full_name.lower() != repo_name.lower() or repo.default_branch != base:
            raise ValueError("Unexpected APB repository or default branch.")
        commit = repo.get_branch(base).commit.sha
        # Use only Git tree entries for duplicate detection. Never read a previous point.
        previous = _blob_at(repo, commit, path)
        if previous and not replace:
            raise ValueError(f"Already submitted: {key}")
        if replace and previous is None:
            raise ValueError(f"Missing result to replace: {key}")
        if previous == blob:
            raise ValueError(f"Result already current: {key}")
        try:
            head = repo.get_branch(branch).commit.sha
        except UnknownObjectException:
            repo.create_git_ref(f"refs/heads/{branch}", commit)
            head = commit
        existing = _blob_at(repo, head, path)
        title = f"{'Rescore' if replace else 'Submit'} {point['id']}"
        if existing != blob:
            if existing != previous:
                raise ValueError(f"Conflicting submission already pending: {key}")
            if previous:
                repo.update_file(path, title, body, previous, branch=branch)
            else:
                repo.create_file(path, title, body, branch=branch)
        pending = repo.get_pulls(state="open", base=base, head=f"{repo.owner.login}:{branch}")
        pr = next(iter(pending), None)
        if pr is None:
            pr = repo.create_pull(title=title, body=point["submission_comments"], head=branch, base=base)
        if not re.fullmatch(rf"https://github\.com/{re.escape(repo_name)}/pull/[1-9]\d*", pr.html_url, flags=re.I):
            raise ValueError("GitHub did not confirm a results pull request.")
        return pr.html_url


def _blob_at(repo, commit, path):
    """
    Find a result by name without reading its contents.

    Parameters
    ----------
    repo : object
        Configured GitHub repository.
    commit : str
        Commit to inspect.
    path : str
        Result filename at the repository root.

    Returns
    -------
    str or None
        Git blob identifier if present.
    """
    tree = repo.get_git_tree(repo.get_git_commit(commit).tree.sha)
    if tree.truncated:
        raise ValueError("Cannot verify duplicate hashes against an incomplete Git tree.")
    return next((entry.sha for entry in tree.tree if entry.path == path), None)
