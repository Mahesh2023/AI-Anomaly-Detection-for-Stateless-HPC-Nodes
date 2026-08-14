"""
Root layout: wires sidebar, header, and all tab panels into the page shell.

Non-overview tabs start as empty placeholders and are populated on first
access via the lazy-render callback in ``callbacks/navigation.py``.
This cuts the initial DOM from ~1 200 components to ~180, dramatically
reducing first-paint time.
"""
from __future__ import annotations

from dash import dcc, html

from components.header import header_bar
from components.sidebar import sidebar, sidebar_store
from config import ACCENT, CARD_BORDER, DARK_BG
from layouts.alerts import alert_panel
from layouts.overview import tab_overview

# ── Empty placeholder for every non-overview tab ──────────────────────
_HIDE = {"display": "none"}

tab_layout = html.Div([
    sidebar,
    header_bar,
    sidebar_store,
    dcc.Location(id="url"),
    dcc.Store(id="selected-node", data=None),
    dcc.Store(id="active-tab", data="overview"),
    dcc.Store(id="anomaly-mode", data=False),
    dcc.Store(id="event-log-store", data=[]),
    dcc.Interval(id="health-poll-interval", interval=3000, disabled=True, n_intervals=0),
    dcc.Interval(id="auto-refresh", interval=10_000, n_intervals=0),
    dcc.Store(id="timeseries-store",
              data={"timestamps": [], "cpu": {}, "mem": {}, "load": {}}),
    dcc.Store(id="alert-check-ts", data=0),
    dcc.Store(id="alert-clear-trigger", data=0),
    # Shared cluster status store — single SSH call feeds all consumers
    dcc.Store(id="cluster-status-store", data=None),
    # Track which tabs have been lazily rendered
    dcc.Store(id="rendered-tabs", data=["overview"]),

    # Alert overlay panel
    alert_panel,

    # Main content area (right of sidebar)
    html.Div([
        tab_overview,
        html.Div(id="tab-stress",      style=_HIDE),
        html.Div(id="tab-hardware",    style=_HIDE),
        html.Div(id="tab-benchmarks",  style=_HIDE),
        html.Div(id="tab-checklist",   style=_HIDE),
        html.Div(id="tab-grafana",     style=_HIDE),
        html.Div(id="tab-compare",     style=_HIDE),
        html.Div(id="tab-history",     style=_HIDE),
        html.Div(id="tab-telemetry",   style=_HIDE),
        html.Div(id="tab-setup",       style=_HIDE),

        # Footer
        html.Div([
            html.Div([
                html.Span("❖ ", style={"color": ACCENT, "fontSize": "0.85rem"}),
                html.Span("HPC Cluster Management Console",
                          style={"color": "#4a6480", "fontSize": "0.75rem",
                                 "fontWeight": "600"}),
            ]),
            html.Div([
                html.Span("HPC Cluster Monitoring", style={"color": "#2d4a6b"}),
                html.Span("  ·  ", style={"color": "#1f3148"}),
                html.Span("Stress Benchmarking", style={"color": "#2d4a6b"}),
                html.Span("  ·  ", style={"color": "#1f3148"}),
                html.Span("TinyLlama AI Predictions", style={"color": "#2d4a6b"}),
                html.Span("  ·  ", style={"color": "#1f3148"}),
                html.Span("Anomaly Simulation", style={"color": "#2d4a6b"}),
            ], style={"fontSize": "0.7rem", "marginTop": "5px"}),
        ], style={
            "textAlign": "center", "padding": "20px 0", "marginTop": "24px",
            "borderTop": f"1px solid {CARD_BORDER}",
        }),
    ], id="main-content", style={
        "marginLeft": "215px",
        "padding": "16px 20px",
        "backgroundColor": DARK_BG,
        "minHeight": "100vh",
    }),
], style={"backgroundColor": DARK_BG})
