"""Functionality to parse Maxqunt mqpar.xml parameter files."""

from __future__ import annotations

import collections
import logging
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pandas as pd

from proteobench.io.params import ProteoBenchParameters, format_modification, load_modification_dict

logger = logging.getLogger()

MODIFICATION_DICT = load_modification_dict("Quant/lfq/DDA/ion/QExactive/parse_settings_maxquant.toml")
# Residue of modifications that MaxQuant names without a ``(residues)`` suffix
DEFAULT_RESIDUE = {"Disulfide": "C", "Cysteinyl": "C", "Cysteinyl + Carbamidomethyl": "C"}


def _homogenize_mod(mod_str: str, modification_dict: dict | None = None) -> str:
    """Convert MaxQuant modification format to ProForma-like notation.

    MaxQuant format: ``{modname} ({residues})``
    where residues can be single letters (``M``), multi-letter (``STY`` - one per letter),
    or terminal qualifiers (``N-term``, ``Protein N-term``, ``C-term``, ``Protein C-term``).
    The name is looked up as ``({mod_str})`` in the parse-settings ``modification_dict``,
    so it matches the name the result parser gives the same modification.

    Parameters
    ----------
    mod_str : str
        The MaxQuant modification, e.g. ``Oxidation (M)``.
    modification_dict : dict, optional
        Tag to name mapping. Defaults to the MaxQuant parse-settings mapping.

    Returns
    -------
    str
        The modification in ProForma-like notation, one entry per residue.

    Examples
    --------
    ``Carbamidomethyl (C)`` -> ``C[Carbamidomethyl]``
    ``Phospho (STY)`` -> ``S[Phospho], T[Phospho], Y[Phospho]``
    ``Acetyl (Protein N-term)`` -> ``Protein N-term[Acetyl]``
    """
    if modification_dict is None:
        modification_dict = MODIFICATION_DICT
    mod_str = mod_str.strip()
    known = modification_dict.get(f"({mod_str.lower()})")
    # Find the last parenthesized group as the residue specifier
    idx = mod_str.rfind("(")
    if idx == -1:
        name = known or mod_str
        residue = DEFAULT_RESIDUE.get(name)
        return f"{residue}[{name}]" if residue else name
    name = known or mod_str[:idx].strip()
    residues = mod_str[idx + 1 :].rstrip(")").strip()
    residues = re.sub(r"^Any ([NC]-term)", r"\1", residues)
    return format_modification(residues, name)


def _homogenize_mods(raw_mods: str, sep: str = ",", modification_dict: dict | None = None) -> str:
    """Parse and homogenize a separator-delimited modification string.

    Parameters
    ----------
    raw_mods : str
        Modifications in MaxQuant format, separated by ``sep``.
    sep : str, optional
        The separator between modifications.
    modification_dict : dict, optional
        Tag to name mapping, passed to :func:`_homogenize_mod`.

    Returns
    -------
    str
        The comma-separated modifications in ProForma-like notation.
    """
    if not raw_mods or not raw_mods.strip():
        return ""
    return ", ".join(_homogenize_mod(mod, modification_dict) for mod in raw_mods.split(sep) if mod.strip())


def extend_tuple(t, target_length: int):
    """
    Extend tuple with None values to match target length.

    Parameters
    ----------
    t : tuple
        The tuple to extend.
    target_length : int
        The target length of the tuple.

    Returns
    -------
    tuple
        The extended tuple.

    Raises
    ------
    TypeError
        If the input is not a tuple.
    ValueError
        If the tuple is longer than the target length.
    """
    if not isinstance(t, tuple):
        raise TypeError(f"Wrong type provided. Expected tuple, got {type(t)} : {t!r}")
    if len(t) > target_length:
        raise ValueError(f"Tuple is too long (got {len(t)}, expected {target_length}: {t!r}")
    return t + (None,) * (target_length - len(t))


def extend_tuples_with_none(list_of_tuples: list[tuple], target_length: int):
    """
    Extend the tuples in a list of tuples with None values to match target length.

    Parameters
    ----------
    list_of_tuples : list of tuple
        The list of tuples to extend.
    target_length : int
        The target length of the tuples.

    Returns
    -------
    list of tuple
        The list of extended tuples.
    """
    extended_tuples = []
    for tuple_ in list_of_tuples:
        # if len(tuple_) > target_length:
        #     raise ValueError(f"tuple is too long: {len(tuple_)}")
        extended_tuple = extend_tuple(tuple_, target_length)
        extended_tuples.append(extended_tuple)
    return extended_tuples


def add_record(data: dict, tag: str, record) -> dict:
    """
    Add tag and record to data dict.

    Parameters
    ----------
    data : dict
        The data dictionary to add the record to.
    tag : str
        The tag for the record.
    record : any
        The record to add.

    Returns
    -------
    dict
        The updated data dictionary.
    """
    if tag in data:
        if isinstance(data[tag], list):
            data[tag].append(record)
        else:
            data[tag] = [data[tag], record]
    else:
        data[tag] = record
    return data


