"""
layouts/node_compare.py — Node Comparison tab.

Side-by-side comparison of two cluster nodes to identify configuration
and status differences.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from components.ui_helpers import page_banner, styled_dropdown
from config import NV_CARD_STYLE, NV_HEADER_STYLE

tab_node_compare = html.Div([
    page_banner(
        "Node Comparison",
        "Compare two cluster nodes side-by-side for configuration and status differences.",
        icon="\u2696",   # ⚖
        icon_color="#1abc9c",
    ),

    # ── Node selectors and Compare button ────────────────────────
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

    # ── Results area ─────────────────────────────────────────────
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

    # ── Radar chart area ─────────────────────────────────────────
    dbc.Card([
        dbc.CardHeader("Metric Radar", style=NV_HEADER_STYLE),
        dbc.CardBody([
            dcc.Graph(id="node-compare-radar",
                      config={"displayModeBar": False}),
        ], style={"padding": "4px"}),
    ], id="node-compare-radar-card",
       style={**NV_CARD_STYLE, "display": "none"}),

    html.Br(),

    # ── Diff table area ──────────────────────────────────────────
    dbc.Card([
        dbc.CardHeader("Field-by-Field Diff", style=NV_HEADER_STYLE),
        dbc.CardBody(
            id="node-compare-diff-table",
            style={"padding": "0"},
        ),
    ], id="node-compare-diff-card",
       style={**NV_CARD_STYLE, "display": "none"}),

    html.Br(),

    # ── Status badges area ───────────────────────────────────────
    html.Div(id="node-compare-badges", style={"display": "none"}),

], id="tab-node-compare", style={"display": "none"})
