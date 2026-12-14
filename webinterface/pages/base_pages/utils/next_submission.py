"""'What should I submit next?' widget, shared by the module pages and the home page."""

import random
import warnings

import pandas as pd
import streamlit as st
from pages.utils.module_registry import get_all_modules
from UI_utils import get_module_datapoints

from proteobench.recommend import module_ids_by_repo, pick_diverse, recommend, shuffle
from proteobench.recommend.releases import fetch_release_versions

_SEED_KEY = "_next_submission_seed"
SUGGESTIONS_PAGE = "pages/15_Submission_suggestions.py"
MAX_LISTED = 25  # longer lists overwhelm; suggestions only need to cover a good variety
# kind -> (badge label, badge colour, icon)
_KIND_BADGES = {
    "missing_tool": ("Missing tool", "red", ":material/person_search:"),
    "new_release": ("New release", "violet", ":material/new_releases:"),
    "thin_tool": ("Few submissions", "orange", ":material/stacked_line_chart:"),
    "new_version": ("Version gap", "blue", ":material/history:"),
    "vary_parameter": ("Parameter change", "green", ":material/tune:"),
}
# (label, minimum weight, badge colour), highest first
PRIORITIES = (("High priority", 3, "red"), ("Medium priority", 2, "orange"), ("Low priority", 0, "gray"))
_CARD_CSS = """
<style>
[class*="st-key-suggestion_card"] {
    background: linear-gradient(135deg, #f5f8ff 0%, #fbfcff 100%);
    border-left: 4px solid #4f6bed;
    border-radius: 0.6rem;
    padding: 1rem 1.25rem;
}
</style>
"""
_HELP = (
    "Suggestions are based on what has been submitted so far: tools or versions with no submissions yet, "
    "and parameters that every submission of a tool leaves the same. Each new kind of submission makes the post-hoc "
    "analysis more reliable. The order is shuffled per visitor, so different people pick different gaps.\n\n"
    "The recommendation system uses simple heuristics and may make suggestions that are impossible. "
    "For example, it may suggest changing a parameter that a tool does not let you set, such as the "
    "protein inference method in a tool that offers only one."
)


@st.cache_data(ttl=86400, show_spinner=False)
def _release_versions() -> dict:
    """
    Fetch every tool's released versions, cached for a day.

    Returns
    -------
    dict
        ``{software_name: version}``.
    """
    try:
        token = st.secrets["gh"]["token"]
    except Exception:
        token = None
    return fetch_release_versions(token=token)


@st.cache_data(ttl=3600, show_spinner=False)
def _other_modules() -> dict:
    """
    Load every module's datapoints from the home page's cached download.

    Returns
    -------
    dict
        ``{module_id: datapoints}``.
    """
    ids = module_ids_by_repo()
    return {
        ids[repo.lower()]: pd.DataFrame(rows) for repo, rows in get_module_datapoints().items() if repo.lower() in ids
    }


