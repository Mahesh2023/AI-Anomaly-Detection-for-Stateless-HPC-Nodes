"""
layouts/history.py — Job History Timeline tab.

Interactive Plotly timeline showing past health check jobs, color-coded by
result status, with a summary table and click-to-inspect detail panel.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from components.ui_helpers import page_banner
from config import ACCENT, NV_CARD_STYLE, NV_HEADER_STYLE

# ── Styles ───────────────────────────────────────────────────────────────

_DROPDOWN_STYLE = {
    "backgroundColor": "#192537",
    "color": "#d1d9e2",
    "border": "1px solid #213a52",
}

# ── Layout ───────────────────────────────────────────────────────────────

tab_history = html.Div([
    page_banner(
        "Job History Timeline",
        "Browse past health check jobs, visualise status over time, "
        "and drill into individual job results.",
        icon="\U0001F4C5", icon_color="#3498db",
    ),

    # ── Date range filter ────────────────────────────────────────
    dbc.Row([
        dbc.Col([
            html.Label("Date Range", className="text-muted small"),
            dcc.DatePickerRange(
                id="history-date-range",
                display_format="YYYY-MM-DD",
                start_date_placeholder_text="Start date",
                end_date_placeholder_text="End date",
                style={"width": "100%"},
            ),
        ], md=5),
        dbc.Col([
            html.Label("\u00a0", className="small"),
            html.Div([
                dbc.Button(
                    "Refresh", id="btn-history-refresh",
                    color="primary", size="sm", className="me-2",
                ),
                dbc.Button(
                    "Clear Filter", id="btn-history-clear",
                    color="secondary", size="sm", outline=True,
                ),
            ]),
        ], md=4, className="d-flex align-items-end"),
    ], className="mb-3"),

    # ── Timeline chart ───────────────────────────────────────────
    dbc.Card([
        dbc.CardHeader("Health Check Timeline", style=NV_HEADER_STYLE),
        dbc.CardBody([
            dcc.Graph(
                id="history-timeline-chart",
                config={"displayModeBar": False},
                style={"height": "340px"},
            ),
        ], style={"padding": "4px"}),
    ], style=NV_CARD_STYLE, className="mb-3"),

    # ── Summary table ────────────────────────────────────────────
    dbc.Card([
        dbc.CardHeader("Job Summary", style=NV_HEADER_STYLE),
        dbc.CardBody([
            html.Div(id="history-summary-table", style={
                "maxHeight": "320px", "overflowY": "auto",
            }),
        ], style={"padding": "0"}),
    ], style=NV_CARD_STYLE, className="mb-3"),

    # ── Job detail panel (populated on click) ────────────────────
    dbc.Card([
        dbc.CardHeader([
            html.Span("\U0001F50D ", style={"marginRight": "6px"}),
            "Job Details",
        ], style=NV_HEADER_STYLE),
        dbc.CardBody(
            id="history-detail-panel",
            children=[
                html.P(
                    "Click a bar on the timeline to view job details.",
                    className="text-muted text-center py-4",
                ),
            ],
            style={"padding": "12px"},
        ),
    ], style={**NV_CARD_STYLE, "borderLeft": f"3px solid {ACCENT}"}),

], id="tab-history", style={"display": "none"})
