"""
layouts/compare.py — Unified Compare tab.

Combines Benchmark Comparison and Node Comparison into a single tab
with internal sub-tabs, so only one sidebar entry is needed.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from components.ui_helpers import page_banner, styled_dropdown
from config import NV_CARD_STYLE, NV_HEADER_STYLE

# ── Benchmark comparison options ──────────────────────────────────────

_BENCH_TYPES = [
    {"label": "Stress Test (CPU/Disk/Memory)", "value": "stress"},
    {"label": "STREAM Memory Bandwidth", "value": "stream"},
    {"label": "HPL LINPACK", "value": "hpl"},
]

# ── Sub-tab: Benchmark Comparison ─────────────────────────────────────

_benchmark_content = html.Div([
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
                dbc.Button("Compare", id="btn-compare", color="primary",
                           className="w-100"),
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
], style={"padding": "12px 0"})

# ── Sub-tab: Node Comparison ──────────────────────────────────────────

_node_content = html.Div([
    dbc.Row([
        dbc.Col([
            html.Label("Node A", className="text-muted small"),
            styled_dropdown(
                id="compare-node-a",
                placeholder="Select Node A...",
                clearable=False,
            ),
        ], md=4),
        dbc.Col([
            html.Label("Node B", className="text-muted small"),
            styled_dropdown(
                id="compare-node-b",
                placeholder="Select Node B...",
                clearable=False,
            ),
        ], md=4),
        dbc.Col([
            html.Label("\u00a0", className="small"),  # spacer
            html.Div([
                dbc.Button(
                    ["\u2696 Compare Nodes"],
                    id="btn-node-compare",
                    color="primary",
                    className="w-100",
                ),
            ]),
        ], md=3),
    ], className="mb-4"),

    dcc.Loading(
        id="loading-node-compare",
        type="circle",
        color="#FF9900",
        children=[
            html.Div(id="node-compare-results", children=[
                html.P(
                    "Select two nodes and click Compare.",
                    className="text-muted text-center py-5",
                ),
            ]),
        ],
    ),

    # Radar chart
    dbc.Card([
        dbc.CardHeader("Metric Radar", style=NV_HEADER_STYLE),
        dbc.CardBody([
            dcc.Graph(id="node-compare-radar",
                      config={"displayModeBar": False}),
        ], style={"padding": "4px"}),
    ], id="node-compare-radar-card",
       style={**NV_CARD_STYLE, "display": "none"}),

    html.Br(),

    # Diff table
    dbc.Card([
        dbc.CardHeader("Field-by-Field Diff", style=NV_HEADER_STYLE),
        dbc.CardBody(
            id="node-compare-diff-table",
            style={"padding": "0"},
        ),
    ], id="node-compare-diff-card",
       style={**NV_CARD_STYLE, "display": "none"}),

    html.Br(),

    # Status badges
    html.Div(id="node-compare-badges", style={"display": "none"}),
], style={"padding": "12px 0"})

# ── Unified tab ───────────────────────────────────────────────────────

tab_compare = html.Div([
    page_banner(
        "Compare",
        "Benchmark regression detection and node-level configuration diffs.",
        icon="\u21D4", icon_color="#3498db",
    ),

    dbc.Tabs([
        dbc.Tab(_benchmark_content, label="Benchmarks",
                tab_id="subtab-benchmarks",
                label_style={"color": "#8da8c4"},
                active_label_style={"color": "#d1d9e2", "fontWeight": "600"}),
        dbc.Tab(_node_content, label="Nodes",
                tab_id="subtab-nodes",
                label_style={"color": "#8da8c4"},
                active_label_style={"color": "#d1d9e2", "fontWeight": "600"}),
    ], id="compare-subtabs", active_tab="subtab-benchmarks",
       className="mb-3"),
], id="tab-compare", style={"display": "none"})
