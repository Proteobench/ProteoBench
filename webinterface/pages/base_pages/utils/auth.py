"""
Optional OAuth authentication for ProteoBench submitter identification.

Supports GitHub and ORCID as identity providers. Authentication is entirely
optional -- the application works fully without it. When configured (via
secrets.toml) and the user chooses to sign in, their identity is stored in
a cookie and automatically attached to public submissions.

Sign-in is available from every page. On the Home page it sits in the hero
button row, next to "Take a guided tour" / "Browse modules" / "Documentation" /
"GitHub"; on module pages it sits next to the "Module documentation" /
"Download input files" buttons at the top of each tab. Because an OAuth
sign-in requires a full-page redirect to the identity provider, the sign-in
links open in a **new browser tab**: the tab the user is working in keeps its
Streamlit session (uploaded files, computed results) fully intact. The signed-in
identity is persisted to a browser cookie, so once sign-in completes in the new
tab the working tab picks it up on its next interaction. This requires
``use_cookies = true`` (and a ``cookie_secret``) in ``secrets.toml``; without
cookies enabled the sign-in cannot propagate back to the working tab.
"""

import base64
import hashlib
import logging
import re
import secrets
import time
from urllib.parse import urlencode, urlsplit

import requests
import streamlit as st

logger = logging.getLogger(__name__)

# Session state key for the authenticated user
_AUTH_USER_KEY = "auth_user"
# Set by sign_out() so the cookie deletion happens on the next run (see sign_out).
_PENDING_SIGNOUT_KEY = "auth_pending_signout"
# Set by handle_oauth_callback() on a successful sign-in. Marks this browser tab as
# having been opened solely to complete the OAuth redirect, so Home can show a
# "you can close this tab" banner (see render_oauth_success_banner).
_OAUTH_JUST_COMPLETED_KEY = "auth_oauth_completed_this_tab"

# OAuth authorization codes already exchanged, process-wide (single-use guard).
# See handle_oauth_callback: prevents a code being exchanged twice across reruns
# or a reconnected session, which the provider would reject as invalid/expired.
_HANDLED_CODES: set = set()

# Cookie settings
_COOKIE_NAME = "pb_auth"
_COOKIE_MAX_AGE_DAYS = 30

# GitHub OAuth endpoints
_GITHUB_AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
_GITHUB_TOKEN_URL = "https://github.com/login/oauth/access_token"
_GITHUB_USER_URL = "https://api.github.com/user"

# ORCID OAuth endpoints (public API)
_ORCID_AUTHORIZE_URL = "https://orcid.org/oauth/authorize"
_ORCID_TOKEN_URL = "https://orcid.org/oauth/token"


# ---------------------------------------------------------------------------
# Configuration helpers
# ---------------------------------------------------------------------------


def is_auth_configured() -> bool:
    """
    Check whether any OAuth provider is configured in secrets.

    Returns
    -------
    bool
        Whether any provider is available.
    """
    return _is_github_configured() or _is_orcid_configured()


def _is_github_configured() -> bool:
    """
    Check the GitHub provider configuration.

    Returns
    -------
    bool
        Whether a GitHub client ID is present.
    """
    return "auth" in st.secrets and "github" in st.secrets["auth"] and "client_id" in st.secrets["auth"]["github"]


def _is_orcid_configured() -> bool:
    """
    Check the ORCID provider configuration.

    Returns
    -------
    bool
        Whether an ORCID client ID is present.
    """
    return "auth" in st.secrets and "orcid" in st.secrets["auth"] and "client_id" in st.secrets["auth"]["orcid"]


def _is_cookie_enabled() -> bool:
    """
    Check if cookie-based session persistence is enabled.

    Returns
    -------
    bool
        Whether persistence is enabled and a signing key is available.
    """
    try:
        return bool(st.secrets["auth"].get("use_cookies", False)) and bool(st.secrets["auth"].get("cookie_secret", ""))
    except (KeyError, FileNotFoundError):
        return False


# ---------------------------------------------------------------------------
# Cookie helpers
# ---------------------------------------------------------------------------


def _get_cookie_secret() -> str:
    """
    Read the key used to sign and verify the identity cookie.

    Returns
    -------
    str
        The configured signing key.
    """
    return st.secrets["auth"]["cookie_secret"]


