"""
Suggest which submissions would be most useful next for a ProteoBench module.

The rules only look at ``software_name``, ``software_version``, the parameter columns
(any key from ``proteobench/io/params/json``) and the module's supported-tools list
(``parse_settings_files.toml``), so they work for any module, quant, de novo or future.
Suggestions name a tool, a parameter and a direction, never an exact value.
"""

import ast
import functools
import json
import pathlib
import random
import re
from collections import Counter

import pandas as pd
import toml

from proteobench.recommend.stats import (
    MIN_SPEARMAN_OBS,
    compute_spearman,
    lower_is_better,
    main_metric,
    parse_version_key,
)

_PARSE_SETTINGS_FILES = (
    pathlib.Path(__file__).parent.parent / "io" / "parsing" / "io_parse_settings" / "parse_settings_files.toml"
)
_VARIABLES_DIR = pathlib.Path(__file__).parent.parent.parent / "webinterface" / "pages" / "pages_variables"
_PARAMS_JSON_DIR = pathlib.Path(__file__).parent.parent / "io" / "params" / "json"

# Identity and free-text fields: not something to "vary".
_NOT_TUNABLE = frozenset(
    {
        "software_name",
        "software_version",
        "search_engine",
        "search_engine_version",
        "checkpoint",
        "fixed_mods",  # fixed by the sample preparation, not a workflow choice
        "postprocessing_performed",
        "postprocessing_description",
        "comments",
        "submission_comments",
    }
)
# In quantification FDR thresholds are a reporting standard (usually 1%), not interesting to vary;
# in entrapment, FDR control is what is benchmarked, so it is suggested there.
_QUANT_NOT_TUNABLE = frozenset({"ident_fdr_psm", "ident_fdr_peptide", "ident_fdr_protein"})
# Free-text lists: suggest "a different set", never name a value.
_FREE_TEXT = frozenset({"variable_mods", "tokens"})
_NICE_LABELS = {
    "variable_mods": "variable modifications",
    "allowed_miscleavages": "allowed missed cleavages",
    "enable_match_between_runs": "match-between-runs",
    "ident_fdr_psm": "PSM FDR",
    "ident_fdr_peptide": "peptide FDR",
    "ident_fdr_protein": "protein FDR",
    "semi_enzymatic": "semi-enzymatic digestion",
    "tokens": "token vocabulary",
    "min_precursor_charge": "minimum precursor charge",
    "max_precursor_charge": "maximum precursor charge",
}
_METRIC_LABELS = {
    "median_abs_epsilon_global": "quantification accuracy",
    "median_abs_epsilon": "quantification accuracy",
    "peptide_mass_auc": "peptide-level AUC",
    "precision_peptide": "peptide precision",
    "recall_peptide": "peptide recall",
}
_TOL_RE = re.compile(r"(-?\d+(?:\.\d+)?(?:e[+-]?\d+)?)\s*([a-zA-Z]*)")
_MIN_CORR = 0.3
# Placeholder values some parsers write into text fields; treated as "unknown".
_JUNK = frozenset({"0", "true", "false", "none", "nan", ""})

# Logic checks for numeric suggestions: values cannot go below these (default 0: counts, masses,
# tolerances) or above these (FDRs are fractions). A min_X also cannot pass max_X, and vice versa.
_LOWER_BOUND = {
    "min_precursor_charge": 1,
    "max_precursor_charge": 1,
    "min_peptide_length": 1,
    "max_peptide_length": 1,
    "n_beams": 1,
    "n_peaks": 1,
}
_UPPER_BOUND = {"ident_fdr_psm": 1, "ident_fdr_peptide": 1, "ident_fdr_protein": 1}

WEIGHTS = {"missing_tool": 3, "new_release": 3, "thin_tool": 2, "new_version": 2, "vary_parameter": 1}


@functools.cache
def _parse_settings_files() -> dict:
    """
    Load ``parse_settings_files.toml`` once.

    Returns
    -------
    dict
        Module id to ``{tool: parse settings file}``.
    """
    return toml.load(_PARSE_SETTINGS_FILES)


