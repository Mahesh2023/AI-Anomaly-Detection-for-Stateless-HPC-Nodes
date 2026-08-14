"""
layouts/hardware.py — Unified Hardware tab.

Combines BMC / Firmware and Compute & Memory into a single tab
with internal sub-tabs, so only one sidebar entry is needed.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from components.ui_helpers import page_banner
from config import NV_CARD_STYLE, NV_HEADER_STYLE

# ── Sub-tab: BMC / Firmware ───────────────────────────────────────────

_bmc_content = html.Div([
    # Action row
    dbc.Row([
        dbc.Col([
            dbc.Button([html.Span("⚙ "), "Collect BMC Inventory"], id="btn-collect-bmc",
                       style={"backgroundColor": "#0f2f2a", "border": "1px solid #1a6b5e",
                              "color": "#1abc9c", "fontWeight": "600",
                              "borderRadius": "4px", "fontSize": "0.84rem"},
                       className="me-3"),
            dbc.Spinner(html.Span(id="bmc-collect-status", className="text-muted"),
                        size="sm", color="info", type="border",
                        spinner_class_name="ms-2"),
        ], width="auto"),
        dbc.Col([
            html.Span(id="bmc-last-updated",
                      style={"color": "#4a6480", "fontSize": "0.8rem"}),
        ], width="auto", className="ms-auto d-flex align-items-center"),
    ], className="mb-3", align="center"),
    dcc.Interval(id="bmc-poll-interval", interval=5000, disabled=True),

    # Summary cards row
    dbc.Row(id="bmc-summary-cards", className="mb-3 g-2"),

    # System inventory table
    dbc.Row([
        dbc.Col([dbc.Card([
            dbc.CardHeader([
                html.Span("⚙ ", style={"color": "#1abc9c"}),
                html.Span("Node Inventory — iDRAC / Redfish", style={"fontWeight": "600"}),
            ], style=NV_HEADER_STYLE),
            dbc.CardBody(id="bmc-inventory-table",
                         style={"padding": "0", "overflowX": "auto"}),
        ], style=NV_CARD_STYLE)], md=12),
    ], className="mb-3 g-2"),

    # Firmware versions + Health issues
    dbc.Row([
        dbc.Col([dbc.Card([
            dbc.CardHeader([
                html.Span("Firmware Versions Across Nodes", style={"fontWeight": "600"}),
            ], style=NV_HEADER_STYLE),
            dbc.CardBody(id="bmc-firmware-table",
                         style={"padding": "0", "maxHeight": "400px", "overflowY": "auto"}),
        ], style=NV_CARD_STYLE)], md=7),
        dbc.Col([dbc.Card([
            dbc.CardHeader([
                html.Span("Health Issues & Recommendations", style={"fontWeight": "600"}),
            ], style={**NV_HEADER_STYLE, "borderLeft": "3px solid #e74c3c"}),
            dbc.CardBody(id="bmc-health-issues",
                         style={"maxHeight": "400px", "overflowY": "auto",
                                "padding": "10px"}),
        ], style=NV_CARD_STYLE)], md=5),
    ], className="mb-3 g-2"),

    # Per-node firmware detail
    dbc.Row([
        dbc.Col([dbc.Card([
            dbc.CardHeader([
                html.Span("Detailed Firmware Inventory", style={"fontWeight": "600"}),
            ], style=NV_HEADER_STYLE),
            dbc.CardBody(id="bmc-firmware-detail",
                         style={"padding": "0", "maxHeight": "500px", "overflowY": "auto"}),
        ], style=NV_CARD_STYLE)], md=12),
    ], className="g-2"),
], style={"padding": "12px 0"})

# ── Sub-tab: Compute & Memory ─────────────────────────────────────────

_resources_content = html.Div([
    dbc.Card([
        dbc.CardBody(id="node-summary-table", style={"padding": "0"}),
    ], style=NV_CARD_STYLE, className="mb-3"),

    dbc.Row([
        dbc.Col([dbc.Card([
            dbc.CardHeader("Memory Utilization — Live", style=NV_HEADER_STYLE),
            dbc.CardBody([dcc.Graph(id="mem-bar",
                                    config={"displayModeBar": False})]),
        ], style=NV_CARD_STYLE)], md=6),
        dbc.Col([dbc.Card([
            dbc.CardHeader("CPU Load — Live", style=NV_HEADER_STYLE),
            dbc.CardBody([dcc.Graph(id="loadavg-chart",
                                    config={"displayModeBar": False})]),
        ], style=NV_CARD_STYLE)], md=6),
    ], className="g-2"),
], style={"padding": "12px 0"})

# ── Unified tab ───────────────────────────────────────────────────────

tab_hardware = html.Div([
    page_banner(
        "Hardware",
        "BMC/iDRAC firmware inventory, health status, and compute resource utilization.",
        icon="⚙", icon_color="#1abc9c",
    ),

    dbc.Tabs([
        dbc.Tab(_bmc_content, label="BMC / Firmware",
                tab_id="subtab-bmc",
                label_style={"color": "#8da8c4"},
                active_label_style={"color": "#d1d9e2", "fontWeight": "600"}),
        dbc.Tab(_resources_content, label="Compute & Memory",
                tab_id="subtab-resources",
                label_style={"color": "#8da8c4"},
                active_label_style={"color": "#d1d9e2", "fontWeight": "600"}),
    ], id="hardware-subtabs", active_tab="subtab-bmc",
       className="mb-3"),
], id="tab-hardware", style={"display": "none"})
