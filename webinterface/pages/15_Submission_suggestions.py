"""All "What should I submit next?" suggestions, by priority and by module.

Linked from the home page. Not in the sidebar: the sidebar only lists module pages (see module_registry).
"""

import pages.texts.proteobench_builder as pbb
import streamlit as st
from pages.base_pages.utils.next_submission import (
    MAX_LISTED,
    PRIORITIES,
    all_module_recommendations,
    priority,
    render_suggestion,
    selection,
)

pbb.proteobench_page_config()
pbb.proteobench_sidebar(current_page="/")

st.page_link("Home.py", label="Back to the home page", icon=":material/arrow_back:")
st.title("What should I submit next?")
st.markdown(
    "The insights we get from ProteoBench are only as good as the submissions we receive. "
    "These are the submissions that would help ProteoBench most right now: tools and versions that have no "
    "submissions yet, and parameter setups where changing one parameter would show how much it matters. Each one "
    "makes the comparisons, and the post-hoc analysis of how parameters affect performance, more reliable. "
    "Following these suggestions is fully optional: the choice is yours."
)
st.caption(
    f"This is a selection of at most {MAX_LISTED} suggestions, picked to cover a variety of modules, tools and kinds "
    "of gap. Other visitors see a different selection, so together we cover more ground."
)
st.caption(
    "The recommendation system uses simple heuristics and may make suggestions that are impossible to fulfill. "
    "For example, it may suggest changing a parameter that a tool does not let you set, such as the "
    "protein inference method in a tool that offers only one. Skip such a suggestion and pick another."
)

with st.spinner("Collecting suggestions from all modules..."):
    try:
        recs = all_module_recommendations()
    except Exception:  # e.g. GitHub unreachable
        recs = []
if not recs:
    st.info("Suggestions are currently unavailable. Please try again later.")
    st.stop()

# A module page links here with ?module=<module_id>: open that module's section first.
focus = st.query_params.get("module")
focus_recs = sorted(selection([r for r in recs if r["module_id"] == focus]), key=lambda r: -r["weight"])

recs = sorted(selection(recs), key=lambda r: -r["weight"])  # stable: keeps pick order within a weight
tab_labels = [":material/flag: By priority", ":material/science: By module", ":material/build: By software"]
tab_priority, tab_module, tab_software = st.tabs(tab_labels, default=tab_labels[1] if focus_recs else None)

with tab_priority:
    for label, _, _ in PRIORITIES:
        group = [r for r in recs if priority(r["weight"])[0] == label]
        if not group:
            continue
        with st.expander(label, expanded=True):
            for r in group:
                with st.container(border=True):
                    render_suggestion(r)

with tab_module:
    by_module = {}
    if focus_recs:  # first, with its own selection rather than its share of the overall one
        by_module[focus] = focus_recs
    for r in recs:
        if r["module_id"] != focus or not focus_recs:
            by_module.setdefault(r["module_id"], []).append(r)
    for module_id, group in by_module.items():
        module_label, module_page = group[0]["module_label"], group[0]["module_page"]
        with st.expander(module_label, expanded=module_id == focus):
            st.page_link(module_page, label=f"Go to {module_label}", icon=":material/arrow_forward:")
            for r in group:
                with st.container(border=True):
                    render_suggestion(r, show_module=False, show_priority=True)

with tab_software:
    by_tool = {}
    for r in recs:
        by_tool.setdefault(r["tool"] or "Other", []).append(r)
    for tool in sorted(by_tool, key=str.lower):
        with st.expander(tool):
            for r in by_tool[tool]:
                with st.container(border=True):
                    render_suggestion(r, show_priority=True)
