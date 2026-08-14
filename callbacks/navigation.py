"""
Tab navigation + sidebar toggle + lazy tab rendering callbacks.

The tab-switch logic runs entirely in the browser via
``app.clientside_callback`` so it is **never blocked** by slow
server-side callbacks (SSH, file I/O, etc.).  This is the single
most impactful fix for the "dashboard hangs on tab switch" issue.

Non-overview tabs start as empty ``html.Div`` placeholders and are
populated on first access by ``_lazy_render_tab``.  This cuts the
initial DOM from ~1 200 components to ~180 and the layout JSON from
193 KB to ~25 KB, dramatically reducing first-paint time.
"""
from __future__ import annotations

import json
import logging

import dash
from dash import Input, Output, State, no_update

from app import app

logger = logging.getLogger(__name__)

_NAV_BASE   = {"fontSize": "0.84rem", "padding": "7px 16px 7px 20px"}
_ACTIVE_STY = {**_NAV_BASE, "color": "#d1d9e2"}
_INACT_STY  = {**_NAV_BASE, "color": "#8da8c4"}

_TAB_MAP = {
    "nav-overview":           "overview",
    "nav-stress":             "stress",
    "nav-hardware":           "hardware",
    "nav-checklist":          "checklist",
    "nav-benchmarks":         "benchmarks",
    "nav-grafana":            "grafana",
    "nav-compare":            "compare",
    "nav-history":            "history",
    "nav-telemetry":          "telemetry",
    "nav-setup":              "setup",
}
_LABELS = {
    "overview":            "Overview",
    "stress":              "Stress Testing",
    "hardware":            "Hardware",
    "checklist":           "Pre-Install Checklist",
    "benchmarks":          "Benchmarks",
    "grafana":             "Grafana Monitoring",
    "compare":             "Compare",
    "history":             "Job History",
    "telemetry":           "MARCE Telemetry",
    "setup":               "Configuration",
}
_TABS = ["setup", "checklist", "overview", "stress",
         "hardware", "benchmarks", "grafana",
         "compare", "history", "telemetry"]


# ── Clientside tab-switch callback ──────────────────────────────────────
#
# Runs entirely in the browser — zero server round-trips, so it can
# never be blocked by SSH/file-I/O in other callbacks.

_TAB_MAP_JS = json.dumps(_TAB_MAP)
_LABELS_JS = json.dumps(_LABELS)
_TABS_JS = json.dumps(_TABS)
_ACTIVE_JS = json.dumps(_ACTIVE_STY)
_INACTIVE_JS = json.dumps(_INACT_STY)

_NUM_TABS = len(_TABS)

_JS_SWITCH_TAB = (
    "function() {\n"
    "    var args = Array.prototype.slice.call(arguments);\n"
    "    var nClicks = args.slice(0, " + str(_NUM_TABS) + ");\n"
    "    var currentTab = args[" + str(_NUM_TABS) + "];\n"
    "    var TAB_MAP = " + _TAB_MAP_JS + ";\n"
    "    var LABELS  = " + _LABELS_JS + ";\n"
    "    var TABS    = " + _TABS_JS + ";\n"
    "    var ACTIVE  = " + _ACTIVE_JS + ";\n"
    "    var INACTIVE = " + _INACTIVE_JS + ";\n"
    "    var triggered = '';\n"
    "    if (dash_clientside.callback_context.triggered.length > 0) {\n"
    "        triggered = dash_clientside.callback_context.triggered[0].prop_id.split('.')[0];\n"
    "    }\n"
    "    var active = TAB_MAP[triggered] || currentTab || 'overview';\n"
    "    var show = {'display': 'block'};\n"
    "    var hide = {'display': 'none'};\n"
    "    var result = [];\n"
    "    for (var i = 0; i < TABS.length; i++) { result.push(TABS[i] === active ? show : hide); }\n"
    "    for (var i = 0; i < TABS.length; i++) { result.push(TABS[i] === active); }\n"
    "    for (var i = 0; i < TABS.length; i++) { result.push(TABS[i] === active ? ACTIVE : INACTIVE); }\n"
    "    result.push(LABELS[active] || 'Overview');\n"
    "    result.push(active);\n"
    "    return result;\n"
    "}"
)