def supported_tools(module_id: str) -> list:
    """
    Return the tools a module accepts, from ``parse_settings_files.toml`` (without ``Custom``).

    Parameters
    ----------
    module_id : str
        Module identifier.

    Returns
    -------
    list
        Software names.
    """
    section = _parse_settings_files().get(module_id, {})
    return [t for t in section if t != "Custom"]


@functools.cache
def _page_variables() -> dict:
    """
    Read the constant defaults of each module's web page Variables dataclass.

    The files in ``webinterface/pages/pages_variables`` are parsed with ``ast`` (no Streamlit import),
    the same way ``docs/generate_module_grid.py`` reads them. Outside a source checkout that folder
    does not exist and this returns an empty dict.

    Returns
    -------
    dict
        ``{module_id: {field: value}}``, e.g. ``sidebar_label`` and ``archived_warning``.
    """
    repo_to_id = module_ids_by_repo()
    out = {}
    for path in _VARIABLES_DIR.rglob("*_variables.py"):
        defaults = {
            node.target.id: node.value.value
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            if isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and isinstance(node.value, ast.Constant)
        }
        repo = str(defaults.get("github_link_pr", "")).removesuffix(".git").split("/")[-1].lower()
        if repo in repo_to_id:
            out[repo_to_id[repo]] = defaults
    return out


def archived_module_ids() -> frozenset:
    """
    Return the ids of modules whose web page Variables set ``archived_warning = True``.

    Returns
    -------
    frozenset
        Archived module ids (empty outside a source checkout).
    """
    return frozenset(m for m, d in _page_variables().items() if d.get("archived_warning") is True)


def module_label(module_id: str) -> str:
    """
    Return the module name shown on the platform (its sidebar label), e.g. ``"Quant LFQ DIA ion Astral"``.

    Parameters
    ----------
    module_id : str
        Module identifier.

    Returns
    -------
    str
        The sidebar label, or the module id when it is unknown.
    """
    return _page_variables().get(module_id, {}).get("sidebar_label", module_id)


@functools.cache
def module_ids_by_repo() -> dict:
    """
    Map each results repo name (e.g. ``"Results_quant_ion_DDA"``) to its module id.

    Read from the module classes' constructor defaults, so nothing is cloned.

    Returns
    -------
    dict
        ``{results_repo_name: module_id}`` for every class in ``MODULE_CLASSES``. Repo names are
        lower-cased (GitHub names are case-insensitive), so look them up with ``.lower()``.
    """
    import inspect

    from proteobench.utils.server_io import MODULE_CLASSES  # heavy import, only when needed

    mapping = {}
    for cls in MODULE_CLASSES.values():
        repo = inspect.signature(cls.__init__).parameters.get("proteobench_repo_name")
        if repo is not None and isinstance(repo.default, str):
            mapping[repo.default.split("/")[-1].lower()] = cls.module_id
    return mapping


@functools.cache
def _param_labels() -> dict:
    """
    Collect readable parameter labels from all params JSON files.

    Returns
    -------
    dict
        Parameter key to lower-case label, e.g. ``"min_peptide_length"`` to ``"minimum peptide length"``.
    """
    labels = {}
    for path in _PARAMS_JSON_DIR.rglob("*.json"):
        for key, spec in json.loads(path.read_text(encoding="utf-8")).items():
            label = re.sub(r"\s*\(.*\)", "", spec.get("label", key)).strip()
            # "Minimum peptide length" -> "minimum peptide length", but keep "FDR psm", "MBR".
            if len(label) > 1 and label[1].islower():
                label = label[0].lower() + label[1:]
            labels.setdefault(key, label)
    labels.update(_NICE_LABELS)
    return labels


def _family(module_id: str) -> str:
    """
    Return the module family; modules sharing it are "siblings".

    Parameters
    ----------
    module_id : str
        Module identifier, e.g. ``"quant_lfq_DIA_ion_Astral"``.

    Returns
    -------
    str
        The first four parts, e.g. ``"quant_lfq_DIA_ion"``.
    """
    return "_".join(module_id.split("_")[:4])