def _cookie_options() -> dict:
    """
    Keep preview cookies on the app's own path on a shared portal.

    Returns
    -------
    dict
        Cookie path and secure flag for the current deployment.
    """
    redirect = urlsplit(_get_redirect_uri())
    return {"path": redirect.path or "/", "secure": redirect.scheme == "https"}


def _save_user_cookie(user: dict) -> None:
    """
    Save user info to a signed JWT cookie.

    Parameters
    ----------
    user : dict
        Authenticated submitter profile.
    """
    if not _is_cookie_enabled():
        return
    try:
        import jwt
        from extra_streamlit_components import CookieManager

        lifetime = _COOKIE_MAX_AGE_DAYS * 86400
        token = jwt.encode({**user, "exp": int(time.time()) + lifetime}, _get_cookie_secret(), algorithm="HS256")
        # Distinct component key per operation: save, restore and delete may all
        # run within a single script rerun (e.g. restore + save on the OAuth
        # callback), and reusing one key would raise a Streamlit duplicate-key error.
        manager = CookieManager(key="pb_cookie_save")
        manager.set(_COOKIE_NAME, token, max_age=lifetime, **_cookie_options())
    except Exception as e:
        logger.debug(f"Could not save auth cookie: {e}")


# The iframe-based CookieManager caches its initial read. Watch just our
# identity cookie so an already-open upload tab sees the callback tab's write.
_watch_identity = st.components.v2.component(
    "pb_identity",
    js="""
    export default function({data, setStateValue}) {
        const prefix = data.name + "=";
        let previous = data.previous;
        const check = () => {
            const cookie = document.cookie.split("; ").find(item => item.startsWith(prefix));
            const token = cookie ? cookie.slice(prefix.length) : "";
            if (token !== previous) {
                previous = token;
                setStateValue("token", token);
            }
        };
        check();
        const timer = setInterval(check, 2000);
        return () => clearInterval(timer);
    }
    """,
)


def _restore_user_from_cookie(key_suffix: str) -> None:
    """
    Observe identity changes without rerunning uploads or result plots.

    Parameters
    ----------
    key_suffix : str
        Unique suffix for this tab’s component keys.
    """
    if not _is_cookie_enabled():
        return

    import jwt

    key = f"pb_cookie_restore{key_suffix}"
    previous = st.session_state.get(key, {}).get("token", "")
    current = _watch_identity(key=key, data={"name": _COOKIE_NAME, "previous": previous}, on_token_change=None)
    token = current.get("token")
    if token is None:
        return
    before = get_current_user()
    try:
        user = jwt.decode(token, _get_cookie_secret(), algorithms=["HS256"])
    except jwt.InvalidTokenError:
        st.session_state.pop(_AUTH_USER_KEY, None)
        st.session_state.pop(_OAUTH_JUST_COMPLETED_KEY, None)
    else:
        user.pop("exp", None)
        st.session_state[_AUTH_USER_KEY] = user
    # Home has sign-in banners outside the fragment. Only refresh that page.
    if key_suffix == "_home" and before != get_current_user():
        st.rerun()


def _delete_user_cookie() -> None:
    """Delete the auth cookie."""
    if not _is_cookie_enabled():
        return
    try:
        from extra_streamlit_components import CookieManager

        manager = CookieManager(key="pb_cookie_delete")
        # CookieManager.delete always targets "/", even for a subpath deployment.
        manager.set(_COOKIE_NAME, "", max_age=0, key="pb_expire_auth", **_cookie_options())
    except Exception as e:
        logger.debug(f"Could not delete auth cookie: {e}")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def get_current_user() -> dict | None:
    """
    Return the current authenticated user info, or None if not signed in.

    Returns
    -------
    dict or None
        Dict with keys: ``provider``, ``id``, ``name``, ``avatar_url``.
    """
    return st.session_state.get(_AUTH_USER_KEY)


