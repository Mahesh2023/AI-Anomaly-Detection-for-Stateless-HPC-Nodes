"""
layouts/comparison.py — Benchmark Comparison tab.

Side-by-side comparison of two benchmark runs to detect regressions.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from components.ui_helpers import page_banner

# Constants
_BENCH_TYPES = [
    {"label": "Stress Test (CPU/Disk/Memory)", "value": "stress"},
    {"label": "STREAM Memory Bandwidth", "value": "stream"},
    {"label": "HPL LINPACK", "value": "hpl"},
]

tab_comparison = html.Div([
    page_banner(
        "Benchmark Comparison",
        "Compare two benchmark runs side-by-side to detect performance regressions across nodes.",
        icon="\u21D4", icon_color="#3498db",
    ),

    dbc.Row([
        dbc.Col([
            html.Label("Benchmark Type", className="text-muted small"),
            dcc.Dropdown(id="compare-bench-type", options=_BENCH_TYPES,
                        value="stress", clearable=False,
                        style={"backgroundColor": "#192537", "color": "#d1d9e2"}),
        ], md=3),
        dbc.Col([
            html.Label("Run A (Baseline)", className="text-muted small"),
            dcc.Dropdown(id="compare-run-a", placeholder="Select baseline run...",
                        style={"backgroundColor": "#192537", "color": "#d1d9e2"}),
        ], md=3),
        dbc.Col([
            html.Label("Run B (Current)", className="text-muted small"),
            dcc.Dropdown(id="compare-run-b", placeholder="Select current run...",
                        style={"backgroundColor": "#192537", "color": "#d1d9e2"}),
        ], md=3),
        dbc.Col([
            html.Label("\u00a0", className="small"),  # spacer
            html.Div([
                dbc.Button("Compare", id="btn-compare", color="primary", className="w-100"),
            ]),
        ], md=2),
    ], className="mb-4"),

    dcc.Loading(
        id="loading-comparison",
        type="circle",
        color="#FF9900",
        children=[
            html.Div(id="compare-results", children=[
                html.P("Select two runs and click Compare.",
                       className="text-muted text-center py-5"),
            ]),
        ],
    ),
    dcc.Download(id="compare-download"),
], id="tab-comparison", style={"display": "none"})
