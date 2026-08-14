"""
Callbacks for the Pre-Install Checklist tab.
"""
from __future__ import annotations

import json
import logging
import threading
from typing import Any

logger = logging.getLogger(__name__)

import dash
import dash_bootstrap_components as dbc
from dash import Input, Output, State, html

import state
from app import app
from checks import run_phase1_checks, run_phase2_checks
from components.ui_helpers import skeleton_loading
from config import CARD_BORDER, NV_CARD_STYLE, NV_HEADER_STYLE, NVIDIA_GREEN
from settings import OUTPUTS_DIR
from validate_omnia_prereqs import run_all_checks as _run_omnia_checks

# Phase label constants (duplicated from checks for rendering)
_PHASE_LABELS = {
    "btn-run-phase1": "Phase 1: BMC & Head Node",
    "btn-run-phase2": "Phase 2: Compute Nodes",
    "btn-run-checklist": "All Checks",
}


def _render_checklist_results(results: dict[str, Any],
                               phase_label: str | None = None) -> html.Div:
    """Build Dash components from a validation results dict."""
    sections = results.get("sections", [])
    summary  = results.get("summary",  {})

    badge_style = {"fontSize": "0.85rem", "marginRight": "8px", "padding": "4px 10px"}
    summary_row = html.Div([
        dbc.Badge(f"{summary.get('pass', 0)} Pass",  color="success",   style=badge_style),
        dbc.Badge(f"{summary.get('fail', 0)} Fail",  color="danger",    style=badge_style),
        dbc.Badge(f"{summary.get('warn', 0)} Warn",  color="warning",   style=badge_style),
        dbc.Badge(f"{summary.get('skip', 0)} Skip",  color="secondary", style=badge_style),
        html.Span(f"  Total: {summary.get('total', 0)} checks",
                  style={"color": "#4a6480", "fontSize": "0.8rem"}),
    ], style={"marginBottom": "12px"})

    status_colors = {"pass": NVIDIA_GREEN, "fail": "#e74c3c",
                     "warn": "#f39c12",    "skip": "#3d5a78"}
    status_icons  = {"pass": "✓", "fail": "✗", "warn": "⚠", "skip": "⏭"}

    cards = []
    for sec in sections:
        rows       = []
        sec_pass   = sum(1 for it in sec["items"] if it["status"] == "pass")
        sec_total  = len(sec["items"])
        for it in sec["items"]:
            color  = status_colors.get(it["status"], "#888")
            icon   = status_icons.get(it["status"],  "?")
            detail = it.get("detail", "")
            _td    = {"padding": "6px 8px"}
            rows.append(html.Tr([
                html.Td(
                    html.Span(icon, style={"color": color, "fontWeight": "700",
                                           "fontSize": "1rem"}),
                    style={"width": "30px", "textAlign": "center", "padding": "6px"},
                ),
                html.Td(html.Span(it["name"],
                                   style={"color": "#c8d4e0", "fontSize": "0.83rem"}),
                        style=_td),
                html.Td(html.Span(detail,
                                   style={"color": "#4a6480", "fontSize": "0.78rem"}),
                        style=_td),
            ], style={"borderBottom": f"1px solid {CARD_BORDER}"}))

        header_badge_color = ("success" if sec_pass == sec_total else
                               "danger"  if sec_pass < sec_total // 2 else "warning")
        card = dbc.Card([
            dbc.CardHeader([
                html.Span(sec["title"], style={"fontWeight": "600"}),
                dbc.Badge(f"{sec_pass}/{sec_total}", color=header_badge_color,
                          style={"marginLeft": "10px", "fontSize": "0.75rem"}),
            ], style=NV_HEADER_STYLE),
            dbc.CardBody(
                dbc.Table([html.Tbody(rows)], bordered=False, hover=True, size="sm",
                          style={"backgroundColor": "transparent", "color": "#c8d4e0",
                                 "marginBottom": 0}),
                style={"padding": "0"},
            ),
        ], style=NV_CARD_STYLE, className="mb-3")
        cards.append(card)

    rows_layout = []
    for i in range(0, len(cards), 2):
        cols = [dbc.Col(cards[i], md=6)]
        if i + 1 < len(cards):
            cols.append(dbc.Col(cards[i + 1], md=6))
        rows_layout.append(dbc.Row(cols, className="g-2 mb-2"))

    ts = results.get("timestamp", "")
    header_children = []
    if phase_label:
        header_children.append(html.Div(
            phase_label,
            style={"color": "#4fc3f7", "fontWeight": "700", "fontSize": "1rem",
                   "marginBottom": "6px", "padding": "6px 12px",
                   "backgroundColor": "#1a1a2e", "borderRadius": "6px",
                   "display": "inline-block"},
        ))
    header_children.append(html.Div(f"Validation completed at {ts}",
                 style={"color": "#3d5a78", "fontSize": "0.75rem",
                        "marginBottom": "8px"}))
    return html.Div([
        *header_children,
        summary_row,
        *rows_layout,
    ])


# ── Submit validation ────────────────────────────────────────────

@app.callback(
    [
        Output("checklist-status",    "children"),
        Output("checklist-poll-interval", "disabled"),
        Output("checklist-job-state", "data"),
    ],
    [Input("btn-run-checklist", "n_clicks"),
     Input("btn-run-phase1", "n_clicks"),
     Input("btn-run-phase2", "n_clicks")],
    prevent_initial_call=True,
)
def submit_checklist_validation(n_all: int | None = None,
                                 n_phase1: int | None = None,
                                 n_phase2: int | None = None) -> tuple[Any, bool, dict[str, str]]:
    try:
        ctx = dash.callback_context
        trigger = ctx.triggered[0]["prop_id"].split(".")[0] if ctx.triggered else ""
    except dash.exceptions.MissingCallbackContextException:
        trigger = "btn-run-checklist"  # Default to all checks when called outside callback

    # Determine which checks to run
    if trigger == "btn-run-phase1":
        runner = run_phase1_checks
        label = _PHASE_LABELS["btn-run-phase1"]
    elif trigger == "btn-run-phase2":
        runner = run_phase2_checks
        label = _PHASE_LABELS["btn-run-phase2"]
    else:
        runner = _run_omnia_checks
        label = _PHASE_LABELS["btn-run-checklist"]

    with state.checklist_lock:
        if state.checklist_state.get("status") == "running":
            return (
                html.Span("Validation already running...", className="loading-status"),
                False,
                {"status": "running"},
            )
        state.checklist_state.update({"status": "running",
                                       "results": None, "error": None,
                                       "phase_label": label})

    def _run():
        try:
            results = runner()
            out_path = OUTPUTS_DIR / "preinstall_checklist.json"
            out_path.parent.mkdir(exist_ok=True)
            out_path.write_text(json.dumps(results, indent=2))
            with state.checklist_lock:
                state.checklist_state.update({"status": "done",
                                               "results": results, "error": None})
        except Exception as e:
            with state.checklist_lock:
                state.checklist_state.update({"status": "error",
                                               "results": None, "error": str(e)})

    threading.Thread(target=_run, daemon=True).start()
    return (
        html.Span(f"Running {label} checks...", className="loading-status"),
        False,
        {"status": "running"},
    )


# ── Poll checklist status ────────────────────────────────────────

@app.callback(
    [
        Output("checklist-status",       "children", allow_duplicate=True),
        Output("checklist-poll-interval","disabled", allow_duplicate=True),
        Output("checklist-results",      "children"),
        Output("checklist-summary",      "children"),
        Output("checklist-job-state",    "data",     allow_duplicate=True),
    ],
    Input("checklist-poll-interval", "n_intervals"),
    State("checklist-job-state",     "data"),
    prevent_initial_call=True,
)
def poll_checklist_status(n_intervals: int | None, job_state: dict[str, str] | None) -> tuple[Any, bool, Any, Any, dict[str, str]]:
    with state.checklist_lock:
        st = state.checklist_state.copy()

    if st.get("status") == "running":
        return (
            html.Span("Running validation checks...", className="loading-status"),
            False,
            skeleton_loading("Running pre-install checks across cluster...",
                             bar_color="", num_lines=6),
            "",
            {"status": "running"},
        )

    if st.get("status") == "done" and st.get("results"):
        results = st["results"]
        s       = results.get("summary", {})
        phase_label = st.get("phase_label")
        label_prefix = f" ({phase_label})" if phase_label else ""
        status_text = html.Span(
            f"Validation complete{label_prefix}: {s.get('pass',0)} pass, "
            f"{s.get('fail',0)} fail, {s.get('warn',0)} warn",
            style={"color": NVIDIA_GREEN},
        )
        rendered    = _render_checklist_results(results, phase_label=phase_label)
        summary_div = html.Div([
            dbc.Badge(f"{s.get('pass',0)} Pass", color="success",
                      style={"fontSize": "0.8rem", "marginRight": "6px"}),
            dbc.Badge(f"{s.get('fail',0)} Fail", color="danger",
                      style={"fontSize": "0.8rem", "marginRight": "6px"}),
            dbc.Badge(f"{s.get('warn',0)} Warn", color="warning",
                      style={"fontSize": "0.8rem", "marginRight": "6px"}),
        ])
        return status_text, True, rendered, summary_div, {"status": "done"}

    if st.get("status") == "error":
        return (
            html.Span(f"Validation failed: {st.get('error','unknown')}",
                      style={"color": "#e74c3c"}),
            True,
            html.P(f"Error: {st.get('error')}", style={"color": "#e74c3c", "padding": "20px"}),
            "",
            {"status": "error"},
        )

    return dash.no_update, True, dash.no_update, dash.no_update, dash.no_update