def _numeric(series: pd.Series) -> pd.Series:
    """
    Convert a parameter column to numbers, NaN when it is not really numeric.

    A column counts as numeric when >= 80% of its values parse (same rule as the post-hoc tab).
    Tolerance strings become their half-width, in the most common unit.

    Parameters
    ----------
    series : pd.Series
        Parameter column.

    Returns
    -------
    pd.Series
        Float values (rounded to 3 significant digits) on the same index.
    """
    nan = pd.Series(float("nan"), index=series.index)
    values = series.dropna()
    if values.empty or _is_bool(series):
        return nan
    num = pd.to_numeric(series, errors="coerce")
    if num.notna().sum() >= 0.8 * len(values):
        return num.map(lambda x: float(f"{x:.3g}") if pd.notna(x) else x)
    if "tolerance" not in str(series.name):
        return nan
    parsed = values.astype(str).map(_TOL_RE.findall)
    parsed = parsed[parsed.map(len) > 0]
    if parsed.empty:
        return nan
    unit = parsed.map(lambda m: m[-1][1].lower()).mode()[0]
    out = parsed.map(lambda m: abs(float(m[-1][0])) if m[-1][1].lower() == unit else float("nan"))
    return out.reindex(series.index)


def _is_bool(series: pd.Series) -> bool:
    """
    Check whether a column only holds true/false values.

    Parameters
    ----------
    series : pd.Series
        Parameter column.

    Returns
    -------
    bool
        True for on/off parameters such as match-between-runs.
    """
    return set(series.dropna().astype(str).str.lower()) <= {"true", "false"}


def _rec(kind, module_id, text, tool=None, parameter=None, direction=None, weight=None, version=None) -> dict:
    """
    Build one suggestion dict.

    Parameters
    ----------
    kind : str
        Rule name, a key of ``WEIGHTS``.
    module_id : str
        Module identifier.
    text : str
        Plain-language suggestion.
    tool : str, optional
        Software name.
    parameter : str, optional
        Parameter key, for ``vary_parameter``.
    direction : str, optional
        ``"higher"``, ``"lower"``, ``"on"``, ``"off"`` or ``"different"``.
    weight : float, optional
        Overrides the kind's default weight.
    version : str, optional
        Tool version to run, for ``new_release`` and ``new_version`` when the suggestion names one.

    Returns
    -------
    dict
        The suggestion.
    """
    return {
        "kind": kind,
        "module_id": module_id,
        "tool": tool,
        "parameter": parameter,
        "direction": direction,
        "version": version,
        "text": text,
        "weight": weight or WEIGHTS[kind],
    }


