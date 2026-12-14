"""Proteobench Streamlit-based web server."""

import streamlit as st
from _base import StreamlitPage
from pages.base_pages.tour_steps import get_homepage_tour_steps
from pages.utils.module_registry import MODULE_CATEGORIES, get_all_modules

# Optional guided-tour overlay; disable gracefully if streamlit_tour cannot be
# imported (e.g. version-incompatible with the installed streamlit). See base.py.
try:
    from streamlit_tour import Tour
except Exception:  # noqa: BLE001 - any import/component-registration failure
    Tour = None
from pages.base_pages.utils.next_submission import all_module_recommendations, render_home_box
from UI_utils import (
    build_submissions_figure,
    build_tool_pie_chart,
    get_module_submission_data,
    get_monthly_visits,
    get_n_modules,
    get_n_modules_proposed,
    get_n_submitted_points,
    get_n_supported_tools,
)

_MODULE_CARD_ICON = "../img/icons/module.svg"
_MODULE_CARD_FALLBACK_DESCRIPTION = "Benchmark this workflow and compare your results with the community."
# Graphical abstracts are already tightly cropped to their content (no baked-in margin) and
# range from ~2.8:1 to ~4.1:1. This matches the median/mean aspect ratio across the current
# set, so most abstracts render with little to no letterboxing at a fixed height; only the
# squarer ones (e.g. the LFQ quant overview) show a small side margin instead of being cropped.
_MODULE_CARD_IMAGE_ASPECT_RATIO = 3.5

_ABSTRACT_DIR = "../img/module_graphical_abstracts"
_GRAPHICAL_ABSTRACT_DISCLAIMER = (
    "Graphical abstracts were created with BioRender.com and NIH BioArt Source (public domain)."
)


def _module_graphical_abstract(module):
    """
    Get the image path for a module's graphical abstract.

    Parameters
    ----------
    module : ModuleMetadata
        Module metadata containing an optional graphical abstract filename.

    Returns
    -------
    str
        The graphical abstract path, or the generic module icon path if none is configured.
    """
    if module.graphical_abstract:
        return f"{_ABSTRACT_DIR}/{module.graphical_abstract}"
    return _MODULE_CARD_ICON


def _chunked(items, size):
    """
    Yield successive chunks from a sequence.

    Parameters
    ----------
    items : sequence
        Values to divide into chunks.
    size : int
        Maximum number of values in each chunk.

    Yields
    ------
    sequence
        The next slice of values.
    """
    for i in range(0, len(items), size):
        yield items[i : i + size]


_HOME_TOUR_KEY = "onboarding_home"

_BADGE_COLOR_BY_STAGE = {"alpha": "orange", "beta": "blue", "live": "green"}

# Instrument keywords in priority order (most specific model first, generic
# platform terms last) — the first one found in a module's keywords is shown.
_INSTRUMENT_KEYWORDS = ["QExactive", "Astral", "ZenoTOF", "timsTOF", "orbitrap", "SCIEX"]


def _module_type_tag(keywords):
    """
    Derive a benchmark-type tag from module keywords.

    Parameters
    ----------
    keywords : list of str
        Keywords describing the module.

    Returns
    -------
    str or None
        The matching benchmark type, or None if no type is identified.
    """
    if "entrapment" in keywords:
        return "FDR validation"
    if "de novo" in keywords or "identification" in keywords:
        return "Identification"
    if "quantification" in keywords:
        return "Quantification"
    return None


def _module_instrument(keywords):
    """
    Find the first known instrument keyword in a module's keywords.

    Parameters
    ----------
    keywords : list of str
        Keywords describing the module.

    Returns
    -------
    str or None
        The first matching instrument, or None if no instrument is identified.
    """
    for instrument in _INSTRUMENT_KEYWORDS:
        if instrument in keywords:
            return instrument
    return None


def _module_acquisition(keywords):
    """
    Find the acquisition mode in a module's keywords.

    Parameters
    ----------
    keywords : list of str
        Keywords describing the module.

    Returns
    -------
    str or None
        The acquisition mode (DDA or DIA), or None if it is not identified.
    """
    if "DDA" in keywords:
        return "DDA"
    if "DIA" in keywords:
        return "DIA"
    return None


