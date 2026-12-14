"""Store verified originals independently of generated scores and reports."""

import hashlib
import json
import os
import re
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from apb2.api import sidecar_path, write_parsed_levels


def _digest(stream):
    """
    Compute a checksum over the bytes in a file.

    Parameters
    ----------
    stream : BinaryIO
        Stream positioned at the beginning of an original input.

    Returns
    -------
    str
        Hexadecimal SHA-256 checksum.
    """
    return hashlib.file_digest(stream, "sha256").hexdigest()


def _input_name(name):
    """
    Require a single safe filename component.

    Parameters
    ----------
    name : str
        Original upload name.

    Returns
    -------
    str
        Validated original name.
    """
    if name in {"", ".", ".."} or Path(name).name != name or "\\" in name or "\0" in name:
        raise ValueError("Unsafe submission filename.")
    return name


def stage_inputs(directory: Path, primary, secondary, parameters) -> list:
    """
    Snapshot paths or Streamlit uploads with their original names before scoring.

    Parameters
    ----------
    directory : Path
        Private working directory for this submission.
    primary : object
        Main result file.
    secondary : object
        Optional second result file.
    parameters : sequence
        Ordered search parameter files.

    Returns
    -------
    list
        File roles, ordered paths and checksums.
    """
    sources = [("primary", primary)]
    if secondary is not None:
        sources.append(("secondary", secondary))
    sources.extend(("parameter", file) for file in parameters)
    files = []
    for index, (role, source) in enumerate(sources):
        uploaded = hasattr(source, "getbuffer")
        name = _input_name(source.name if uploaded else Path(source).name)
        path = directory / "inputs" / str(index) / name
        path.parent.mkdir(parents=True)
        if uploaded:
            path.write_bytes(source.getbuffer())
        else:
            with Path(source).open("rb") as original, path.open("wb") as dest:
                copyfileobj(original, dest)
        with path.open("rb") as stream:
            files.append({"role": role, "name": name, "sha256": _digest(stream)})
    return files


def _members(files):
    """
    Validate file roles and enumerate their unique archive paths.

    Parameters
    ----------
    files : list
        Ordered original file descriptions.

    Yields
    ------
    tuple
        Archive path and corresponding file description.
    """
    roles = [item["role"] for item in files]
    count = 2 if roles[1:2] == ["secondary"] else 1
    if roles[:count] != ["primary", "secondary"][:count] or any(role != "parameter" for role in roles[count:]):
        raise ValueError("Missing or out-of-order original submission files.")
    for index, item in enumerate(files):
        yield f"inputs/{index}/{_input_name(item['name'])}", item


def input_paths(directory: Path, files: list):
    """
    Recover primary, optional companion and ordered search parameters.

    Parameters
    ----------
    directory : Path
        Staging directory.
    files : list
        Retained file descriptions.

    Returns
    -------
    tuple
        Input paths for the parser.
    """
    paths = [(directory / member, item["role"]) for member, item in _members(files)]
    secondary = next((path for path, role in paths if role == "secondary"), None)
    return paths[0][0], secondary, tuple(path for path, role in paths if role == "parameter")


def read_metadata(archive: Path) -> dict:
    """
    Discover a submission using only its retained metadata.

    Parameters
    ----------
    archive : Path
        Original upload archive.

    Returns
    -------
    dict
        Submission context independent of all generated outputs.
    """
    with ZipFile(archive) as stored:
        metadata = json.loads(stored.read("submission.json"))
    key = metadata["intermediate_hash"]
    if not re.fullmatch("[0-9a-f]{40}", key) or archive.parent.name != key or not metadata["id"]:
        raise ValueError("Archive does not match the retained submission identity.")
    return metadata


def restore_inputs(archive: Path, directory: Path, files: list):
    """
    Extract only declared original inputs and verify each file.

    Parameters
    ----------
    archive : Path
        Original upload archive.
    directory : Path
        Empty working directory.
    files : list
        Retained file descriptions.
    """
    with ZipFile(archive) as stored:
        for member, item in _members(files):
            path = directory / member
            path.parent.mkdir(parents=True)
            with stored.open(member) as source, path.open("xb") as dest:
                copyfileobj(source, dest)
            with path.open("rb") as stream:
                if _digest(stream) != item["sha256"]:
                    raise ValueError(f"Corrupt original file: {member}")


def store_submission(root, directory, metadata, intermediate, result, replace=False):
    """
    Atomically install a complete checked archive before any GitHub write.

    Parameters
    ----------
    root : Path
        Dedicated submission store.
    directory : Path
        Staged original files.
    metadata : dict
        Reviewed submission context.
    intermediate : pandas.DataFrame
        Fresh CSV data.
    result : object
        Scored APB result.
    replace : bool, optional
        Regenerate a retained submission.
    """
    key = metadata["intermediate_hash"]
    folder = root / key
    archive = folder / f"{key}_data.zip"
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder) as staging:
        temp = Path(staging)
        h5ad = temp / "scored.h5ad"
        write_parsed_levels(result.parsed, h5ad)
        csv = temp / "result_performance.csv"
        intermediate.to_csv(csv, index=False)
        candidate = temp / "submission.zip"
        with ZipFile(candidate, "w", compression=ZIP_DEFLATED) as stored:
            stored.writestr("submission.json", json.dumps(metadata, allow_nan=False))
            for member, _ in _members(metadata["files"]):
                stored.write(directory / member, member)
            for path in (h5ad, sidecar_path(h5ad), csv):
                stored.write(path, path.name)
        with ZipFile(candidate) as stored:
            if stored.testzip() is not None:
                raise ValueError("Submission archive verification failed.")
            for member, item in _members(metadata["files"]):
                with stored.open(member) as source:
                    if _digest(source) != item["sha256"]:
                        raise ValueError(f"Original input verification failed: {member}")
        if replace:
            os.replace(candidate, archive)
        else:
            # A concurrent upload cannot overwrite the first user's data.
            os.link(candidate, archive)


def check_originals(root: Path, directory: Path, context: dict) -> None:
    """
    Detect retained result files even when a scoring change altered the legacy SHA-1.

    Parameters
    ----------
    root : Path
        Submission store with hash-named folders.
    directory : Path
        Staged imports.
    context : dict
        Incoming module and original file checksums.

    Raises
    ------
    ValueError
        A different stored identity already owns the same original results.
    """
    expected = [entry["sha256"] for entry in context["files"] if entry["role"] != "parameter"]
    sizes = [
        (directory / name).stat().st_size for name, item in _members(context["files"]) if item["role"] != "parameter"
    ]
    for archive in root.glob("*/*_data.zip"):
        key = archive.parent.name
        if key == context["intermediate_hash"] or not re.fullmatch("[0-9a-f]{40}", key):
            continue
        with ZipFile(archive) as stored:
            if "submission.json" in stored.namelist():
                saved = json.loads(stored.read("submission.json"))
                if saved["module"] != context["module"]:
                    continue
                found = [item["sha256"] for item in saved["files"] if item["role"] != "parameter"]
            else:
                # Historical archives store the results at the ZIP root. Avoid
                # decompressing unrelated datasets and never inspect their output.
                originals = sorted(
                    (item for item in stored.infolist() if re.fullmatch(r"input_file(_secondary)?\..+", item.filename)),
                    key=lambda item: item.filename,
                )
                if [item.file_size for item in originals] != sizes:
                    continue
                found = []
                for item in originals:
                    with stored.open(item) as original:
                        found.append(_digest(original))
            if expected == found:
                raise ValueError(f"Original results already retained under {key}. Rescore that submission.")
