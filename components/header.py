"""
Top header bar and alert banner components.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import html

from components.cluster_info import build_cluster_badge
from config import ACCENT, CARD_BORDER, HEADER_BG
from layouts.alerts import alert_bell

alert_banner = html.Div(id="alert-banner", children=[], style={"display": "none"})

header_bar = html.Div([
    alert_banner,
    html.Div([
        dbc.Row([
            # Left: brand + breadcrumb
            dbc.Col([
                html.Div([
                    html.Span("❖ ", style={"color": ACCENT, "fontSize": "1rem",
                                           "verticalAlign": "middle"}),
                    html.Span("HPC Monitor",
                              style={"fontWeight": "700", "fontSize": "0.9rem",
                                     "color": "#e8eaed", "verticalAlign": "middle"}),
                    html.Span(" /", className="bc-sep"),
                    html.Span("Cluster",
                              style={"color": "#6a8aaa", "fontSize": "0.83rem",
                                     "verticalAlign": "middle"}),
                    html.Span(" /", className="bc-sep"),
                    html.Span("Overview", id="header-section-label",
                              style={"color": "#d1d9e2", "fontSize": "0.83rem",
                                     "fontWeight": "600", "verticalAlign": "middle"}),
                    build_cluster_badge(),
                ], style={"display": "flex", "alignItems": "center", "gap": "0px"}),
            ], width="auto"),
            # Right: action buttons + status
            dbc.Col([
                dbc.Button(
                    [html.Span("🧪 "), "Simulate Anomaly"],
                    id="btn-simulate-anomaly", size="sm", outline=True,
                    style={"borderColor": "#8b2500", "color": "#ff6b50",
                           "fontSize": "0.77rem", "fontWeight": "600",
                           "borderRadius": "4px", "padding": "4px 10px"},
                    className="me-2",
                ),
                dbc.Button(
                    "🩺 Health Check",
                    id="btn-run-healthcheck", size="sm",
                    style={"backgroundColor": "#1a3a5c", "border": "1px solid #2d6aad",
                           "color": "#539fe5", "fontWeight": "600",
                           "fontSize": "0.77rem", "borderRadius": "4px",
                           "padding": "4px 10px"},
                    className="me-2",
                ),
                dbc.Button(
                    "⟳ Refresh",
                    id="btn-refresh", size="sm",
                    style={"backgroundColor": ACCENT, "border": "none",
                           "color": "#111", "fontWeight": "700",
                           "fontSize": "0.77rem", "borderRadius": "4px",
                           "padding": "4px 12px"},
                    className="me-2",
                ),
                alert_bell,
                html.Span(id="healthcheck-status",
                          style={"color": "#6a8aaa", "fontSize": "0.77rem",
                                 "marginRight": "10px"}),
                html.Span(id="last-updated",
                          style={"color": "#4a6480", "fontSize": "0.77rem"}),
            ], width="auto", className="ms-auto d-flex align-items-center"),
        ], align="center", className="g-0"),
    ], style={"padding": "9px 20px"}),
], id="header-bar", style={
    "backgroundColor": HEADER_BG,
    "borderBottom": f"1px solid {CARD_BORDER}",
    "marginLeft": "215px",
    "boxShadow": "0 2px 8px rgba(0,0,0,0.4)",
})
