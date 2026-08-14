"""
Layout for the Cluster Overview tab.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from components.ui_helpers import page_banner
from config import ACCENT, NV_CARD_STYLE, NV_HEADER_STYLE, NVIDIA_GREEN

tab_overview = html.Div([
    page_banner(
        "Cluster Overview",
        "Real-time health, utilisation, and event monitoring across all HPC nodes.",
        icon="⬡", icon_color=ACCENT,
    ),

    html.Div(id="overview-last-updated", className="text-muted small text-end mb-2"),

    # Stat cards row
    dcc.Loading(
        id="loading-overview-cards",
        type="circle",
        color="#FF9900",
        children=[dbc.Row(id="overview-cards", className="mb-3 g-2")],
    ),

    # Hardware Health (BMC/iDRAC) — BCM-style integrated view
    dbc.Row([
        dbc.Col([dbc.Card([
            dbc.CardHeader([
                html.Span("⚙ ", style={"color": "#1abc9c"}),
                html.Span("Hardware Health — BMC / iDRAC", style={"fontWeight": "600"}),
            ], style=NV_HEADER_STYLE),
            dbc.CardBody(id="overview-hw-health",
                         style={"padding": "0"}),
        ], style=NV_CARD_STYLE)], md=7),
        dbc.Col([dbc.Card([
            dbc.CardHeader([
                html.Span("Firmware & Power", style={"fontWeight": "600"}),
            ], style=NV_HEADER_STYLE),
            dbc.CardBody(id="overview-fw-power",
                         style={"padding": "12px"}),
        ], style=NV_CARD_STYLE)], md=5),
    ], className="mb-3 g-2"),

    # Cluster Utilization Timeline + Event Log
    dbc.Row([
        dbc.Col([dbc.Card([
            dbc.CardHeader([
                html.Span("", className="live-dot"),
                html.Span("Cluster Utilization — Live", style={"fontWeight": "600"}),
            ], style=NV_HEADER_STYLE),
            dbc.CardBody([dcc.Graph(id="overview-utilization-chart",
                                     config={"displayModeBar": False})],
                         style={"padding": "4px"}),
        ], style=NV_CARD_STYLE)], md=7),
        dbc.Col([dbc.Card([
            dbc.CardHeader([
                html.Span("Event Log", style={"fontWeight": "600"}),
                html.Span(" ●", id="event-log-dot",
                          style={"color": NVIDIA_GREEN, "fontSize": "0.6rem",
                                 "marginLeft": "6px"}),
            ], style=NV_HEADER_STYLE),
            dbc.CardBody(id="overview-event-log",
                         style={"maxHeight": "250px", "overflowY": "auto",
                                "padding": "8px", "fontSize": "0.78rem"}),
        ], style=NV_CARD_STYLE)], md=5),
    ], className="mb-3 g-2"),

    # Node Status Grid + Health Checks
    dcc.Loading(
        id="loading-overview-node-status",
        type="circle",
        color="#FF9900",
        children=[
            dbc.Row([
                dbc.Col([dbc.Card([
                    dbc.CardHeader([
                        html.Span("Node Status", style={"fontWeight": "600"}),
                    ], style=NV_HEADER_STYLE),
                    dbc.CardBody(id="overview-node-status", style={"padding": "8px"}),
                ], style=NV_CARD_STYLE)], md=7),
                dbc.Col([dbc.Card([
                    dbc.CardHeader([
                        html.Span("Health Checks", style={"fontWeight": "600"}),
                    ], style=NV_HEADER_STYLE),
                    dbc.CardBody(id="overview-health-checks",
                                 style={"maxHeight": "320px", "overflowY": "auto",
                                        "padding": "0"}),
                ], style=NV_CARD_STYLE)], md=5),
            ], className="mb-3 g-2"),
        ],
    ),

    # Job Info + Health Pie + History
    dbc.Row([
        dbc.Col([dbc.Card([
            dbc.CardHeader("Latest Job Info", style=NV_HEADER_STYLE),
            dbc.CardBody(id="job-info-body", style={"padding": "12px"}),
        ], style=NV_CARD_STYLE)], md=4),
        dbc.Col([dbc.Card([
            dbc.CardHeader("Health Distribution", style=NV_HEADER_STYLE),
            dbc.CardBody([dcc.Graph(id="health-pie",
                                    config={"displayModeBar": False})], style={"padding": "4px"}),
        ], style=NV_CARD_STYLE)], md=4),
        dbc.Col([dbc.Card([
            dbc.CardHeader("Historical Jobs", style=NV_HEADER_STYLE),
            dbc.CardBody(id="history-body",
                         style={"maxHeight": "250px", "overflowY": "auto",
                                "padding": "12px"}),
        ], style=NV_CARD_STYLE)], md=4),
    ], className="mb-3 g-2"),
], id="tab-overview")


# ── Resources tab (Compute & Memory) ────────────────────────────────────

tab_resources = html.Div([
    page_banner(
        "Compute & Memory",
        "Per-node CPU load, memory utilisation, and resource summary table.",
        icon="▦", icon_color="#e67e22",
    ),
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
], id="tab-resources", style={"display": "none"})
