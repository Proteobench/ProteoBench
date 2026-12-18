"""
InstaNovo parameter parsing.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

from proteobench.io.params import ProteoBenchParameters


PARAMS_JSON = Path(__file__).resolve().parent / "json" / "denovo" / "denovo_DDA_HCD.json"

# An ensemble run lists its checkpoints in the base model's place, joined by this, the first
# model first. Refinement stages still follow after "; ".
ENSEMBLE_SEPARATOR = " + "


def _load_yaml(file_path: Any) -> dict[str, Any]:
    if hasattr(file_path, "read"):
        contents = file_path.read()
        if hasattr(file_path, "seek"):
            file_path.seek(0)
        if isinstance(contents, bytes):
            contents = contents.decode("utf-8")
        loaded = yaml.safe_load(contents)
    elif isinstance(file_path, (str, os.PathLike)) and Path(file_path).is_file():
        with open(file_path, encoding="utf-8") as f:
            loaded = yaml.safe_load(f)
    else:
        loaded = yaml.safe_load(file_path)

    if not isinstance(loaded, dict):
        raise ValueError("InstaNovo parameter file must be a YAML mapping.")
    return loaded


def _get_first(config: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = config.get(key)
        if value is not None:
            return value
    return None


def _set_if_present(params: ProteoBenchParameters, attr: str, value: Any) -> None:
    if value is not None:
        setattr(params, attr, value)


def _ensemble_members(config: dict[str, Any]) -> list[str]:
    """
    Read the further checkpoints that predict together with ``instanovo_model``.

    From v1.3.0, ``ensemble_models`` lists them. Each one decodes every spectrum and the answer
    most of them give wins. An empty list, or no key, means ``instanovo_model`` predicted alone.

    Parameters
    ----------
    config : dict[str, Any]
        The InstaNovo inference config.

    Returns
    -------
    list[str]
        The further checkpoints, in config order, empty for a single model.
    """
    members = config.get("ensemble_models")
    if members is None:
        return []
    if isinstance(members, str):
        members = [members]
    return [str(member).strip() for member in members if member is not None and str(member).strip()]


def _extract_precursor_mass_tolerance(config: dict[str, Any]) -> Any:
    """Read the precursor mass tolerance, keeping its unit where the key implies one.

    InstaNovo spells this differently across config generations:

    * ``precursor_mass_tol`` -- older configs, documented in ppm but unit-less in the value
    * ``filter_precursor_ppm`` -- the inference-config key from v1.2.2 onwards

    The submission form asks for the unit ("Precursor mass tolerance (including unit ppm,
    PPM or Da)"), so when the key itself names ppm the unit is carried into the value. The
    unit-less keys are returned unchanged so previously parsed values keep their form.
    """
    tolerance = _get_first(config, "precursor_mass_tol", "precursor_mass_tolerance")
    if tolerance is not None:
        return tolerance

    ppm = _get_first(config, "filter_precursor_ppm")
    return f"{ppm} ppm" if ppm is not None else None


def extract_params(file_path: str) -> ProteoBenchParameters:
    """
    Extract parameters from the config file.

    Parameters
    ----------
    file_path : str
        The path to the InstaNovo config file.

    Returns
    -------
    ProteoBenchParameters
        The extracted parameters as a ProteoBenchParameters object.
    """
    params = ProteoBenchParameters(filename=PARAMS_JSON)
    file = _load_yaml(file_path)

    params.software_name = "InstaNovo"
    params.software_version = str(_get_first(file, "software_version", "instanovo_version") or "1.2.2")

    instanovo_model = _get_first(file, "instanovo_model", "model_path", "model")
    ensemble = _ensemble_members(file)
    if instanovo_model and ensemble:
        instanovo_model = ENSEMBLE_SEPARATOR.join([str(instanovo_model), *ensemble])
    instanovo_plus_model = _get_first(file, "instanovo_plus_model")
    if instanovo_model and instanovo_plus_model and file.get("refine", file.get("with_refinement", False)):
        params.checkpoint = f"{instanovo_model}; {instanovo_plus_model}"
    else:
        _set_if_present(params, "checkpoint", instanovo_model or instanovo_plus_model)

    n_beams = _get_first(file, "num_beams", "n_beams")
    _set_if_present(params, "n_beams", n_beams)
    _set_if_present(params, "n_peaks", _get_first(file, "n_peaks"))
    _set_if_present(params, "precursor_mass_tolerance", _extract_precursor_mass_tolerance(file))
    _set_if_present(params, "min_peptide_length", _get_first(file, "min_peptide_len", "min_length"))
    _set_if_present(params, "max_peptide_length", _get_first(file, "max_length"))
    _set_if_present(params, "min_mz", _get_first(file, "min_mz"))
    _set_if_present(params, "max_mz", _get_first(file, "max_mz"))
    _set_if_present(params, "min_intensity", _get_first(file, "min_intensity"))
    _set_if_present(params, "max_precursor_charge", _get_first(file, "max_charge"))
    _set_if_present(params, "remove_precursor_tol", _get_first(file, "remove_precursor_tol"))

    isotope_error_range = _get_first(file, "isotope_error_range")
    if isotope_error_range is not None:
        params.isotope_error_range = str(isotope_error_range)

    # Only `residues` names the model's tokens. `residue_remapping` was previously used as a
    # fallback, but its keys are the *input* spellings that get rewritten ("M(ox)",
    # "(+42.01)") rather than vocabulary entries, so a config carrying only the remapping --
    # which is every v1.2.2-era inference config -- reported a token list the model does not
    # have. Leaving the field unset is better than describing the wrong vocabulary.
    residues = file.get("residues")
    if isinstance(residues, dict):
        params.tokens = "; ".join(list(residues.keys()))

    # InstaNovo+ can run on its own (`instanovo diffusion predict`), where the reverse
    # diffusion process starts from a uniform sample and no transformer beam search happens
    # at all. Such a config names only the InstaNovo+ checkpoint. Checked before the beam
    # branches because a diffusion run's config may still carry `num_beams` at its default,
    # which would otherwise be reported as a beam search the run never performed.
    diffusion_only = bool(file.get("diffusion_only")) or (instanovo_plus_model is not None and instanovo_model is None)

    if diffusion_only:
        params.decoding_strategy = "diffusion sampling"
    elif file.get("use_knapsack"):
        params.decoding_strategy = "knapsack beam search"
    elif n_beams == 1:
        params.decoding_strategy = "greedy search"
    elif n_beams is not None:
        params.decoding_strategy = "beam search"
    elif file.get("decoding") == "greedy":
        params.decoding_strategy = "greedy search"
    elif file.get("decoding") == "beam":
        params.decoding_strategy = "beam search"

    # InstaNovo+ refining the transformer's predictions is a step applied after decoding, so it
    # counts as postprocessing. InstaNovo+ run on its own is the decoder itself, not a step on
    # top of another one, so a diffusion-only run reports no postprocessing even though its
    # config may carry the refinement keys at their defaults.
    refined = bool(instanovo_model) and bool(file.get("refine", file.get("with_refinement", False)))
    params.postprocessing_performed = refined and not diffusion_only
    if params.postprocessing_performed:
        refiner = f"InstaNovo+ ({instanovo_plus_model})" if instanovo_plus_model else "InstaNovo+"
        params.postprocessing_description = f"{refiner} refinement of the InstaNovo transformer predictions"

    params.fill_none()
    return params