def _tool_recs(df, module_id, all_modules, release_versions) -> list:
    """
    Suggest missing tools, tools with few submissions, and missing versions.

    Parameters
    ----------
    df : pd.DataFrame
        The module's datapoints.
    module_id : str
        Module identifier.
    all_modules : dict
        ``{module_id: datapoints}`` of other modules.
    release_versions : dict
        ``{software_name: [released versions, oldest first]}``.

    Returns
    -------
    list of dict
        Suggestions.
    """
    recs = []
    counts = df["software_name"].value_counts() if "software_name" in df else pd.Series(dtype=int)
    # Other non-archived modules of the same family; for each tool, the one where it has the most submissions.
    archived = archived_module_ids()
    sibling_tools = {}
    for m, d in all_modules.items():
        if m == module_id or m in archived or _family(m) != _family(module_id) or "software_name" not in d:
            continue
        for t, n in d["software_name"].value_counts().items():
            if n > sibling_tools.get(t, (None, 0))[1]:
                sibling_tools[t] = (m, n)

    for tool in supported_tools(module_id):
        if counts.get(tool, 0) == 0:
            text = f"There is no {tool} submission in this module yet."
            if tool in sibling_tools:
                text += (
                    f" {tool} already has submissions in {module_label(sibling_tools[tool][0])}: "
                    "reusing comparable settings here would allow comparison across instruments."
                )
            recs.append(_rec("missing_tool", module_id, text, tool=tool))
        elif counts[tool] <= 2:
            n = "one submission" if counts[tool] == 1 else "two submissions"
            recs.append(
                _rec(
                    "thin_tool",
                    module_id,
                    f"{tool} has only {n} here. Another {tool} submission with different settings "
                    "would show how much it depends on its parameters.",
                    tool=tool,
                )
            )

    if "software_version" not in df:
        return recs
    other_versions = {}
    for m, d in all_modules.items():
        if m == module_id or m in archived or "software_version" not in d:
            continue
        for tool, v in d[["software_name", "software_version"]].dropna().itertuples(index=False):
            if tool not in other_versions or parse_version_key(v) > parse_version_key(other_versions[tool][0]):
                other_versions[tool] = (v, m)

    for tool, group in df.dropna(subset=["software_version"]).groupby("software_name"):
        if tool == "Custom":
            continue
        versions = group["software_version"].astype(str).str.strip().unique()
        newest_here = max(parse_version_key(v) for v in versions)
        newest_label = max(versions, key=parse_version_key)
        releases = release_versions.get(tool, [])
        # The newest release, if it is newer than anything here, plus the in-between releases: one per
        # minor version (2.6.0 + 2.6.1 -> 2.6.1), skipping patches of a minor version that already has
        # submissions (2.5.1 when 2.5.0 is here) and the newest release's own minor version.
        latest = parse_version_key(releases[-1]) if releases else None
        if latest and latest > newest_here:
            skip_minors = {parse_version_key(v)[:2] for v in versions} | {latest[:2]}
            between = {}
            for v in releases[:-1]:
                key = parse_version_key(v)
                if key > newest_here and key[:2] not in skip_minors:
                    between[key[:2]] = v.lstrip("vV")
            for v in between.values():
                text = (
                    f"{tool} {v} was released after {newest_label} (the newest {tool} version here) but has "
                    "no submissions yet. A submission with it would fill a gap in the version history."
                )
                recs.append(_rec("new_release", module_id, text, tool=tool, weight=WEIGHTS["new_version"], version=v))
            text = (
                f"{tool} {releases[-1].lstrip('vV')} is the newest release, but the newest {tool} version here is "
                f"{newest_label}. A submission with it would show what changed."
            )
            recs.append(_rec("new_release", module_id, text, tool=tool, version=releases[-1].lstrip("vV")))
            continue
        if tool in other_versions and parse_version_key(other_versions[tool][0]) > newest_here:
            v, m = other_versions[tool]
            recs.append(
                _rec(
                    "new_version",
                    module_id,
                    f"{tool} {v} has submissions in {module_label(m)} but not here (newest here: {newest_label}).",
                    tool=tool,
                    version=str(v),
                )
            )
        elif len(versions) == 1:
            recs.append(
                _rec(
                    "new_version",
                    module_id,
                    f"Only one {tool} version ({versions[0]}) is here. A submission with another version "
                    "would show how results change between releases.",
                    tool=tool,
                )
            )
    return recs


def _evidence(df, param, metric, labels):
    """
    Pick a direction from the module-wide correlation between a parameter and the main metric.

    Parameters
    ----------
    df : pd.DataFrame
        The module's datapoints.
    param : str
        Numeric parameter column.
    metric : str or None
        Main metric column.
    labels : dict
        Parameter labels.

    Returns
    -------
    tuple or None
        ``(direction, reason)``, or None when the correlation is too weak or cannot be computed.
    """
    if metric is None:
        return None
    corr, pval, nobs = compute_spearman(df.assign(_x=_numeric(df[param])), ["_x"], [metric])
    r, p, n = corr.iloc[0, 0], pval.iloc[0, 0], nobs.iloc[0, 0]
    if pd.isna(r) or abs(r) < _MIN_CORR:
        return None
    better_up = (r > 0) != lower_is_better(metric)
    direction = "higher" if better_up else "lower"
    what = _METRIC_LABELS.get(metric, metric)
    reason = f"Across this module, a {direction} {labels.get(param, param)} comes with better {what} (r={r:.2f}, n={n})"
    reason += ", but this is not significant yet: more submissions would help confirm it." if p >= 0.05 else "."
    return direction, reason