# Build Output/Input lists dynamically from _TABS so ordering can never
# drift out of sync with the JS that iterates over the same list.
_tab_style_outputs = [Output(f"tab-{t}", "style") for t in _TABS]
_nav_active_outputs = [Output(f"nav-{t}", "active") for t in _TABS]
_nav_style_outputs = [Output(f"nav-{t}", "style") for t in _TABS]
_nav_click_inputs = [Input(f"nav-{t}", "n_clicks") for t in _TABS]

app.clientside_callback(
    _JS_SWITCH_TAB,
    _tab_style_outputs
    + _nav_active_outputs
    + _nav_style_outputs
    + [Output("header-section-label", "children"), Output("active-tab", "data")],
    _nav_click_inputs,
    State("active-tab", "data"),
    prevent_initial_call=False,
)


# ── Lazy tab rendering ──────────────────────────────────────────────────
#
# Each non-overview tab starts as an empty <div>.  The first time a user
# navigates to it we import the layout module, extract .children, and
# push them into the DOM.  Subsequent visits are pure CSS toggle (no
# server call).

# Lazy tabs — order must match the Output list below.
_LAZY_TABS = [
    "stress", "hardware", "benchmarks", "checklist",
    "grafana", "compare", "history", "telemetry", "setup",
]

# Map tab name → (module_path, attribute_name)
_TAB_IMPORT_MAP: dict[str, tuple[str, str]] = {
    "stress":     ("layouts.stress_test",       "tab_stress"),
    "hardware":   ("layouts.hardware",          "tab_hardware"),
    "benchmarks": ("layouts.benchmarks",        "tab_benchmarks"),
    "checklist":  ("layouts.pre_install",       "tab_checklist"),
    "grafana":    ("layouts.grafana_dashboard", "tab_grafana"),
    "compare":    ("layouts.compare",           "tab_compare"),
    "history":    ("layouts.history",           "tab_history"),
    "telemetry":  ("layouts.telemetry",         "tab_telemetry"),
    "setup":      ("layouts.setup",             "setup_layout"),
}


def _load_tab_children(tab_name: str):
    """Import a tab layout module and return the component's children."""
    import importlib
    mod_path, attr = _TAB_IMPORT_MAP[tab_name]
    mod = importlib.import_module(mod_path)
    component = getattr(mod, attr)
    return component.children


@app.callback(
    [Output("rendered-tabs", "data")]
    + [Output(f"tab-{t}", "children") for t in _LAZY_TABS],
    Input("active-tab", "data"),
    State("rendered-tabs", "data"),
    prevent_initial_call=True,
)
def _lazy_render_tab(active_tab: str, rendered: list[str]):
    """Populate a tab's children the first time the user navigates to it."""
    if active_tab == "overview" or active_tab in rendered:
        raise dash.exceptions.PreventUpdate

    if active_tab not in _TAB_IMPORT_MAP:
        raise dash.exceptions.PreventUpdate

    logger.info("Lazy-rendering tab: %s", active_tab)
    children = _load_tab_children(active_tab)
    new_rendered = rendered + [active_tab]

    # Build output tuple: rendered-tabs store + one children output per lazy tab
    outputs: list = [new_rendered]
    for t in _LAZY_TABS:
        outputs.append(children if t == active_tab else no_update)
    return tuple(outputs)


# ── Sidebar toggle ──────────────────────────────────────────────────────

@app.callback(
    Output("sidebar-state", "data"),
    Output("sidebar", "className"),
    Input("sidebar-toggle-btn", "n_clicks"),
    State("sidebar-state", "data"),
    prevent_initial_call=True,
)
def toggle_sidebar(n_clicks: int, current_state: str) -> tuple[str, str]:
    """Toggle sidebar between expanded and collapsed states."""
    if not n_clicks:
        raise dash.exceptions.PreventUpdate
    new_state = "collapsed" if current_state == "expanded" else "expanded"
    class_name = "sidebar-collapsed" if new_state == "collapsed" else ""
    return new_state, class_name
