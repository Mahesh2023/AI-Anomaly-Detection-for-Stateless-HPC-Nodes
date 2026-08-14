"""
layouts/alerts.py — Alert panel overlay layout.

Provides a sliding side-panel that displays colour-coded alerts with
acknowledge / clear controls, plus the header bell icon with badge.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from config import CARD_BG, CARD_BORDER

# ── Colour map for alert severity rows ────────────────────────────
_LEVEL_COLORS = {
    "CRITICAL": "#e74c3c",
    "WARNING":  "#f39c12",
    "INFO":     "#3498db",
}

# ── Alert bell icon (placed in the header bar) ────────────────────

alert_bell = html.Div([
    html.Button(
        id="alert-bell-btn",
        children=[
            html.Span("\U0001F514", style={"fontSize": "1.1rem"}),
            html.Span(
                "0",
                id="alert-badge-count",
                style={
                    "position": "absolute", "top": "-4px", "right": "-6px",
                    "backgroundColor": "#e74c3c", "color": "#fff",
                    "borderRadius": "50%", "fontSize": "0.65rem",
                    "fontWeight": "700", "minWidth": "16px", "height": "16px",
                    "lineHeight": "16px", "textAlign": "center",
                    "display": "none",
                },
            ),
        ],
        style={
            "position": "relative", "background": "none", "border": "none",
            "cursor": "pointer", "padding": "4px 8px",
        },
    ),
], style={"display": "inline-block", "verticalAlign": "middle"})

# ── Sliding panel ─────────────────────────────────────────────────

alert_panel = html.Div(
    id="alert-panel",
    children=[
        # Panel header
        html.Div([
            html.Span("Alerts", style={
                "fontWeight": "700", "fontSize": "0.95rem", "color": "#e8eaed",
            }),
            html.Button("\u2715", id="alert-panel-close-btn", style={
                "background": "none", "border": "none", "color": "#6a8aaa",
                "fontSize": "1.1rem", "cursor": "pointer", "float": "right",
            }),
        ], style={
            "padding": "12px 16px",
            "borderBottom": f"1px solid {CARD_BORDER}",
        }),

        # Filter + actions row
        html.Div([
            dcc.Dropdown(
                id="alert-filter-level",
                options=[
                    {"label": "All Levels", "value": "ALL"},
                    {"label": "Critical", "value": "CRITICAL"},
                    {"label": "Warning", "value": "WARNING"},
                    {"label": "Info", "value": "INFO"},
                ],
                value="ALL",
                clearable=False,
                style={"width": "130px", "fontSize": "0.78rem"},
            ),
            dbc.Button(
                "Clear All", id="alert-clear-all-btn", size="sm",
                outline=True, color="secondary",
                style={"fontSize": "0.75rem", "marginLeft": "auto"},
            ),
        ], style={
            "display": "flex", "alignItems": "center", "gap": "8px",
            "padding": "8px 16px",
            "borderBottom": f"1px solid {CARD_BORDER}",
        }),

        # Alert list container (populated by callback)
        html.Div(id="alert-list", style={
            "overflowY": "auto", "maxHeight": "calc(100vh - 130px)",
            "padding": "8px 12px",
        }),
    ],
    style={
        "position": "fixed", "top": "0", "right": "-380px",
        "width": "370px", "height": "100vh",
        "backgroundColor": CARD_BG,
        "borderLeft": f"1px solid {CARD_BORDER}",
        "boxShadow": "-4px 0 20px rgba(0,0,0,0.5)",
        "zIndex": "9999",
        "transition": "right 0.25s ease-in-out",
        "display": "flex", "flexDirection": "column",
    },
)