def _can_move(param: str, direction: str, value: float, group: pd.DataFrame) -> bool:
    """
    Check that a tool's parameter value can logically move in a direction.

    Parameters
    ----------
    param : str
        Numeric parameter column, e.g. ``"min_precursor_charge"``.
    direction : str
        ``"higher"`` or ``"lower"``.
    value : float
        The tool's current value.
    group : pd.DataFrame
        The tool's datapoints, for the paired ``min_``/``max_`` parameter.

    Returns
    -------
    bool
        False when the move would break a bound (charge below 1, FDR above 1, ...) or cross the
        tool's paired minimum or maximum.
    """
    if direction == "lower":
        bound_ok = value > _LOWER_BOUND.get(param, 0)
        pair = "min_" + param[4:] if param.startswith("max_") else None
    else:
        bound_ok = param not in _UPPER_BOUND or value < _UPPER_BOUND[param]
        pair = "max_" + param[4:] if param.startswith("min_") else None
    if not bound_ok:
        return False
    if pair is None or pair not in group:
        return True
    other = _numeric(group[pair]).dropna()
    return not ((other >= value) if direction == "lower" else (other <= value)).any()


def _vary_recs(df, module_id) -> list:
    """
    Suggest changing one parameter of an existing setup, with a direction.

    Parameters
    ----------
    df : pd.DataFrame
        The module's datapoints.
    module_id : str
        Module identifier.

    Returns
    -------
    list of dict
        Suggestions.
    """
    recs = []
    if "software_name" not in df:
        return recs
    labels = _param_labels()
    metric = main_metric(df)
    excluded = _NOT_TUNABLE | (_QUANT_NOT_TUNABLE if module_id.startswith("quant_") else frozenset())
    params = [c for c in df.columns if c in labels and c not in excluded and df[c].notna().any()]

    for param in params:
        label = labels.get(param, param)
        module_num = _numeric(df[param])
        # Rounded numbers where possible, so 0.0099974 and 0.01 count as the same FDR.
        key = module_num.astype(object).where(module_num.notna(), df[param].astype(str))
        key = key[df[param].notna()]
        module_varies = key.nunique() >= 2
        evidence = _evidence(df, param, metric, labels) if module_num.nunique() >= 2 else None
        # Parameters with no spread at all are invisible to the post-hoc tab: those matter most.
        weight = WEIGHTS["vary_parameter"] * (1 if not module_varies else 0.5)

        for tool, group in df.groupby("software_name"):
            if tool == "Custom":
                continue
            values = group[param].dropna()
            if values.empty or key.reindex(values.index).nunique() >= 2:
                continue  # never set, or this tool already varies it
            value = values.iloc[0]
            if param in _FREE_TEXT:
                text = (
                    f"Take an existing {tool} parameter setup and change only the {label} "
                    f"(all {tool} submissions so far use the same set)."
                )
                recs.append(_rec("vary_parameter", module_id, text, tool, param, "different", weight))
            elif _is_bool(df[param]):
                on = str(value).lower() == "true"
                text = (
                    f"Take an existing {tool} parameter setup and submit it with {label} turned {'off' if on else 'on'} "
                    f"(all {tool} submissions so far have it {'on' if on else 'off'})."
                )
                recs.append(_rec("vary_parameter", module_id, text, tool, param, "off" if on else "on", weight))
            elif pd.notna(module_num[group.index]).any():
                typical = str(int(value)) if isinstance(value, float) and value.is_integer() else str(value)
                if evidence:
                    direction, reason = evidence
                else:
                    t = module_num[group.index].median()
                    below, above = (module_num < t).sum(), (module_num > t).sum()
                    direction = "higher" if above <= below else "lower"
                    reason = (
                        f"Few submissions in this module use a {direction} {label}, so this fills a gap in the "
                        f"post-hoc analysis (it needs at least {MIN_SPEARMAN_OBS} submissions to show a trend)."
                    )
                current = module_num[group.index].median()
                if not _can_move(param, direction, current, group):
                    blocked = direction
                    direction = "lower" if direction == "higher" else "higher"
                    if not _can_move(param, direction, current, group):
                        continue  # stuck between bounds, e.g. min charge 1 with max charge 1
                    reason = f"A {blocked} {label} is not possible here, so this explores the other side."
                text = (
                    f"Take an existing {tool} parameter setup and change only the {label}: try a {direction} value "
                    f"(all {tool} submissions so far use {typical}). {reason}"
                )
                recs.append(_rec("vary_parameter", module_id, text, tool, param, direction, weight))
            elif str(value).strip().lower() not in _JUNK:
                # No specific alternative: values seen for other tools may not exist in this one.
                text = (
                    f"Take an existing {tool} parameter setup and change only the {label}: any other option {tool} "
                    f"offers is fine (all {tool} submissions so far use {value})."
                )
                recs.append(_rec("vary_parameter", module_id, text, tool, param, "different", weight))
    return recs