_ICON_DIR = "../img/icons"

_FEATURE_HIGHLIGHTS = [
    (
        f"{_ICON_DIR}/validate.svg",
        "Developed by experts",
        "Every module is designed and reviewed by proteomics experts, scoring tool outputs based on a "
        "standardised dataset or ground truth.",
    ),
    (
        f"{_ICON_DIR}/collaborate.svg",
        "Community-curated",
        "Data points are contributed, reviewed, and reproduced by the proteomics community.",
    ),
    (
        f"{_ICON_DIR}/contribute.svg",
        "Open & FAIR",
        "Open-source tools, standardized formats, and results ready for AI and reuse.",
    ),
    (
        f"{_ICON_DIR}/scatter-plot.svg",
        "Track progress",
        "Follow how search engines and pipelines improve from one release to the next.",
    ),
]


@st.dialog("Tool Breakdown", width="large")
def _show_tool_breakdown(module_title, tool_counts):
    """
    Display a pie chart of tools used for the selected module.

    Parameters
    ----------
    module_title : str
        Title of the selected benchmark module.
    tool_counts : dict
        Mapping of tool names to submission counts for the module.
    """
    pie_fig = build_tool_pie_chart(module_title, tool_counts)
    st.plotly_chart(pie_fig)


class StreamlitPageHome(StreamlitPage):
    """
    This class sets up the main page layout for the Streamlit application.
    """

    PAGE_LAYOUT = "wide"

    # overwrites _main_page from StreamlitPage
    # is called by initializer along sidebar and other setup
    def _main_page(self):
        """
        Set up the main page layout for the Streamlit application.
        """
        self._handle_tour_redirect()

        if st.sidebar.button("Take a Tour", key="home_tour_trigger"):
            # Manually requesting the tour implies opting in, so the follow-on
            # module tour also auto-starts after the post-tour redirect.
            st.session_state["start_home_tour"] = True
            st.session_state["_tour_opted_in"] = True

        st.space("small")
        self._render_feature_highlights()

        st.space("small")
        self._render_module_quicklinks()

        st.space("small")
        self._render_stats()

        st.space("small")
        self._render_submissions_chart()

        st.space("large")
        self._render_next_submission()

        self._handle_tour_start()

    @staticmethod
    def _handle_tour_redirect():
        """Navigate to DIA Astral when the homepage tour ends (finish or dismiss)."""
        home_tour_active = f"stTour--{_HOME_TOUR_KEY}-active"
        if st.session_state.get("_home_tour_in_progress", False) and not st.session_state.get(home_tour_active, False):
            st.session_state.pop("_home_tour_in_progress", None)
            st.switch_page("pages/6_Quant_LFQ_DIA_ion_Astral.py")

    @staticmethod
    def _render_feature_highlights():
        """Render the homepage feature highlights."""
        with st.container(horizontal_alignment="center"):
            st.subheader("Why ProteoBench?", text_alignment="center")
        for col, (icon, heading, body) in zip(st.columns(4, border=True), _FEATURE_HIGHLIGHTS):
            with col:
                st.image(icon, width=48)
                st.markdown(f"**{heading}**")
                st.caption(body)

    @staticmethod
    def _render_module_quicklinks():
        """Render cards linking to available benchmark modules."""
        # The page_link label is truncated with an ellipsis by default (single-line,
        # no-wrap); let it wrap onto multiple lines instead so the full module
        # title is always visible.
        st.markdown(
            f"""
            <style>
            .st-key-tour_module_grid [data-testid="stPageLink"] span {{
                white-space: normal;
                overflow: visible;
                text-overflow: unset;
            }}
            .st-key-tour_module_grid [data-testid="stImage"] {{
                width: 100%;
                aspect-ratio: {_MODULE_CARD_IMAGE_ASPECT_RATIO};
                overflow: hidden;
                display: flex;
                align-items: center;
                justify-content: center;
            }}
            .st-key-tour_module_grid [data-testid="stImageContainer"] {{
                width: 100%;
                height: 100%;
                display: flex;
                align-items: center;
                justify-content: center;
            }}
            .st-key-tour_module_grid [data-testid="stImage"] img {{
                width: 100% !important;
                height: 100% !important;
                object-fit: contain;
            }}
            /* Make the whole card clickable: stretch the page_link's anchor over
               the entire card via ::after, anchored to the card container (the
               nearest positioned ancestor) rather than the anchor itself, so the
               visible title/icon stay in their normal spot. Streamlit gives the
               page_link's own .stElementContainer `position: relative` by default,
               which would otherwise "steal" the containing block and shrink the
               overlay back down to just that element - override it back to static. */
            .st-key-tour_module_grid [class*="st-key-module_card_"] {{
                position: relative;
            }}
            .st-key-tour_module_grid [class*="st-key-module_card_"] .stElementContainer:has([data-testid="stPageLink"]) {{
                position: static !important;
            }}
            .st-key-tour_module_grid [class*="st-key-module_card_"] [data-testid="stPageLink"] a {{
                position: static !important;
            }}
            .st-key-tour_module_grid [class*="st-key-module_card_"] [data-testid="stPageLink"] a::after {{
                content: "";
                position: absolute;
                inset: 0;
                z-index: 1;
                cursor: pointer;
            }}
            </style>
            """,
            unsafe_allow_html=True,
        )
        with st.container(key="tour_module_grid"):
            st.subheader("Jump into a module", anchor="jump-into-a-module")
            st.caption("Pick a benchmark module to explore public results or submit a run of your own.")
            st.caption(_GRAPHICAL_ABSTRACT_DISCLAIMER)

            submission_data = get_module_submission_data()
            modules_by_category = get_all_modules()
            for category in MODULE_CATEGORIES:
                modules = [m for m in modules_by_category.get(category, []) if m.release_stage != "archived"]
                if not modules:
                    continue
                st.subheader(f"{category} modules", divider="gray", anchor=False)
                for pair in _chunked(modules, 2):
                    cols = st.columns(2, border=True)
                    for col, module in zip(cols, pair):
                        with col, st.container(key=f"module_card_{module.path}"):
                            st.image(_module_graphical_abstract(module), use_container_width=True)

                            with st.container(horizontal=True, gap="small"):
                                type_tag = _module_type_tag(module.keywords)
                                if type_tag:
                                    st.badge(type_tag, color="violet")
                                instrument = _module_instrument(module.keywords)
                                if instrument:
                                    st.badge(instrument, icon=":material/precision_manufacturing:", color="gray")
                                acquisition = _module_acquisition(module.keywords)
                                if acquisition:
                                    st.badge(acquisition, color="yellow")
                                badge_color = _BADGE_COLOR_BY_STAGE.get(module.release_stage)
                                if badge_color:
                                    st.badge(module.release_stage.upper(), color=badge_color)

                            friendly_title = module.homepage_title or module.label
                            st.page_link(
                                module.file_path,
                                label=f"**{friendly_title}**",
                                icon=":material/arrow_forward:",
                            )
                            st.caption(module.documentation_description or _MODULE_CARD_FALLBACK_DESCRIPTION)

                            tool_counts = submission_data.get(module.results_repo, {})
                            with st.container(horizontal=True, gap="medium"):
                                st.caption(f":material/build: {len(tool_counts)} workflows supported")
                                st.caption(f":material/scatter_plot: {sum(tool_counts.values())} datapoints submitted")

    @staticmethod
    def _get_monthly_visits():
        """
        Get monthly visits or a status message when tracking is not configured.

        Returns
        -------
        int or str
            The visit count, or a status message if tracking is not configured.
        """
        secrets = st.secrets
        has_tracking_config = (
            "tracking" in secrets
            and "matomo_endpoint" in secrets["tracking"]
            and "matomo_idsite" in secrets["tracking"]
            and "matomo_token" in secrets["tracking"]
        )
        if not has_tracking_config:
            return "not configured"
        return get_monthly_visits(
            secrets["tracking"]["matomo_endpoint"],
            secrets["tracking"]["matomo_token"],
            secrets["tracking"]["matomo_idsite"],
        )

    def _render_stats(self):
        """Render the homepage platform statistics cards."""
        stats = [
            (
                f"{_ICON_DIR}/module.svg",
                "Active modules",
                get_n_modules(),
                "Modules with a public benchmark you can explore or submit to today.",
                "https://proteobench.readthedocs.io/en/stable/modules/",
            ),
            (
                f"{_ICON_DIR}/module-construction.svg",
                "In development",
                get_n_modules_proposed(),
                "Modules currently in discussion or under active development.",
                "https://github.com/orgs/Proteobench/discussions",
            ),
            (
                f"{_ICON_DIR}/workflow-run.svg",
                "Supported workflows",
                get_n_supported_tools(),
                "Software tools with parameter parsing support in ProteoBench.",
                "https://proteobench.readthedocs.io/en/stable/concepts/parameter-parsing/",
            ),
            (
                f"{_ICON_DIR}/scatter-plot.svg",
                "Submitted points",
                get_n_submitted_points(),
                "Public benchmark runs submitted by the community so far.",
                "https://proteobench.cubimed.rub.de/datasets/",
            ),
            (
                f"{_ICON_DIR}/user.svg",
                "Monthly visits",
                self._get_monthly_visits(),
                "Visits to the ProteoBench web server over the last 30 days.",
                None,
            ),
        ]
        # Same "stretch an overlay anchor over the whole card" trick used for the
        # module quicklinks above, adapted to a plain <a> (these are external
        # links, not st.page_link targets).
        st.markdown(
            """
            <style>
            .st-key-tour_stats_area [class*="st-key-stat_card_"] {
                position: relative;
            }
            .st-key-tour_stats_area [class*="st-key-stat_card_"] .stElementContainer:has(.stat-card-link) {
                position: static !important;
            }
            .st-key-tour_stats_area [class*="st-key-stat_card_"] .stat-card-link {
                position: absolute;
                inset: 0;
                z-index: 1;
                cursor: pointer;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )
        with st.container(key="tour_stats_area"):
            st.subheader("Platform at a glance", anchor=False)
            with st.container(horizontal=True):
                for icon, title, value, help_text, url in stats:
                    slug = title.lower().replace(" ", "_")
                    with st.container(border=True, key=f"stat_card_{slug}"):
                        st.image(icon, width=48)
                        st.metric(title, value, help=help_text)
                        if url:
                            st.markdown(
                                f'<a class="stat-card-link" href="{url}" target="_blank" '
                                f'rel="noopener noreferrer" aria-label="{title}"></a>',
                                unsafe_allow_html=True,
                            )

    @staticmethod
    def _render_submissions_chart():
        """Render submissions per module and show tool details for a selected bar."""
        with st.container(key="tour_submissions_chart", border=True):
            st.subheader("Submissions per module", anchor=False)
            st.caption("Click a bar to see the breakdown of tools used for that module.")
            bar_fig, tool_data = build_submissions_figure()
            if bar_fig is None:
                st.info("Submission data is currently unavailable.")
                return

            event = st.plotly_chart(
                bar_fig,
                use_container_width=True,
                on_select="rerun",
                selection_mode="points",
                key="submissions_chart",
            )

            # Show pie chart in a dialog popup when a bar is clicked
            selection = event.get("selection", {}) if event else {}
            points = selection.get("points", [])
            if points:
                module_title = points[0].get("x")
                if module_title and module_title in tool_data and tool_data[module_title]:
                    _show_tool_breakdown(module_title, tool_data[module_title])

    @staticmethod
    def _render_next_submission():
        """Render the "What should I submit next?" box below the submissions chart."""
        try:
            recs = all_module_recommendations()
        except Exception:
            recs = []
        render_home_box(recs)

    @staticmethod
    def _handle_tour_start():
        """Start the homepage tour when requested or opted into by the user."""
        if Tour is None:
            return
        tour = Tour(
            get_homepage_tour_steps(),
            key=_HOME_TOUR_KEY,
            show_progress=True,
            animate=True,
            overlay_opacity=0.75,
            one_time_tour=False,
        )
        if st.session_state.pop("start_home_tour", False):
            # Manual button: always start regardless of opt-in.
            st.session_state["_home_tour_in_progress"] = True
            tour.start()
        elif "_tour_opted_in" in st.session_state and "_tour_auto_home" not in st.session_state:
            # User has made a decision and auto-start has not been handled yet.
            st.session_state["_tour_auto_home"] = True
            if st.session_state["_tour_opted_in"] is True:
                st.session_state["_home_tour_in_progress"] = True
                tour.start()
            # Opted out: mark handled, do not start.

        st.space("medium")

        # Sign-in banner + leaderboard section
        from pages.base_pages.utils.auth import render_signin_banner

        render_signin_banner()
        _render_leaderboard()


def _render_leaderboard():
    """Render the top submitters leaderboard section."""
    from pages.base_pages.utils.leaderboard import get_leaderboard_data

    try:
        leaderboard = get_leaderboard_data()
    except RuntimeError:
        st.caption("The submitter leaderboard is temporarily unavailable.")
        return

    if leaderboard.empty:
        return

    # Same accent hues as the "Open source" / "Community-curated" / "FAIR & AI-ready"
    # badges in the hero section, tinted rather than solid so the bars stay as muted
    # as the rest of the page instead of reading as a separate, louder widget.
    with st.container(key="tour_leaderboard", border=True):
        st.subheader("Top Submitters", anchor=False)
        st.caption("Users who have submitted benchmark runs while signed in with GitHub or ORCID.")

        # Pagination
        page_size = 7
        total = len(leaderboard)
        total_pages = max(1, (total + page_size - 1) // page_size)

        if "leaderboard_page" not in st.session_state:
            st.session_state["leaderboard_page"] = 0

        page = st.session_state["leaderboard_page"]
        start = page * page_size
        end = min(start + page_size, total)
        page_data = leaderboard.iloc[start:end]

        max_subs = leaderboard["submissions"].max()
        medals = {1: "\U0001f947", 2: "\U0001f948", 3: "\U0001f949"}
        bar_colors = {1: "rgba(154,93,255,0.55)", 2: "rgba(28,131,255,0.45)", 3: "rgba(33,195,84,0.45)"}

        for i, row in zip(range(start + 1, end + 1), page_data.itertuples()):
            medal = medals.get(i, f"#{i}")
            color = bar_colors.get(i, "rgba(49,51,63,0.15)")
            bar_pct = max(int((row.submissions / max_subs) * 100), 15) if max_subs else 15
            provider_icon = "GitHub" if row.submitter_provider == "github" else "ORCID"

            st.markdown(
                f'<div style="background:linear-gradient(90deg, {color} {bar_pct}%, #eef1f4 {bar_pct}%);'
                f"border-radius:10px;padding:12px 18px;margin-bottom:6px;"
                f'display:flex;align-items:center;justify-content:space-between;">'
                f'<div style="display:flex;align-items:center;gap:12px;">'
                f'<span style="font-size:1.6rem;">{medal}</span>'
                f'<div><span style="font-weight:700;font-size:1.05rem;">{row.submitter_name}</span>'
                f'<br><span style="font-size:0.75rem;color:rgba(49,51,63,0.6);">{provider_icon}</span></div>'
                f"</div>"
                f'<span style="font-weight:700;font-size:1.1rem;color:#314159;">{row.submissions}</span>'
                f"</div>",
                unsafe_allow_html=True,
            )

        # Navigation buttons
        if total_pages > 1:
            nav_left, nav_center, nav_right = st.columns([1, 2, 1])
            with nav_left:
                if st.button("\u25c0 Previous", disabled=(page == 0), key="lb_prev"):
                    st.session_state["leaderboard_page"] = page - 1
                    st.rerun()
            with nav_center:
                st.markdown(
                    f'<div style="text-align:center;padding-top:6px;color:rgba(49,51,63,0.6);">'
                    f"Page {page + 1} of {total_pages}</div>",
                    unsafe_allow_html=True,
                )
            with nav_right:
                if st.button("Next \u25b6", disabled=(page >= total_pages - 1), key="lb_next"):
                    st.session_state["leaderboard_page"] = page + 1
                    st.rerun()


if __name__ == "__main__":
    StreamlitPageHome()
