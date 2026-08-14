"""
Layout for the Pre-Install Checklist tab.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from components.ui_helpers import page_banner
from config import NVIDIA_GREEN

_PHASE_BANNER = html.Div([
    html.Div([
        html.Strong("Phase 1", style={"color": "#2ecc71"}),
        html.Span(" — BMC, BIOS, infrastructure, credentials, config files. ",
                  style={"color": "#b0b0b0"}),
        html.Strong("No OS required on compute nodes.", style={"color": "#4fc3f7"}),
    ], style={"marginBottom": "4px"}),
    html.Div([
        html.Strong("Phase 2", style={"color": "#f39c12"}),
        html.Span(" — Networking, software, hardware detection, pre-provisioning. ",
                  style={"color": "#b0b0b0"}),
        html.Strong("Requires OS + SSH on compute nodes.", style={"color": "#f39c12"}),
    ]),
], style={"backgroundColor": "#1a1a2e", "padding": "12px", "borderRadius": "8px",
          "marginBottom": "16px", "fontSize": "0.85rem"})

_BTN_STYLE = {
    "border": "none", "padding": "7px 20px", "borderRadius": "4px",
    "fontWeight": "700", "fontSize": "0.84rem", "marginRight": "10px",
}

tab_checklist = html.Div([
    page_banner(
        "Pre-Install Checklist",
        "Validate Omnia pre-installation prerequisites across all cluster nodes before deployment.",
        icon="✓", icon_color=NVIDIA_GREEN,
    ),
    _PHASE_BANNER,
    dbc.Row([
        dbc.Col([
            html.Div([
                dbc.Button(
                    "▶ Run All Checks",
                    id="btn-run-checklist",
                    color="warning",
                    style=_BTN_STYLE,
                ),
                dbc.Button(
                    "① Phase 1: BMC & Infrastructure",
                    id="btn-run-phase1",
                    color="success",
                    outline=True,
                    style=_BTN_STYLE,
                ),
                dbc.Button(
                    "② Phase 2: Compute Nodes",
                    id="btn-run-phase2",
                    color="info",
                    outline=True,
                    style=_BTN_STYLE,
                ),
                html.Span(id="checklist-status",
                          style={"color": "#6a8aaa", "fontSize": "0.84rem"}),
            ], style={"display": "flex", "alignItems": "center",
                      "flexWrap": "wrap", "gap": "4px", "marginBottom": "8px"}),
            html.Div(id="checklist-summary", style={"marginBottom": "12px"}),
        ]),
    ], className="mb-3"),
    dcc.Interval(id="checklist-poll-interval", interval=2000, n_intervals=0, disabled=True),
    dcc.Store(id="checklist-job-state", data={"status": "idle"}),
    html.Div(id="checklist-results", children=[
        html.P("Click 'Run All Checks' or choose a phase to validate Omnia pre-installation prerequisites.",
               style={"color": "#4a6480", "fontSize": "0.85rem", "padding": "20px"}),
    ]),
], id="tab-checklist", style={"display": "none"})