def _add_denovo_auc(df: pd.DataFrame) -> pd.DataFrame:
    """
    Add the de novo module's main metric, ``peptide_mass_auc``, from the nested ``results`` field.

    Parameters
    ----------
    df : pd.DataFrame
        De novo datapoints, with ``results`` as stored in the results repo.

    Returns
    -------
    pd.DataFrame
        A copy with a ``peptide_mass_auc`` column (NaN where a datapoint has no AUC), or ``df``
        unchanged when there is no ``results`` column.
    """
    if "results" not in df:
        return df

    aucs = []
    for results in df["results"]:
        try:
            aucs.append(float(results["peptide"]["mass"]["auc"]))
        except (KeyError, TypeError, ValueError):
            aucs.append(float("nan"))
    return df.assign(peptide_mass_auc=aucs)


def recommend(df: pd.DataFrame, module_id: str, all_modules: dict = None, release_versions: dict = None) -> list:
    """
    Build submission suggestions for one module.

    Parameters
    ----------
    df : pd.DataFrame
        The module's datapoints, flattened (e.g. after ``filter_data_point``).
    module_id : str
        Module identifier, e.g. ``"quant_lfq_DDA_ion_Astral"``.
    all_modules : dict, optional
        ``{module_id: datapoints}`` for other modules, used for version and cross-instrument hints.
    release_versions : dict, optional
        ``{software_name: [released versions, oldest first]}``, see
        :func:`proteobench.recommend.releases.fetch_release_versions`.

    Returns
    -------
    list of dict
        Suggestions with keys ``kind``, ``module_id``, ``tool``, ``parameter``, ``direction``, ``text``, ``weight``.
    """
    df = df if isinstance(df, pd.DataFrame) else pd.DataFrame()
    if module_id.startswith("denovo"):
        df = _add_denovo_auc(df)
    others = {m: d for m, d in (all_modules or {}).items() if isinstance(d, pd.DataFrame)}
    return _tool_recs(df, module_id, others, release_versions or {}) + _vary_recs(df, module_id)


def shuffle(recs: list, seed=None) -> list:
    """
    Order suggestions randomly, favouring higher weights (weighted random sampling without replacement).

    Parameters
    ----------
    recs : list of dict
        Suggestions from :func:`recommend`.
    seed : int, optional
        Seed, so the same user keeps the same order while skipping.

    Returns
    -------
    list of dict
        The same suggestions in a new order.
    """
    rng = random.Random(seed)
    return sorted(recs, key=lambda r: rng.random() ** (1 / r["weight"]), reverse=True)


def pick_diverse(recs: list, n: int = 25, seed=None) -> list:
    """
    Pick up to ``n`` suggestions that favour high weights but spread over modules, tools and kinds.

    Greedy: each step takes the suggestion with the highest weight after halving it for every already
    picked suggestion of the same module, of the same tool and of the same kind.
    Ties follow this visitor's shuffled order, so different people get different selections.

    Parameters
    ----------
    recs : list of dict
        Suggestions from :func:`recommend`.
    n : int, optional
        Maximum number to return.
    seed : int, optional
        Seed for the tie-breaking order.

    Returns
    -------
    list of dict
        The selection, in the order it was picked (best first).
    """
    pool = shuffle(recs, seed)
    picked = []
    seen = Counter()  # (field, value) -> times picked
    fields = ("module_id", "tool", "kind")
    while pool and len(picked) < n:
        scores = [r["weight"] * 0.5 ** sum(seen[(f, r[f])] for f in fields) for r in pool]
        rec = pool.pop(max(range(len(pool)), key=lambda i: (scores[i], -i)))
        picked.append(rec)
        seen.update((f, rec[f]) for f in fields)
    return picked