def sign_out() -> None:
    """
    Clear the in-session identity and request cookie deletion on the next run.

    The cookie is not deleted inline. Deleting it renders a ``CookieManager``
    component that must reach the browser, but the sign-out button triggers an
    immediate ``st.rerun()`` that would discard that render (so the cookie would
    survive and the user would be silently restored from it). Instead we flag the
    deletion and carry it out at the very start of the next run, before the cookie
    is read back (see ``_process_pending_signout``).
    """
    st.session_state.pop(_AUTH_USER_KEY, None)
    st.session_state.pop(_OAUTH_JUST_COMPLETED_KEY, None)
    if _is_cookie_enabled():
        st.session_state[_PENDING_SIGNOUT_KEY] = True
    else:
        _delete_user_cookie()


def _process_pending_signout() -> bool:
    """
    Delete the auth cookie if a sign-out was requested on the previous run.

    Returns
    -------
    bool
        True if a pending sign-out was handled (in which case the caller must
        skip restoring from the cookie this run, since the deletion has not yet
        reached the browser and a stale read would sign the user back in).
    """
    if not st.session_state.pop(_PENDING_SIGNOUT_KEY, False):
        return False
    _delete_user_cookie()
    return True


def _get_redirect_uri() -> str:
    """
    Return Home including the deployment prefix, omitting the current module.

    Returns
    -------
    str
        The callback URI used for both authorization and token exchange.
    """
    parsed = urlsplit(st.context.url or "")
    prefix = st.get_option("server.baseUrlPath").strip("/")
    origin = f"{parsed.scheme}://{parsed.netloc}"
    return f"{origin}/{prefix}/" if prefix else origin


# ---------------------------------------------------------------------------
# GitHub OAuth
# ---------------------------------------------------------------------------


