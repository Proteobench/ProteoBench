"""
Pandera schema for the quant standard format.

The standard format is the long table returned by
:meth:`~proteobench.io.parsing.parse_settings.ParseSettingsQuant.convert_to_standard_format`:
one row per precursor (or peptidoform) and run. Its columns fall into four groups:

* fixed columns, created or required by the converter for every tool;
* level-dependent columns (``Charge`` and ``precursor ion`` for ion-level modules,
  ``peptidoform`` for peptidoform-level modules);
* dynamic columns whose names come from the tool's TOML configuration: one boolean
  column per species (values of ``[species_mapper]``) and one boolean dummy column per
  run (cleaned keys of ``[condition_mapper]``);
* passthrough columns left over from the tool output, which are allowed but not checked.

Because the dynamic column names depend on the module and the tool, the schema is
built per parser rather than declared statically.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

import pandas as pd
import pandera.pandas as pa

ANALYSIS_LEVELS = ("ion", "peptidoform")


def _precursor_ion_matches(df: pd.DataFrame) -> pd.Series:
    """
    Check that ``precursor ion`` equals ``proforma + "/" + Charge`` row-wise.

    Parameters
    ----------
    df : pd.DataFrame
        Standard-format table at ion level.

    Returns
    -------
    pd.Series
        Boolean mask, True where the row is consistent.
    """
    return df["precursor ion"] == df["proforma"] + "/" + df["Charge"].astype(str)


def _peptidoform_matches(df: pd.DataFrame) -> pd.Series:
    """
    Check that ``peptidoform`` equals ``proforma`` row-wise.

    Parameters
    ----------
    df : pd.DataFrame
        Standard-format table at peptidoform level.

    Returns
    -------
    pd.Series
        Boolean mask, True where the row is consistent.
    """
    return df["peptidoform"] == df["proforma"]


def standard_format_schema(
    analysis_level: str,
    species: Iterable[str],
    condition_mapper: Mapping[str, str],
    min_count_multispec: int | None = None,
    coerce: bool = False,
) -> pa.DataFrameSchema:
    """
    Build the pandera schema for a quant standard-format table.

    Parameters
    ----------
    analysis_level : str
        ``"ion"`` or ``"peptidoform"`` (``[general].level`` in ``module_settings.toml``).
    species : Iterable[str]
        Species column names, i.e. the values of ``[species_mapper]`` in the tool TOML.
    condition_mapper : Mapping[str, str]
        Cleaned run name -> condition (e.g. ``"A"``/``"B"``), as held by the parser. The
        keys are the run dummy columns and the allowed ``Raw file`` values; the values
        are the allowed ``replicate`` values.
    min_count_multispec : int or None, optional
        If given, check that no row is flagged for more than this many species.
    coerce : bool, optional
        Coerce columns to the declared dtype instead of failing on a dtype mismatch.
        Defaults to False.

    Returns
    -------
    pa.DataFrameSchema
        Schema with ``strict=False``, so passthrough columns from the tool output are
        allowed.

    Raises
    ------
    ValueError
        If ``analysis_level`` is not supported.
    """
    if analysis_level not in ANALYSIS_LEVELS:
        raise ValueError(
            f"Analysis level '{analysis_level}' not supported, expected one of {ANALYSIS_LEVELS}."
        )

    species = list(species)
    run_names = list(condition_mapper)
    conditions = sorted(set(condition_mapper.values()))

    columns: dict[str, pa.Column] = {
        # fixed columns
        "Proteins": pa.Column(str),
        "Sequence": pa.Column(str),
        "proforma": pa.Column(str),
        "Raw file": pa.Column(str, pa.Check.isin(run_names)),
        "Intensity": pa.Column(float, pa.Check.gt(0)),
        "replicate": pa.Column(str, pa.Check.isin(conditions)),
        "contaminant": pa.Column(bool, pa.Check.isin([False])),
        "MULTI_SPEC": pa.Column(bool, pa.Check.isin([False])),
    }
    checks: list[pa.Check] = [
        pa.Check(
            lambda df: df["replicate"] == df["Raw file"].map(condition_mapper),
            name="replicate_matches_condition_mapper",
            error="replicate must equal condition_mapper[Raw file]",
        ),
    ]

    # level-dependent columns
    if analysis_level == "ion":
        columns["Charge"] = pa.Column(int, pa.Check.gt(0))
        columns["precursor ion"] = pa.Column(str)
        checks.append(
            pa.Check(
                _precursor_ion_matches,
                name="precursor_ion_is_proforma_charge",
                error="precursor ion != proforma/Charge",
            )
        )
    else:
        columns["peptidoform"] = pa.Column(str)
        checks.append(
            pa.Check(
                _peptidoform_matches,
                name="peptidoform_is_proforma",
                error="peptidoform != proforma",
            )
        )

    # dynamic columns: species flags and run dummies
    columns.update({name: pa.Column(bool) for name in species})
    columns.update({name: pa.Column(bool) for name in run_names})

    if min_count_multispec is not None and species:
        checks.append(
            pa.Check(
                lambda df: df[species].sum(axis=1) <= min_count_multispec,
                name="species_count_le_min_count_multispec",
                error=f"more than {min_count_multispec} species flagged",
            )
        )

    return pa.DataFrameSchema(
        columns=columns,
        checks=checks,
        strict=False,
        coerce=coerce,
        name=f"standard_format_{analysis_level}",
    )


def standard_format_schema_from_parser(
    parser, coerce: bool = False
) -> pa.DataFrameSchema:
    """
    Build the standard-format schema from a configured parser.

    Parameters
    ----------
    parser : proteobench.io.parsing.parse_settings.ParseSettingsQuant
        Parser as returned by ``ParseSettingsBuilder.build_parser()``.
    coerce : bool, optional
        Coerce columns to the declared dtype instead of failing on a dtype mismatch.
        Defaults to False.

    Returns
    -------
    pa.DataFrameSchema
        Schema for the table returned by ``parser.convert_to_standard_format()``.
    """
    return standard_format_schema(
        analysis_level=parser.analysis_level,
        species=parser.species_dict().values(),
        condition_mapper=parser.condition_mapper,
        min_count_multispec=parser.min_count_multispec,
        coerce=coerce,
    )
