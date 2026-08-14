"""
layouts/telemetry.py — MARCE Telemetry dashboard tab.

Displays live infrastructure telemetry: collector status, metric values
grouped by category, collection timing, and summary statistics.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dash_table, dcc, html

from components.ui_helpers import page_banner
from config import ACCENT, CARD_BG, CARD_BORDER, NV_CARD_STYLE, NV_HEADER_STYLE

# ── Colour accents per collector status ───────────────────────────────────

_OK_COLOR = "#2ecc71"
_WARN_COLOR = "#f39c12"
_ERR_COLOR = "#e74c3c"
_MUTED = "#4a6480"

# ── Reusable helpers ─────────────────────────────────────────────────────


def _stat_card(card_id: str, label: str, color: str = ACCENT) -> dbc.Col:
    """Small KPI stat card used in the summary row."""
    return dbc.Col(
        dbc.Card([
            dbc.CardBody([
                html.Div(
                    "--",
                    id=card_id,
                    style={
                        "fontSize": "1.6rem", "fontWeight": "700",
                        "color": color, "lineHeight": "1.2",
                    },
                ),
                html.Div(
                    label,
                    style={"fontSize": "0.72rem", "color": _MUTED,
                            "marginTop": "2px"},
                ),
            ], style={"padding": "12px 14px"}),
        ], style={**NV_CARD_STYLE, "borderTop": f"2px solid {color}"}),
        md=3, sm=6, className="mb-2",
    )


# ── Layout ────────────────────────────────────────────────────────────────

tab_telemetry = html.Div([
    page_banner(
        "MARCE Telemetry",
        "Live infrastructure telemetry from registered collectors "
        "across 20 metric categories",
        icon="\u2637",
        icon_color="#1abc9c",
    ),

    # Auto-refresh (every 15 s while the tab is visible)
    dcc.Interval(id="telemetry-refresh", interval=15_000, n_intervals=0),
    # Store last-collected snapshot for callbacks
    dcc.Store(id="telemetry-snapshot", data=None),

    # ── Row 1: KPI summary cards ──────────────────────────────────────
    dbc.Row([
        _stat_card("telem-stat-metrics",    "Registered Metrics", "#1abc9c"),
        _stat_card("telem-stat-collectors", "Active Collectors",  ACCENT),
        _stat_card("telem-stat-samples",    "Samples Collected",  "#3498db"),
        _stat_card("telem-stat-timing",     "Last Collection",    "#9b59b6"),
    ], className="mb-3 g-2"),

    # ── Row 2: Controls ───────────────────────────────────────────────
    dbc.Row([
        dbc.Col([
            dcc.Dropdown(
                id="telem-category-filter",
                placeholder="Filter by category\u2026",
                multi=True,
                style={"backgroundColor": CARD_BG, "color": "#c8d4e0",
                       "fontSize": "0.82rem"},
            ),
        ], md=4),
        dbc.Col([
            dbc.Input(
                id="telem-search",
                placeholder="Search metrics\u2026",
                type="text",
                debounce=True,
                style={"backgroundColor": CARD_BG, "color": "#c8d4e0",
                       "border": f"1px solid {CARD_BORDER}",
                       "fontSize": "0.82rem"},
            ),
        ], md=3),
        dbc.Col([
            dbc.Button(
                "\u27F3  Collect Now",
                id="telem-collect-btn",
                color="primary",
                size="sm",
                className="me-2",
                style={"fontSize": "0.8rem"},
            ),
            dbc.Spinner(
                html.Span(id="telem-collect-status", style={"fontSize": "0.78rem"}),
                size="sm",
                color="light",
                spinner_class_name="ms-1",
            ),
        ], md=5, className="d-flex align-items-center"),
    ], className="mb-3 g-2"),

    # ── Row 3: Collector status cards ─────────────────────────────────
    dbc.Card([
        dbc.CardHeader("Collector Status", style=NV_HEADER_STYLE),
        dbc.CardBody(
            id="telem-collector-cards",
            style={"padding": "10px"},
        ),
    ], style=NV_CARD_STYLE, className="mb-3"),

    # ── Row 4: Metrics data table ─────────────────────────────────────
    dbc.Card([
        dbc.CardHeader("Metric Values", style=NV_HEADER_STYLE),
        dbc.CardBody([
            dash_table.DataTable(
                id="telem-metrics-table",
                columns=[
                    {"name": "Category",  "id": "category"},
                    {"name": "Metric",    "id": "metric"},
                    {"name": "Value",     "id": "value"},
                    {"name": "Unit",      "id": "unit"},
                    {"name": "Target",    "id": "target"},
                    {"name": "Collector", "id": "collector"},
                ],
                data=[],
                page_size=25,
                sort_action="native",
                filter_action="native",
                style_table={"overflowX": "auto"},
                style_header={
                    "backgroundColor": "#1d2f44",
                    "color": "#c8d4e0",
                    "fontWeight": "600",
                    "fontSize": "0.78rem",
                    "border": f"1px solid {CARD_BORDER}",
                },
                style_cell={
                    "backgroundColor": CARD_BG,
                    "color": "#8da8c4",
                    "fontSize": "0.78rem",
                    "border": f"1px solid {CARD_BORDER}",
                    "padding": "6px 10px",
                    "whiteSpace": "normal",
                    "textOverflow": "ellipsis",
                },
                style_data_conditional=[
                    {
                        "if": {"row_index": "odd"},
                        "backgroundColor": "#162231",
                    },
                ],
            ),
        ], style={"padding": "8px"}),
    ], style=NV_CARD_STYLE, className="mb-3"),

    # ── Row 5: Category breakdown chart + collection timeline ─────────
    dbc.Row([
        dbc.Col(
            dbc.Card([
                dbc.CardHeader("Samples by Category", style=NV_HEADER_STYLE),
                dbc.CardBody(dcc.Graph(
                    id="telem-category-chart",
                    config={"displayModeBar": False},
                    style={"height": "300px"},
                )),
            ], style=NV_CARD_STYLE),
            md=6,
        ),
        dbc.Col(
            dbc.Card([
                dbc.CardHeader("Registry Coverage", style=NV_HEADER_STYLE),
                dbc.CardBody(dcc.Graph(
                    id="telem-registry-chart",
                    config={"displayModeBar": False},
                    style={"height": "300px"},
                )),
            ], style=NV_CARD_STYLE),
            md=6,
        ),
    ], className="mb-3 g-2"),

], id="tab-telemetry", style={"display": "none"})