def read_xml_record(element: ET.Element) -> dict:
    """
    Read entire record in a nested dict structure.

    Parameters
    ----------
    element : xml.etree.ElementTree.Element
        The XML element to read.

    Returns
    -------
    dict
        The nested dictionary structure of the XML element.
    """
    data = dict()
    if element.attrib:
        data.update(element.attrib)
    for child in element:
        if len(child) > 1 and child.tag:
            # if there is a list, process each element one by one
            # either nested or a plain text
            data[child.tag] = [
                add_record(
                    dict(),
                    tag=child.tag,
                    record=read_xml_record(child) if not (child.text and child.text.strip()) else child.text.strip(),
                )
                for child in child
            ]
        elif child.text and child.text.strip():
            data = add_record(data=data, tag=child.tag, record=child.text.strip())
        else:
            record = read_xml_record(child)
            data = add_record(data, child.tag, record)
    if not data:
        # empty strings and None are normalzied to None
        return None
    return data


def read_file(file: str) -> dict:
    """
    Read all entries in a MaxQuant xml file.

    Parameters
    ----------
    file : str
        The path to the XML file.

    Returns
    -------
    dict
        The parsed XML data as a dictionary.
    """
    tree: ET.ElementTree = ET.parse(file)
    root: ET.Element = tree.getroot()
    params: dict = read_xml_record(root)
    return params


def flatten_dict_of_dicts(d: dict, parent_key: str = "") -> dict:
    """
    Build tuples for nested dictionaries for use as `pandas.MultiIndex`.

    Parameters
    ----------
    d : dict
        Nested dictionary for which all keys are flattened to tuples.
    parent_key : str, optional
        Outer key (used for recursion), by default ''.

    Returns
    -------
    dict
        Flattened dictionary with tuple keys: {(outer_key, ..., inner_key) : value}.
    """
    items = []
    for k, v in d.items():
        new_key = parent_key + (k,) if parent_key else (k,)
        if isinstance(v, collections.abc.MutableMapping):
            items.extend(flatten_dict_of_dicts(v, parent_key=new_key))
        elif isinstance(v, list):
            for item in v:
                if isinstance(item, collections.abc.MutableMapping):
                    items.extend(flatten_dict_of_dicts(item, parent_key=new_key))
                elif isinstance(item, str):
                    items.append((new_key, item))
                else:
                    raise ValueError(f"Unknown item: {item:r}")
        else:
            items.append((new_key, v))
    return items


def build_Series_from_records(records, index_length=4):
    """
    Build a pandas Series from records.

    Parameters
    ----------
    records : dict
        The records to build the Series from.
    index_length : int, optional
        The length of the index, by default 4.

    Returns
    -------
    pandas.Series
        The pandas Series built from the records.
    """
    records = flatten_dict_of_dicts(records)
    idx = pd.MultiIndex.from_tuples((extend_tuple(k, index_length) for (k, _) in records))
    return pd.Series((v for (k, v) in records), index=idx)


