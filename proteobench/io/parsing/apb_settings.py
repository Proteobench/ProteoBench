"""Connect ProteoBench upload labels to APB module and vendor names."""

from functools import cache
from pathlib import Path

import toml
from apb2.api import get_rules
from apb_proteobench.api import load_packaged_module

QUANT_MODULES = {
    "quant_lfq_DDA_ion_QExactive": "dda_qexactive",
    "quant_lfq_DDA_ion_Astral": "dda_astral",
    "quant_lfq_DDA_peptidoform": "dda_peptidoform",
    "quant_lfq_DIA_ion_AIF": "dia_aif",
    "quant_lfq_DIA_ion_Astral": "dia_astral",
    "quant_lfq_DIA_ion_diaPASEF": "dia_diapasef",
    "quant_lfq_DIA_ion_lowinput": "dia_singlecell",
    "quant_lfq_DIA_ion_ZenoTOF": "dia_zenotof",
    "quant_lfq_DIA_ion_plasma": "dia_plasma",
    "quant_lfq_DIA_ion_Astral_lowinput": "dia_astral_lowinput",
    "quant_lfq_DIA_ion_timsTOF_lowinput": "dia_timstof_lowinput",
}

ENTRAPMENT_MODULE = "entrapment_DIA_ion_Astral"
ENTRAPMENT_CURVES = {
    "DIA-NN": "var.library_q_value",
    "Spectronaut": "var.library_q_value",
    "AlphaDIA": "layers.q_value",
    "Custom": "layers.q_value",
}

_RESULT_SOFTWARE = {"Custom": "pb_custom", "WOMBAT": "WOMBAT-P", "FragPipe (DIA-NN quant)": "DIA-NN"}


def result_software(tool: str) -> str:
    """
    Return the APB result producer for an upload label.

    Parameters
    ----------
    tool : str
        Software label selected in the upload form.

    Returns
    -------
    str
        Producer whose result columns APB2 should match.
    """
    return _RESULT_SOFTWARE.get(tool, tool)


def parameter_software(tool: str) -> str:
    """
    Return the producer of the search parameters for an upload label.

    Parameters
    ----------
    tool : str
        Software label selected in the upload form.

    Returns
    -------
    str
        Search engine whose file grammar APB2 should read.
    """
    return "FragPipe" if tool == "FragPipe (DIA-NN quant)" else result_software(tool)


@cache
def settings_files() -> dict:
    """
    Read the module-specific tool metadata shared by the upload UI and recommendations.

    Returns
    -------
    dict
        Module settings keyed by module identifier and upload label.
    """
    return toml.load(Path(__file__).parent / "io_parse_settings" / "parse_settings_files.toml")


@cache
def upload_formats(module_id: str) -> tuple[str, ...]:
    """
    Keep the configured tool order and only advertise rules for the module's acquisition and level.

    Parameters
    ----------
    module_id : str
        ProteoBench identifier such as ``quant_lfq_DDA_ion_QExactive``.

    Returns
    -------
    tuple of str
        Available upload labels in the configured order.
    """
    configured = settings_files().get(module_id, {})
    if module_id == ENTRAPMENT_MODULE:
        return tuple(tool for tool in configured if tool in ENTRAPMENT_CURVES)
    if module_id not in QUANT_MODULES:
        return tuple(configured)
    name = QUANT_MODULES[module_id]
    category = name.split("_", 1)[0].upper()
    level = load_packaged_module(name).settings.general.level
    supported = {rule.software_name for rule in get_rules(category, level=level)}
    return tuple(tool for tool in configured if result_software(tool) in supported)
