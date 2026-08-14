"""
Left sidebar navigation component with responsive collapse support.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from config import ACCENT, CARD_BORDER, NVIDIA_GREEN, SIDEBAR_BG

_nav_item_style  = {"fontSize": "0.84rem", "padding": "7px 16px 7px 20px", "color": "#8da8c4"}
_nav_item_active = {"fontSize": "0.84rem", "padding": "7px 16px 7px 20px", "color": "#d1d9e2"}

# ── Sidebar state store ──────────────────────────────────────────────
sidebar_store = dcc.Store(id="sidebar-state", data="expanded")

sidebar = html.Div([
    # ── Brand ───────────────────────────────────────────────────
    html.Div([
        html.Div([
            html.Button("☰", id="sidebar-toggle-btn", n_clicks=0,
                        style={"background": "none", "border": "none",
                               "color": "#8da8c4", "fontSize": "1.1rem",
                               "cursor": "pointer", "padding": "0 8px 0 0",
                               "lineHeight": "1", "flexShrink": "0"}),
            html.Span("❖", style={"color": ACCENT, "fontSize": "1.3rem",
                                   "marginRight": "9px", "verticalAlign": "middle"}),
            html.Div([
                html.Div("HPC Monitor",
                         style={"fontWeight": "700", "fontSize": "0.93rem",
                                "color": "#e8eaed", "lineHeight": "1.3"}),
                html.Div("Cluster Management Console",
                         style={"fontSize": "0.65rem", "color": "#4a6480",
                                "fontWeight": "400", "letterSpacing": "0.02em"}),
            ], className="sidebar-brand-text",
               style={"display": "inline-block", "verticalAlign": "middle"}),
        ], style={"display": "flex", "alignItems": "center", "padding": "14px 16px 13px"}),
    ], style={"borderBottom": f"1px solid {CARD_BORDER}"}),

    # ── Navigation groups ────────────────────────────────────────
    html.Div([
        # SETUP (first — configure the cluster before operating it)
        html.Span("Setup", className="sidebar-section-label"),
        dbc.Nav([
            dbc.NavLink(
                [html.Span("⚙", style={"color": "#95a5a6", "marginRight": "9px",
                                       "fontSize": "0.9rem"}), "Configuration"],
                id="nav-setup", href="#", active=False, style=_nav_item_style,
            ),
            dbc.NavLink(
                [html.Span("✓", style={"color": NVIDIA_GREEN, "marginRight": "9px",
                                       "fontSize": "0.9rem"}), "Pre-Install Checklist"],
                id="nav-checklist", href="#", active=False, style=_nav_item_style,
            ),
        ], vertical=True, pills=True),

        html.Hr(className="sidebar-hr"),

        # CLUSTER
        html.Span("Cluster", className="sidebar-section-label"),
        dbc.Nav([
            dbc.NavLink(
                [html.Span("⬡", style={"color": ACCENT, "marginRight": "9px",
                                       "fontSize": "0.9rem"}), "Overview"],
                id="nav-overview", href="#", active=True, style=_nav_item_active,
            ),
            dbc.NavLink(
                [html.Span("⚙", style={"color": "#1abc9c", "marginRight": "9px",
                                       "fontSize": "0.9rem"}), "Hardware"],
                id="nav-hardware", href="#", active=False, style=_nav_item_style,
            ),
        ], vertical=True, pills=True),

        html.Hr(className="sidebar-hr"),

        # OPERATIONS
        html.Span("Operations", className="sidebar-section-label"),
        dbc.Nav([
            dbc.NavLink(
                [html.Span("◈", style={"color": "#f39c12", "marginRight": "9px",
                                       "fontSize": "0.9rem"}), "Stress Testing"],
                id="nav-stress", href="#", active=False, style=_nav_item_style,
            ),
            dbc.NavLink(
                [html.Span("▣", style={"color": NVIDIA_GREEN, "marginRight": "9px",
                                       "fontSize": "0.9rem"}), "Benchmarks"],
                id="nav-benchmarks", href="#", active=False, style=_nav_item_style,
            ),
            dbc.NavLink(
                [html.Span("\u21D4", style={"color": "#3498db", "marginRight": "9px",
                                       "fontSize": "0.9rem"}), "Compare"],
                id="nav-compare", href="#", active=False, style=_nav_item_style,
            ),
        ], vertical=True, pills=True),

        html.Hr(className="sidebar-hr"),

        # MONITORING
        html.Span("Monitoring", className="sidebar-section-label"),
        dbc.Nav([
            dbc.NavLink(
                [html.Span("📊", style={"marginRight": "9px",
                                       "fontSize": "0.9rem"}), "Grafana Dashboard"],
                id="nav-grafana", href="#", active=False, style=_nav_item_style,
            ),
            dbc.NavLink(
                [html.Span("\u2637", style={"color": "#1abc9c", "marginRight": "9px",
                                       "fontSize": "0.9rem"}), "Telemetry"],
                id="nav-telemetry", href="#", active=False, style=_nav_item_style,
            ),
            dbc.NavLink(
                [html.Span("\U0001F4C5", style={"color": "#3498db", "marginRight": "9px",
                                       "fontSize": "0.9rem"}), "Job History"],
                id="nav-history", href="#", active=False, style=_nav_item_style,
            ),
        ], vertical=True, pills=True),
    ], style={"flex": "1", "overflowY": "auto", "paddingBottom": "8px"}),

    # ── Footer cluster info ──────────────────────────────────────
    html.Div([
        html.Hr(className="sidebar-hr"),
        html.Div(id="sidebar-cluster-info",
                 style={"padding": "6px 16px 12px", "fontSize": "0.74rem",
                        "color": "#4a6480"}),
    ]),

    # ── Sidebar tooltips ─────────────────────────────────────────
    dbc.Tooltip("Cluster health overview, node status, and utilization timeline",
                target="nav-overview", placement="right"),
    dbc.Tooltip("CPU, memory, and disk stress testing",
                target="nav-stress", placement="right"),
    dbc.Tooltip("HPC benchmarks (HPL, HPCG, NCCL, OSU, STREAM, Sanity) and InfiniBand network testing",
                target="nav-benchmarks", placement="right"),
    dbc.Tooltip("Benchmark regression detection and node configuration diffs",
                target="nav-compare", placement="right"),
    dbc.Tooltip("BMC/iDRAC firmware inventory and compute resource monitoring",
                target="nav-hardware", placement="right"),
    dbc.Tooltip("Prometheus metrics and Grafana dashboard integration",
                target="nav-grafana", placement="right"),
    dbc.Tooltip("MARCE telemetry: 151 metrics from 7 collectors across 20 categories",
                target="nav-telemetry", placement="right"),
    dbc.Tooltip("Browse past health check jobs and drill into results",
                target="nav-history", placement="right"),
    dbc.Tooltip("Pre-deployment validation checklist (30+ checks)",
                target="nav-checklist", placement="right"),
    dbc.Tooltip("Cluster configuration and setup wizard",
                target="nav-setup", placement="right"),
], id="sidebar", style={
    "position": "fixed", "top": 0, "left": 0, "bottom": 0,
    "width": "215px", "backgroundColor": SIDEBAR_BG,
    "borderRight": f"1px solid {CARD_BORDER}",
    "display": "flex", "flexDirection": "column",
    "zIndex": 1000, "overflowY": "hidden",
})