def extract_params(
    fname, ms2frac="FTMS", json_file=os.path.join(os.path.dirname(__file__), "json/Quant/quant_lfq_DDA_ion.json")
) -> ProteoBenchParameters:
    """
    Extract parameters from a MaxQuant XML file.

    Parameters
    ----------
    fname : str
        The path to the XML file.
    ms2frac : str, optional
        The MS2 fragmentation method, by default "FTMS".

    Returns
    -------
    ProteoBenchParameters
        The extracted parameters.
    """
    params = ProteoBenchParameters(filename=json_file)

    record = read_file(fname)
    # select ms2 fragmentation method specified by parameter
    # MaxQuant does this to our knowledge based on the binary rawfile metadata
    record["msmsParamsArray"] = [d for d in record["msmsParamsArray"] if d["msmsParams"]["Name"] == ms2frac]
    record = build_Series_from_records(record, 4).sort_index()
    params.software_name = "MaxQuant"
    params.search_engine = "Andromeda"
    params.software_version = record.loc["maxQuantVersion"].squeeze()
    params.ident_fdr_psm = float(record.loc["peptideFdr"].squeeze())
    params.ident_fdr_peptide = None
    params.ident_fdr_protein = float(record.loc["proteinFdr"].squeeze())
    params.enable_match_between_runs = record.loc["matchBetweenRuns"].squeeze().lower() == "true"
    # ProteoBench scores evidence.txt "Intensity", which MaxLFQ normalization (lfqNormType / lfqSkipNorm)
    # never touches: that only changes the "LFQ intensity" columns of peptides.txt / proteinGroups.txt.
    params.abundance_normalization_ions = "No normalization"
    _precursor_mass_tolerance = record.loc[
        pd.IndexSlice["parameterGroups", "parameterGroup", "mainSearchTol", :]
    ].squeeze()
    _precursor_mass_tolerance = f"{_precursor_mass_tolerance} ppm"
    params.precursor_mass_tolerance = "[-" + _precursor_mass_tolerance + ", " + _precursor_mass_tolerance + "]"
    # ! differences between version >1.6 and <=1.5
    fragment_mass_tolerance = record.loc[pd.IndexSlice["msmsParamsArray", "msmsParams", "MatchTolerance", :]].squeeze()
    in_ppm = bool(record.loc[pd.IndexSlice["msmsParamsArray", "msmsParams", "MatchToleranceInPpm", :]].squeeze())
    if in_ppm:
        fragment_mass_tolerance = f"{fragment_mass_tolerance} ppm"
    fragment_mass_tolerance = f"[-{fragment_mass_tolerance}, {fragment_mass_tolerance}]"
    params.fragment_mass_tolerance = fragment_mass_tolerance
    params.enzyme = pd.Series(record.loc[("parameterGroups", "parameterGroup", "enzymes", "string")]).squeeze()
    semi_enzymatic = int(record.loc[("parameterGroups", "parameterGroup", "enzymeMode")].squeeze())

    # enzyme mode 0: Fully specific
    # enzyme mode 1: Semi specific free N terminus
    # enzyme mode 2: Semi specific free C terminus
    # enzyme mode 3: Semi specific
    # enzyme mode 4: Unspecific
    # enzyme mode 5: No digestion
    if semi_enzymatic == 0:
        params.semi_enzymatic = False
    else:
        params.semi_enzymatic = True

    params.allowed_miscleavages = int(
        record.loc[pd.IndexSlice["parameterGroups", "parameterGroup", "maxMissedCleavages", :]].squeeze()
    )
    try:
        params.min_peptide_length = int(record.loc["minPepLen"].squeeze())
    except KeyError:
        # Version 2.6 and above
        params.min_peptide_length = int(record.loc["minPeptideLength"].squeeze())
    # minPeptideLengthForUnspecificSearch (what is it?)
    params.max_peptide_length = None
    # fixed mods
    if params.software_version > "1.6.0.0":
        fixed_mods = record.loc[pd.IndexSlice["parameterGroups", "parameterGroup", "fixedModifications", :]].squeeze()
        if isinstance(fixed_mods, str):
            fixed_mods_raw = fixed_mods
        else:
            fixed_mods_raw = ",".join(fixed_mods)
    else:
        fixed_mods = record.loc[pd.IndexSlice["fixedModifications", :]].squeeze()
        if isinstance(fixed_mods, str):
            fixed_mods_raw = fixed_mods
        else:
            fixed_mods_raw = ",".join(fixed_mods)
    params.fixed_mods = _homogenize_mods(fixed_mods_raw)

    variable_mods = record.loc[pd.IndexSlice["parameterGroups", "parameterGroup", "variableModifications", :]].squeeze()
    if isinstance(variable_mods, str):
        variable_mods_raw = variable_mods
    else:
        variable_mods_raw = ",".join(variable_mods)
    params.variable_mods = _homogenize_mods(variable_mods_raw)
    params.max_mods = int(record.loc[("parameterGroups", "parameterGroup", "maxNmods")].squeeze())
    params.min_precursor_charge = None
    params.max_precursor_charge = int(
        record.loc[pd.IndexSlice["parameterGroups", "parameterGroup", "maxCharge", :]].squeeze()
    )

    params.fill_none()
    return params


# create a first version of json files to match
if __name__ == "__main__":
    import json
    from pprint import pprint

    for test_file in [
        "../../../test/params/mqpar_MQ1.6.3.3_MBR.xml",
        "../../../test/params/mqpar_MQ2.1.3.0_noMBR.xml",
        "../../../test/params/mqpar1.5.3.30_MBR.xml",
        "../../../test/params/mqpar_mq2.6.2.0_1mc_MBR.xml",
    ]:
        print(f"{test_file = }")
        record = read_file(test_file)
        (
            Path(test_file)
            .with_suffix(".json")
            .write_text(
                json.dumps(
                    record,
                    indent=4,
                )
            )
        )
        record = build_Series_from_records(record, 4)
        record = record.to_frame("run_identifier")
        record.to_csv(Path(test_file).with_suffix(".csv"))
        params = extract_params(test_file, ms2frac="FTMS")
        pprint(params.__dict__)
        test_file = Path(test_file)
        fname = Path(str(test_file.with_suffix(".json").with_name(test_file.stem + "_sel")) + ".json")

        with open(fname, "w") as f:
            json.dump(params.__dict__, f, indent=4)
