"""
Layout for the InfiniBand Network tab.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from components.ui_helpers import page_banner
from config import NV_CARD_STYLE, NV_HEADER_STYLE

tab_network = html.Div([
    page_banner(
        "InfiniBand Network",
        "Pre-flight fabric validation on all nodes · pairwise perftest benchmarks.",
        icon="⬢", icon_color="#9b59b6",
    ),

    html.Div(id="network-last-updated", className="text-muted small text-end mb-2"),

    dbc.Row([
        dbc.Col([
            html.Div([
                html.Span("", className="live-dot"),
                html.Span("InfiniBand Network Testing",
                          style={"fontSize": "0.88rem", "fontWeight": "700",
                                 "color": "#8da8c4", "textTransform": "uppercase",
                                 "letterSpacing": "0.06em"}),
            ]),
        ], md=5),
        dbc.Col([
            dbc.Button("🔍 Validate IB Fabric (All Nodes)", id="btn-run-ib-validation",
                       size="sm", className="me-2",
                       style={"backgroundColor": "#1a2f1a", "border": "1px solid #2ecc71",
                              "color": "#2ecc71", "fontWeight": "600",
                              "borderRadius": "4px", "fontSize": "0.8rem"}),
            dbc.Button("▶ Run IB Perftest", id="btn-submit-perftest", size="sm",
                       className="me-2",
                       style={"backgroundColor": "#2d1f4e", "border": "1px solid #6a3fa0",
                              "color": "#b07ee8", "fontWeight": "600",
                              "borderRadius": "4px", "fontSize": "0.8rem"}),
            html.Span(id="perftest-submit-status",
                      style={"color": "#6a8aaa", "fontSize": "0.8rem"}),
        ], md=7, style={"textAlign": "right"}),
    ], className="mb-3 align-items-center"),

    dbc.Card([
        dbc.CardHeader([
            html.Span("🔍 ", style={"marginRight": "4px"}),
            html.Span("IB Pre-Flight Validation — All Nodes", style={"fontWeight": "600"}),
            html.Span(" — port state · IPoIB MTU · SM · RDMA links · firmware",
                      style={"color": "#4a6480", "fontSize": "0.78rem", "marginLeft": "8px"}),
        ], style={**NV_HEADER_STYLE, "borderLeft": "3px solid #2ecc71"}),
        dbc.CardBody([
            html.Div(id="ib-validation-status",
                     style={"color": "#4a6480", "fontSize": "0.83rem", "marginBottom": "8px"}),
            html.Div(id="ib-validation-results"),
        ], style={"padding": "12px"}),
    ], style=NV_CARD_STYLE, className="mb-3"),

    dbc.Card([
        dbc.CardHeader("IB Node Discovery",
                       style={**NV_HEADER_STYLE, "borderLeft": "3px solid #9b59b6"}),
        dbc.CardBody(id="perftest-node-discovery", style={"fontSize": "0.85rem"}),
    ], style=NV_CARD_STYLE, className="mb-3"),

    dbc.Row([
        dbc.Col([dbc.Card([
            dbc.CardHeader("IB Write Bandwidth (Gb/s)", style=NV_HEADER_STYLE),
            dbc.CardBody([dcc.Graph(id="perftest-write-bw-chart",
                                    config={"displayModeBar": False})]),
        ], style=NV_CARD_STYLE)], md=6),
        dbc.Col([dbc.Card([
            dbc.CardHeader("IB Read Bandwidth (Gb/s)", style=NV_HEADER_STYLE),
            dbc.CardBody([dcc.Graph(id="perftest-read-bw-chart",
                                    config={"displayModeBar": False})]),
        ], style=NV_CARD_STYLE)], md=6),
    ], className="mb-3 g-2"),

    dbc.Row([
        dbc.Col([dbc.Card([
            dbc.CardHeader("Pairwise Bandwidth Heatmap",
                           style={**NV_HEADER_STYLE, "borderLeft": "3px solid #9b59b6"}),
            dbc.CardBody([dcc.Graph(id="perftest-heatmap",
                                    config={"displayModeBar": False})]),
        ], style=NV_CARD_STYLE)], md=12),
    ], className="mb-3 g-2"),

    dbc.Card([
        dbc.CardHeader("Perftest Results Summary", style=NV_HEADER_STYLE),
        dbc.CardBody(id="perftest-results-body", style={"fontSize": "0.85rem"}),
    ], style=NV_CARD_STYLE, className="mb-3"),

    dcc.Interval(id="perftest-poll-interval",      interval=5000, disabled=True),
    dcc.Interval(id="ib-validation-poll-interval", interval=3000, disabled=True),
], id="tab-network", style={"display": "none"})