def _github_auth_url(key_suffix: str) -> str:
    """
    Bind this sign-in to the browser across the two Streamlit tabs.

    Parameters
    ----------
    key_suffix : str
        Unique suffix for this tab’s component keys.

    Returns
    -------
    str
        The authorization URL with the browser’s state and PKCE challenge.
    """
    from extra_streamlit_components import CookieManager

    key = f"pb_github_flow{key_suffix}"
    flow = st.session_state.get(key)
    if not flow or time.monotonic() >= flow[2]:
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(32)
        st.session_state[key] = (state, verifier, time.monotonic() + 600)
    else:
        state, verifier, _ = flow
    # The callback runs in a new session. A cookie per random state lets
    # independent tabs complete different sign-ins without sharing a verifier.
    CookieManager(key=f"{key}_manager").set(
        f"pb_oauth_{state}", verifier, key=f"{key}_set", max_age=600, same_site="lax", **_cookie_options()
    )
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    params = {
        "client_id": st.secrets["auth"]["github"]["client_id"],
        "redirect_uri": _get_redirect_uri(),
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return f"{_GITHUB_AUTHORIZE_URL}?{urlencode(params)}"


def _exchange_github_code(code: str, verifier: str) -> dict | None:
    """
    Exchange GitHub authorization code for user profile.

    Parameters
    ----------
    code : str
        Single-use authorization code from the provider.
    verifier : str
        PKCE verifier from the originating browser.

    Returns
    -------
    dict or None
        The authenticated GitHub profile or None on failure.
    """
    try:
        resp = requests.post(
            _GITHUB_TOKEN_URL,
            data={
                "client_id": st.secrets["auth"]["github"]["client_id"],
                "client_secret": st.secrets["auth"]["github"]["client_secret"],
                "code": code,
                "code_verifier": verifier,
                "redirect_uri": _get_redirect_uri(),
            },
            headers={"Accept": "application/json"},
            timeout=10,
        )
        resp.raise_for_status()
        token_data = resp.json()
        access_token = token_data.get("access_token")
        if not access_token:
            logger.warning(
                "GitHub OAuth: no access_token in token response (keys=%s, error=%s)",
                list(token_data.keys()),
                token_data.get("error_description") or token_data.get("error"),
            )
            return None

        user_resp = requests.get(
            _GITHUB_USER_URL,
            headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
            timeout=10,
        )
        user_resp.raise_for_status()
        user_data = user_resp.json()

        return {
            "provider": "github",
            "id": user_data["login"],
            "name": user_data.get("name") or user_data["login"],
            "avatar_url": user_data.get("avatar_url"),
        }
    except requests.HTTPError as e:
        logger.error("GitHub OAuth HTTP error: %s", e)
        return None
    except Exception as e:
        logger.error(f"GitHub OAuth error: {e}")
        return None


# ---------------------------------------------------------------------------
# ORCID OAuth
# ---------------------------------------------------------------------------


def _orcid_auth_url() -> str:
    """
    Build the ORCID OAuth authorization URL.

    Returns
    -------
    str
        The ORCID authorization URL.
    """
    params = {
        "client_id": st.secrets["auth"]["orcid"]["client_id"],
        "response_type": "code",
        "scope": "/authenticate",
        "redirect_uri": _get_redirect_uri(),
        "state": "orcid",
    }
    return f"{_ORCID_AUTHORIZE_URL}?{urlencode(params)}"


def _exchange_orcid_code(code: str) -> dict | None:
    """
    Exchange ORCID authorization code for user profile.

    Parameters
    ----------
    code : str
        Single-use authorization code from the provider.

    Returns
    -------
    dict or None
        The ORCID profile or None on failure.
    """
    try:
        resp = requests.post(
            _ORCID_TOKEN_URL,
            data={
                "client_id": st.secrets["auth"]["orcid"]["client_id"],
                "client_secret": st.secrets["auth"]["orcid"]["client_secret"],
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": _get_redirect_uri(),
            },
            headers={"Accept": "application/json"},
            timeout=10,
        )
        resp.raise_for_status()
        token_data = resp.json()

        orcid_id = token_data.get("orcid")
        name = token_data.get("name")
        if not orcid_id:
            logger.warning(
                "ORCID OAuth: no orcid in token response (keys=%s, error=%s)",
                list(token_data.keys()),
                token_data.get("error_description") or token_data.get("error"),
            )
            return None

        return {
            "provider": "orcid",
            "id": orcid_id,
            "name": name or orcid_id,
            "avatar_url": None,
        }
    except requests.HTTPError as e:
        body = e.response.text[:500] if e.response is not None else ""
        logger.error("ORCID OAuth HTTP error: %s | body=%s", e, body)
        return None
    except Exception as e:
        logger.error(f"ORCID OAuth error: {e}")
        return None


# ---------------------------------------------------------------------------
# OAuth callback handling (runs on Home page after redirect)
# ---------------------------------------------------------------------------


def handle_oauth_callback() -> None:
    """
    Check for OAuth callback parameters and complete sign-in if present.

    An OAuth authorization code is single-use: exchanging it twice makes the
    provider reject the second attempt (GitHub: ``bad_verification_code``).
    ``_HANDLED_CODES`` guarantees each code is exchanged at most once in this
    process; any repeat just clears the URL and returns.

    IMPORTANT: this must run before any ``CookieManager`` component renders on the
    callback page (see ``handle_oauth_callback_if_pending``). Rendering a cookie
    component while the unexchanged ``?code=`` is still in the URL triggers a rerun that
    re-renders the sign-in (authorize) link, the browser re-hits the authorize
    endpoint, and GitHub invalidates the pending code before we can exchange it.
    """
    code = st.query_params.get("code")
    state = st.query_params.get("state")

    if get_current_user() is not None:
        # Already signed in: strip the leftover ``?code=...&state=...`` from the URL.
        if code or state:
            st.query_params.clear()
        return

    if not code or not state:
        st.query_params.clear()
        st.error("Incomplete sign-in. Please start again.")
        return

    if code in _HANDLED_CODES:
        logger.info("OAuth callback: authorization code already handled; not re-exchanging")
        st.query_params.clear()
        return
    if state == "orcid" and _is_orcid_configured():
        verifier = None
    elif _is_github_configured() and re.fullmatch(r"[A-Za-z0-9_-]{43}", state):
        verifier = st.context.cookies.get(f"pb_oauth_{state}")
        if not verifier:
            st.query_params.clear()
            st.error("Sign-in expired or cookies are blocked. Try again in the same browser.")
            return
    else:
        st.query_params.clear()
        st.error("Invalid sign-in request. Please start again.")
        return

    _HANDLED_CODES.add(code)
    # Bound the set: authorization codes are short-lived, so a hard cap is enough.
    if len(_HANDLED_CODES) > 256:
        _HANDLED_CODES.clear()
        _HANDLED_CODES.add(code)

    user = _exchange_github_code(code, verifier) if verifier else _exchange_orcid_code(code)
    st.query_params.clear()

    if user:
        logger.info("OAuth sign-in succeeded: provider=%s id=%s", user.get("provider"), user.get("id"))
        st.session_state[_AUTH_USER_KEY] = user
        st.session_state[_OAUTH_JUST_COMPLETED_KEY] = True
        _save_user_cookie(user)
        # Deliberately no st.rerun() here. Rerunning in the same run would discard
        # the CookieManager "set" delta before it reaches the browser, so the cookie
        # would never be written and cross-tab sign-in would silently fail. The
        # caller renders the signed-in badge on this same run (user is now set), the
        # cookie flushes to the browser at the end of the run.
    else:
        st.error("Sign-in failed. Please start again.")


# ---------------------------------------------------------------------------
# UI rendering
# ---------------------------------------------------------------------------

# The CookieManager component hides its own 0-height iframe via a sibling markdown block that
# contains nothing but a <style> tag. That sibling block still occupies normal
# block flow (and the default gap between stacked elements) inside the sign-in
# widget's own vertical stack, which visibly pushes the "Sign in" button down
# relative to the plain buttons next to it. Collapse any element-container that
# renders nothing but a <style> tag: a <style> tag's rules still apply
# document-wide even while its container is hidden, so this is safe everywhere.
_HIDE_STYLE_ONLY_MARKDOWN_CSS = (
    '<style>[data-testid="stElementContainer"]:has(> div.stMarkdown '
    '[data-testid="stMarkdownContainer"] > style) { display: none; }</style>'
)


def _fix_signin_widget_alignment() -> None:
    """Align the sign-in popover with the other header controls."""
    st.markdown(_HIDE_STYLE_ONLY_MARKDOWN_CSS, unsafe_allow_html=True)


def _render_user_badge(user: dict, key_suffix: str = "") -> None:
    """
    Render the signed-in user popover.

    No outer layout of its own -- the caller places it (e.g. inside a
    horizontal button row alongside other header buttons). ``key_suffix`` must
    be unique per call site within a single script run (e.g. per tab), since
    module-page headers render this once per tab.

    Parameters
    ----------
    user : dict
        Authenticated submitter profile.
    key_suffix : str
        Unique suffix for this tab’s component keys.
    """
    initials = "".join(w[0].upper() for w in user["name"].split() if w)[:2] or "?"
    popover_label = f":material/person: {initials}"

    with st.popover(popover_label, key=f"auth_user_popover{key_suffix}"):
        if user["avatar_url"]:
            st.image(user["avatar_url"], width=48)
        else:
            st.markdown(
                f'<div style="width:48px;height:48px;border-radius:50%;background:#4169E1;color:white;'
                f'display:flex;align-items:center;justify-content:center;font-size:1.2rem;font-weight:700;">'
                f"{initials}</div>",
                unsafe_allow_html=True,
            )
        st.markdown(f"**{user['name']}**")
        provider_label = "GitHub" if user["provider"] == "github" else "ORCID"
        st.caption(f"Signed in via {provider_label}")
        st.caption(f"ID: `{user['id']}`")
        if st.button("Sign out", key=f"auth_sign_out{key_suffix}"):
            sign_out()
            st.rerun()


def _signin_link(label: str, url: str) -> str:
    """
    Return HTML for a sign-in link styled as a button that opens in a new tab.

    ``st.link_button`` navigates the current tab, which would tear down the
    Streamlit session (and any in-progress work) of the page the user is on.
    A plain anchor with ``target="_blank"`` runs the OAuth redirect in a new
    tab instead, leaving the working tab untouched.

    Parameters
    ----------
    label : str
        Button text.
    url : str
        Provider authorization URL.

    Returns
    -------
    str
        The anchor element for the provider.
    """
    return (
        f'<a href="{url}" target="_blank" rel="noopener noreferrer" '
        'style="display:block;box-sizing:border-box;width:100%;text-align:center;'
        "padding:0.5rem 1rem;margin-bottom:0.4rem;border-radius:0.5rem;"
        "border:1px solid rgba(49,51,63,0.2);text-decoration:none;color:inherit;"
        f'font-weight:600;">{label}</a>'
    )


# Matches the popover trigger button regardless of key_suffix (Streamlit derives
# the wrapper class from the exact key, e.g. "st-key-auth_signin_popover_home").
_SIGNIN_BUTTON_CSS = """
<style>
[class*="st-key-auth_signin_popover"] [data-testid="stPopoverButton"] {
    background-color: #314159;
    border-color: #314159;
}
[class*="st-key-auth_signin_popover"] [data-testid="stPopoverButton"] * {
    color: #ffffff;
}
</style>
"""


def _render_signin_popover(key_suffix: str = "") -> None:
    """
    Render a sign-in popover.

    No outer layout of its own -- the caller places it (e.g. inside a
    horizontal button row alongside other header buttons). Available on every
    page. The sign-in links open in a new browser tab so the current tab's
    session state is preserved; the signed-in identity flows back via the
    shared auth cookie on the working tab's next interaction. ``key_suffix``
    must be unique per call site within a single script run (e.g. per tab),
    since module-page headers render this once per tab.

    Parameters
    ----------
    key_suffix : str
        Unique suffix for this tab’s component keys.
    """
    st.markdown(_SIGNIN_BUTTON_CSS, unsafe_allow_html=True)
    with st.popover("Sign in", key=f"auth_signin_popover{key_suffix}", on_change="rerun") as popover:
        if not popover.open:
            st.session_state.pop(f"pb_github_flow{key_suffix}", None)
            return
        links = []
        if _is_github_configured():
            links.append(_signin_link("Sign in with GitHub", _github_auth_url(key_suffix)))
        if _is_orcid_configured():
            links.append(_signin_link("Sign in with ORCID", _orcid_auth_url()))
        st.markdown("".join(links), unsafe_allow_html=True)
        st.caption(
            "Opens in a new tab. After signing in, return to this tab and continue "
            "where you left off; your session and any in-progress work are preserved."
        )


def render_auth_status(key_suffix: str = "") -> None:
    """
    Render the auth control inline in a module page's tab header.

    Call this inside the same horizontal button row as "Module documentation"
    / "Download input files" (see ``BaseStreamlitUI._render_tab_header``).
    Shows the signed-in user badge when signed in, or the sign-in popover when
    not. Sign-in is available here (not only on the Home page); the links open
    in a new tab so this page's session state is preserved, and the identity is
    restored from the shared cookie once sign-in completes.

    Each module page renders its tab header once per tab within the same
    script run, so ``key_suffix`` (e.g. the tab name) must be unique per call
    to avoid colliding widget keys across tabs.

    The actual rendering happens in ``_render_auth_status_fragment``, an
    auto-refreshing ``st.fragment``: it periodically re-checks the cookie and
    swaps the sign-in popover for the signed-in badge in place, so a sign-in
    completed in another tab appears here without the user having to click or
    navigate. Being a fragment, its periodic reruns are scoped to just this
    small widget and never touch the rest of the page (uploaded files,
    computed results, ...).

    Parameters
    ----------
    key_suffix : str
        Unique suffix for this tab’s component keys.
    """
    if not is_auth_configured():
        return

    _fix_signin_widget_alignment()
    _render_auth_status_fragment(key_suffix)


@st.fragment(run_every="5s")
def _render_auth_status_fragment(key_suffix: str) -> None:
    """
    Refresh the current module tab’s identity controls.

    Parameters
    ----------
    key_suffix : str
        Unique suffix for this tab’s component keys.
    """
    if not _process_pending_signout():
        _restore_user_from_cookie(key_suffix)

    user = get_current_user()
    if user:
        _render_user_badge(user, key_suffix=f"_module{key_suffix}")
    else:
        _render_signin_popover(key_suffix=f"_module{key_suffix}")


def handle_oauth_callback_if_pending() -> None:
    """
    Complete an in-flight OAuth callback (``?code=`` in the URL), if any.

    Must be called early in the Home page's script body -- BEFORE the hero
    section (which contains ``render_auth_home_widget`` and its
    ``CookieManager``) renders. Rendering a cookie component first triggers a
    rerun that re-renders the authorize link while the single-use code is
    still in the URL, causing the browser to re-hit authorize and the provider
    to invalidate the code before we can exchange it. See
    ``handle_oauth_callback`` for the exchange itself.
    """
    if not is_auth_configured():
        return
    if "code" in st.query_params:
        handle_oauth_callback()
    elif "error" in st.query_params and "state" in st.query_params:
        st.query_params.clear()
        st.info("Sign-in was cancelled or declined.")


def render_auth_home_widget() -> None:
    """
    Render the Home page's sign-in / signed-in-user control.

    Call this inside the hero CTA button row, alongside "Take a guided tour" /
    "Browse modules" / "Documentation" / "GitHub". Sets a flag for
    ``render_signin_banner`` if not signed in.

    ``handle_oauth_callback_if_pending`` must have already run earlier in the
    script (see its docstring for why).

    The actual rendering happens in ``_render_auth_home_fragment``, an
    auto-refreshing ``st.fragment``: it periodically re-checks the cookie so a
    sign-in completed in another tab appears here without the user having to
    click or navigate.
    """
    if not is_auth_configured():
        return

    _fix_signin_widget_alignment()
    _render_auth_home_fragment()


@st.fragment(run_every="5s")
def _render_auth_home_fragment() -> None:
    """Refresh the homepage sign-in controls."""
    if "code" not in st.query_params:
        if not _process_pending_signout():
            _restore_user_from_cookie("_home")

    user = get_current_user()

    if user:
        _render_user_badge(user, key_suffix="_home")
    else:
        _render_signin_popover(key_suffix="_home")
        st.session_state["_auth_show_signin_banner"] = True


def render_oauth_success_banner() -> None:
    """
    Render a "you can close this tab" banner at the top of the Home page.

    A sign-in click opens the identity provider in a new browser tab (so the tab
    the user was working in keeps its session), and that new tab lands back on
    the Home page once the provider redirects here. This tab exists only to
    complete the redirect, so show a banner telling the user they can close it
    once their other tab reflects the sign-in.

    Rendered as a banner on top of the normal Home page -- NOT as a page that
    replaces it. Replacing the full Home render with a minimal page broke the
    cookie write from reaching the browser (so the user's other tab never picked
    up the sign-in). Keeping the full render is what makes cross-tab reliable, so
    this only adds a message and changes nothing else about what renders.
    """
    if not st.session_state.get(_OAUTH_JUST_COMPLETED_KEY, False):
        return

    user = get_current_user()
    provider_label = "GitHub" if user and user.get("provider") == "github" else "ORCID"
    name = user.get("name") if user else None

    headline = f"You're signed in{f' as {name}' if name else ''} via {provider_label}." if user else "Sign-in complete."
    st.success(
        f"**{headline}** You can return to the tab you were working in -- it will show you "
        "signed in within a few seconds. You may need to move to another part of the website for the change to be reflected, but it should update automatically. You can safely close this tab.",
        icon=":material/check_circle:",
    )


def render_signin_banner() -> None:
    """
    Render the sign-in encouragement banner above the leaderboard.

    Call this right before the leaderboard section on the Home page.
    Only renders if the user is not signed in.
    """
    if not st.session_state.pop("_auth_show_signin_banner", False):
        return

    st.markdown(
        '<div style="background:linear-gradient(135deg, #e3f2fd, #f3e5f5);border-radius:10px;'
        'padding:14px 20px;margin-bottom:16px;">'
        '<span style="font-size:1.05rem;font-weight:600;">'
        "\U0001f3c6 Get recognized for your benchmark contributions!</span><br>"
        '<span style="font-size:0.85rem;color:#444;">'
        "Sign in to have your name appear on the "
        "leaderboard when you submit benchmark runs. It's optional, but helps "
        "the community identify contributors and allows maintainers to direct questions. "
        "Use the <b>Sign in</b> button above to get started."
        "</span></div>",
        unsafe_allow_html=True,
    )


def render_upload_tab_signin_reminder() -> None:
    """Remind anonymous uploaders that they can identify their submissions."""
    if not is_auth_configured():
        return

    if get_current_user() is not None:
        return

    st.info(
        "You are not signed in. You can use the "
        "**Sign in** button next to the module documentation link above to get on the "
        "leaderboard! It opens in a new tab, so your work on this page is preserved.",
        icon=":material/person_add:",
    )