def module_recommendations(module_id: str, datapoints: pd.DataFrame) -> list:
    """
    Build the suggestions for one module page.

    Parameters
    ----------
    module_id : str
        Module identifier.
    datapoints : pd.DataFrame
        The module's datapoints, flattened (after ``filter_data_point``).

    Returns
    -------
    list of dict
        Suggestions, unshuffled.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # Spearman on constant input warns; that cell is just skipped
        return recommend(
            datapoints,
            module_id,
            all_modules=_other_modules(),
            release_versions=_release_versions(),
        )


@st.cache_data(ttl=3600, show_spinner=False)
def all_module_recommendations() -> list:
    """
    Build suggestions across every non-archived module, each tagged with ``module_label``.

    Returns
    -------
    list of dict
        Suggestions, unshuffled.
    """
    data = _other_modules()
    ids = module_ids_by_repo()
    recs = []
    for modules in get_all_modules().values():
        for meta in modules:
            module_id = ids.get((meta.results_repo or "").lower())
            if meta.release_stage == "archived" or module_id is None:
                continue
            for r in module_recommendations(module_id, data.get(module_id)):
                recs.append({**r, "module_label": meta.label, "module_page": meta.file_path})
    return recs


def priority(weight: float) -> tuple:
    """
    Return the priority group of a suggestion weight.

    Parameters
    ----------
    weight : float
        Suggestion weight.

    Returns
    -------
    tuple
        ``(label, minimum weight, badge colour)`` from ``PRIORITIES``.
    """
    return next(p for p in PRIORITIES if weight >= p[1])


def render_suggestion(rec: dict, show_module: bool = True, show_priority: bool = False) -> None:
    """
    Render one suggestion: badges for its kind (and module or priority), then its text.

    Parameters
    ----------
    rec : dict
        One suggestion.
    show_module : bool, optional
        Show the module badge (when the suggestion carries ``module_label``).
    show_priority : bool, optional
        Show the priority badge.
    """
    label, color, icon = _KIND_BADGES.get(rec["kind"], (rec["kind"], "gray", None))
    with st.container(horizontal=True, gap="small"):
        st.badge(label, icon=icon, color=color)
        if show_module and rec.get("module_label"):
            st.badge(rec["module_label"], icon=":material/science:", color="gray")
        if show_priority:
            p_label, _, p_color = priority(rec["weight"])
            st.badge(p_label, color=p_color)
    st.markdown(rec["text"])


def visitor_seed() -> int:
    """
    Return this visitor's random seed, created once per session.

    Returns
    -------
    int
        Seed for shuffling and picking suggestions.
    """
    return st.session_state.setdefault(_SEED_KEY, random.randrange(2**31))


def selection(recs: list) -> list:
    """
    Pick at most ``MAX_LISTED`` varied suggestions for this visitor, best first.

    Parameters
    ----------
    recs : list of dict
        Suggestions.

    Returns
    -------
    list of dict
        The selection.
    """
    return pick_diverse(recs, MAX_LISTED, seed=visitor_seed())


def _current(recs: list, key: str) -> tuple:
    """
    Pick the suggestion to show, in this visitor's shuffled order.

    Parameters
    ----------
    recs : list of dict
        Suggestions.
    key : str
        Unique widget key for this placement.

    Returns
    -------
    tuple
        ``(suggestion, session-state key of the index, index)``; the suggestion is None once the
        visitor has clicked past the last one.
    """
    recs = shuffle(recs, visitor_seed())
    idx_key = f"_next_submission_idx_{key}"
    i = st.session_state.get(idx_key, 0)
    return (recs[i] if i < len(recs) else None), idx_key, i


@st.fragment  # a click reruns only the card, not the whole page
def _card(recs: list, key: str, show_module: bool, query_params: dict | None = None) -> None:
    """
    Render one suggestion card, a "Show another suggestion" button and a "See more suggestions" link.

    Parameters
    ----------
    recs : list of dict
        Suggestions (not empty).
    key : str
        Unique widget key for this placement.
    show_module : bool
        Show the module badge.
    query_params : dict, optional
        Query parameters for the link, e.g. to open one module's section.
    """
    rec, idx_key, i = _current(recs, key)
    with st.container(key=f"suggestion_card_{key}"):
        if rec is None:  # easter egg: clicked through every suggestion
            scope = "all suggestions for this module" if query_params else "all suggestions"
            st.badge("Achievement unlocked: Completionist", icon=":material/emoji_events:", color="violet")
            st.markdown(
                f"You read {scope}, {len(recs)} in total. You've covered the whole search space, "
                "hopefully you've found your next submission. Happy benchmarking! "
            )
        else:
            render_suggestion(rec, show_module=show_module)
    with st.container(horizontal=True, vertical_alignment="center"):
        st.button(
            "See suggestions again" if rec is None else "Show another suggestion",
            key=f"{idx_key}_btn",
            icon=":material/replay:" if rec is None else ":material/shuffle:",
            on_click=st.session_state.__setitem__,
            args=(idx_key, 0 if rec is None else i + 1),
        )
        st.page_link(
            SUGGESTIONS_PAGE,
            label="See more suggestions",
            icon=":material/arrow_forward:",
            query_params=query_params,
        )
        if query_params:  # module page: no subheader to hang the help on
            st.caption("How are these picked?", help=_HELP)


def render_next_submission(recs: list, key: str, expanded: bool = True) -> None:
    """
    Module-page widget: an expander with one suggestion, a button for another, and a link to more.

    Parameters
    ----------
    recs : list of dict
        Suggestions from :func:`proteobench.recommend.recommend`.
    key : str
        Unique widget key for this placement.
    expanded : bool, optional
        Whether the box starts open.
    """
    if not recs:
        return
    st.markdown(_CARD_CSS, unsafe_allow_html=True)
    with st.expander(":material/lightbulb: What should I submit next?", expanded=expanded):
        _card(recs, key, show_module=False, query_params={"module": recs[0]["module_id"]})


def render_home_box(recs: list) -> None:
    """
    Home-page box: one suggestion across all modules, a button for another, and a link to the full list.

    Parameters
    ----------
    recs : list of dict
        Suggestions from :func:`all_module_recommendations`.
    """
    st.markdown(_CARD_CSS, unsafe_allow_html=True)
    with st.container(border=True, key="next_submission_box"):
        st.subheader("What should I submit next?", anchor=False, help=_HELP)
        st.caption(
            "Some tools, versions and settings have no submissions yet. "
            "Filling these gaps makes every comparison on ProteoBench more reliable."
        )
        if not recs:
            st.info("Suggestions are currently unavailable.")
            return
        _card(recs, "home", show_module=True)


def render_module_suggestions(variables, ionmodule, key: str, expanded: bool = False) -> None:
    """
    Render the widget for a module page, from the datapoints already in session state.

    Parameters
    ----------
    variables : object
        The page's Variables dataclass.
    ionmodule : object
        The module instance (provides ``module_id`` and ``filter_data_point``).
    key : str
        Unique widget key for this placement.
    expanded : bool, optional
        Whether the box starts open.
    """
    if getattr(variables, "archived_warning", False):
        return  # archived modules take no new submissions
    raw = st.session_state.get(getattr(variables, "all_datapoints", None))
    if raw is None:
        return
    try:
        df = raw
        if len(raw) and hasattr(ionmodule, "filter_data_point"):  # entrapment has no per-threshold metrics
            filtered = ionmodule.filter_data_point(raw, getattr(variables, "default_val_slider", 3))
            df = filtered if isinstance(filtered, pd.DataFrame) else raw  # de novo's filter is a stub (None)
        recs = module_recommendations(ionmodule.module_id, df)
    except Exception:  # suggestions are a nice-to-have; never break the page
        return
    render_next_submission(recs, key=key, expanded=expanded)
