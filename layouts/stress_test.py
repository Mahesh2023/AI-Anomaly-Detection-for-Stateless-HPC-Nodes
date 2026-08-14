"""
Layout for the Stress Testing tab.

Includes the existing sequential stress test PLUS the new Max Power
Stress Test that runs all stressors simultaneously.

Input fields use the same uniform panel grid as the Benchmarks tab:
  - Every field uses _field() which always renders label + input + hint
  - Buttons use _btn_field() with matching spacers
  - All columns are md=2 for consistent width
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from components.ui_helpers import page_banner
from config import ACCENT, CARD_BORDER, NV_CARD_STYLE, NV_HEADER_STYLE

# ── Shared field helpers (same pattern as layouts/benchmarks.py) ──────

_LBL = {"fontSize": "0.76rem", "color": "#8da8c4", "marginBottom": "3px",
        "fontWeight": "600", "letterSpacing": "0.02em",
        "whiteSpace": "nowrap", "overflow": "hidden",
        "textOverflow": "ellipsis"}
_INP = {"backgroundColor": "#192537", "color": "#d1d9e2",
        "border": "1px solid #2a3f5a", "fontSize": "0.82rem",
        "borderRadius": "4px", "height": "31px"}
_DD_STYLE = {**_INP, "height": "auto", "minHeight": "31px"}
_HINT = {"fontSize": "0.67rem", "color": "#4a6480", "marginTop": "2px",
         "lineHeight": "1.2", "minHeight": "14px"}
_PANEL = {"backgroundColor": "#0f1b2a", "border": f"1px solid {CARD_BORDER}",
          "borderRadius": "6px", "padding": "14px 16px 10px",
          "marginBottom": "14px"}


def _num_input(id, placeholder="auto", **kwargs):
    return dbc.Input(id=id, type="number", size="sm",
                     placeholder=placeholder, style=_INP, **kwargs)


def _text_input(id, placeholder="", **kwargs):
    return dbc.Input(id=id, type="text", size="sm",
                     placeholder=placeholder, style=_INP, **kwargs)


def _dropdown(id, options, value, **kwargs):
    return dcc.Dropdown(id=id, options=options, value=value,
                        clearable=False, style=_DD_STYLE, **kwargs)


def _field(label, input_el, hint=None):
    """Label + input + hint. Always renders hint row for uniform height."""
    return html.Div([
        html.Div(label, style=_LBL),
        input_el,
        html.Div(hint or "\u00a0", style=_HINT),
    ])


def _btn_field(btn):
    """Button with matching label/hint spacers so it aligns with inputs."""
    return html.Div([
        html.Div("\u00a0", style=_LBL),
        btn,
        html.Div("\u00a0", style=_HINT),
    ])


def _stress_button(label, btn_id, colour):
    return dbc.Button(
        label, id=btn_id, size="sm",
        style={"backgroundColor": colour, "border": "none",
               "fontWeight": "600", "letterSpacing": "0.03em",
               "whiteSpace": "nowrap", "width": "100%",
               "height": "31px"},
    )


# ── Max Power section helpers ─────────────────────────────────────────────

_MAXPOWER_RED = "#d13212"
_MAXPOWER_CARD = {
    **NV_CARD_STYLE,
    "borderLeft": f"3px solid {_MAXPOWER_RED}",
}


def _duration_options():
    """Dropdown options for test duration."""
    return [
        {"label": "1 min (quick)",       "value": 60},
        {"label": "2 minutes",           "value": 120},
        {"label": "5 min (recommended)", "value": 300},
        {"label": "10 minutes",          "value": 600},
        {"label": "15 minutes",          "value": 900},
        {"label": "30 min (burn-in)",    "value": 1800},
    ]


# ── Main layout ──────────────────────────────────────────────────────────

tab_stress = html.Div([
    page_banner(
        "Stress Testing",
        "Submit SLURM-based CPU, memory, and disk benchmarks and compare per-node results.",
        icon="◈", icon_color="#f39c12",
    ),

    html.Div(id="stress-last-updated", className="text-muted small text-end mb-2"),

    # ═══════════════════════════════════════════════════════════════════════
    # SEQUENTIAL STRESS TEST
    # ═══════════════════════════════════════════════════════════════════════
    html.Div([
        dbc.Row([
            dbc.Col(_field("History",
                           _dropdown("stress-history-dropdown",
                                     options=[], value=None),
                           "select a previous run"), md=4),
            dbc.Col(_btn_field(
                _stress_button("▶ Submit Stress Test",
                               "btn-submit-stress", ACCENT),
            ), md=2),
            dbc.Col(_btn_field(
                dbc.Button("CSV", id="btn-stress-csv", size="sm",
                           outline=True, color="secondary",
                           style={"width": "100%", "height": "31px"}),
            ), md=2),
            dbc.Col(html.Div([
                html.Div("\u00a0", style=_LBL),
                dbc.Spinner(
                    html.Span(id="stress-submit-status", className="text-muted"),
                    size="sm", color="warning", type="border",
                    spinner_class_name="ms-2",
                ),
                html.Div("\u00a0", style=_HINT),
            ]), md=4),
        ], className="g-3"),
    ], style=_PANEL),

    dcc.Download(id="stress-download"),
    dcc.Store(id="stress-job-store", data=None),
    dcc.Interval(id="stress-poll-interval", interval=5000, disabled=True, n_intervals=0),

    # Confirmation modal for stress test submission
    dbc.Modal([
        dbc.ModalHeader("Confirm Stress Test"),
        dbc.ModalBody("This will submit a SLURM job to stress-test all selected nodes. Continue?"),
        dbc.ModalFooter([
            dbc.Button("Cancel", id="btn-stress-cancel", className="ms-auto", outline=True, color="secondary"),
            dbc.Button("Submit Job", id="btn-stress-confirm", color="warning"),
        ]),
    ], id="modal-stress-confirm", is_open=False),

    dcc.Loading(
        id="loading-stress-results",
        type="circle",
        color="#FF9900",
        children=[
            dbc.Row([
                dbc.Col([dbc.Card([
                    dbc.CardHeader("CPU Benchmark (ms) — lower is better", style=NV_HEADER_STYLE),
                    dbc.CardBody([dcc.Graph(id="stress-cpu-chart",
                                            config={"displayModeBar": False})]),
                ], style=NV_CARD_STYLE)], md=6),
                dbc.Col([dbc.Card([
                    dbc.CardHeader("Disk I/O Benchmark", style=NV_HEADER_STYLE),
                    dbc.CardBody([dcc.Graph(id="stress-disk-chart",
                                            config={"displayModeBar": False})]),
                ], style=NV_CARD_STYLE)], md=6),
            ], className="mb-3 g-2"),
            dbc.Row([
                dbc.Col([dbc.Card([
                    dbc.CardHeader("Memory Throughput (ms)", style=NV_HEADER_STYLE),
                    dbc.CardBody([dcc.Graph(id="stress-mem-chart",
                                            config={"displayModeBar": False})]),
                ], style=NV_CARD_STYLE)], md=6),
                dbc.Col([dbc.Card([
                    dbc.CardHeader("Stress Test Summary", style=NV_HEADER_STYLE),
                    dbc.CardBody(id="stress-summary-body",
                                 style={"maxHeight": "300px", "overflowY": "auto"}),
                ], style=NV_CARD_STYLE)], md=6),
            ], className="mb-3 g-2"),
        ],
    ),

    # ═══════════════════════════════════════════════════════════════════════
    # MAX POWER STRESS TEST
    # ═══════════════════════════════════════════════════════════════════════
    html.Hr(style={"borderColor": CARD_BORDER, "margin": "28px 0 20px"}),

    # Banner
    html.Div([
        html.Div([
            html.Span("⚡", style={"fontSize": "1.6rem", "marginRight": "12px",
                                    "verticalAlign": "middle"}),
            html.Div([
                html.Div("Max Power Stress Test",
                         style={"fontWeight": "800", "fontSize": "1.1rem",
                                "color": _MAXPOWER_RED, "letterSpacing": "0.02em"}),
                html.Div("Simultaneous CPU + Memory + Storage + Network + GPU stress — "
                         "sustained maximum power draw with real-time thermal monitoring",
                         style={"fontSize": "0.78rem", "color": "#6a8aaa",
                                "marginTop": "2px"}),
            ], style={"display": "inline-block", "verticalAlign": "middle"}),
        ], style={"display": "flex", "alignItems": "center"}),
    ], style={"marginBottom": "16px"}),

    # Controls panel
    html.Div([
        dbc.Row([
            dbc.Col(_field("Duration",
                           _dropdown("maxpower-duration", _duration_options(),
                                     300),
                           "test length"), md=4),
            dbc.Col(html.Div([
                html.Div("Options", style=_LBL),
                dbc.Checklist(
                    id="maxpower-standalone-check",
                    options=[{"label": " Standalone (no SLURM)",
                              "value": "standalone"}],
                    value=[], inline=True,
                    style={"fontSize": "0.8rem", "color": "#8da8c4",
                           "height": "31px", "display": "flex",
                           "alignItems": "center"},
                ),
                html.Div("\u00a0", style=_HINT),
            ]), md=2),
            dbc.Col(_field("History",
                           _dropdown("maxpower-history-dropdown",
                                     options=[], value=None),
                           "select a previous run"), md=4),
            dbc.Col(_btn_field(
                _stress_button("⚡ Launch Max Power",
                               "btn-launch-maxpower", _MAXPOWER_RED),
            ), md=2),
        ], className="g-3"),
    ], style=_PANEL),

    # Status + progress
    html.Div(id="maxpower-status-bar", style={"marginBottom": "12px"}),
    dcc.Interval(id="maxpower-poll-interval", interval=5000, disabled=True, n_intervals=0),

    # Result panels — row 1: gauges + timeline
    dbc.Row([
        dbc.Col([dbc.Card([
            dbc.CardHeader([
                html.Span("🌡 ", style={"fontSize": "1rem"}),
                "Peak Temperature",
            ], style={**NV_HEADER_STYLE, "borderLeft": f"3px solid {_MAXPOWER_RED}"}),
            dbc.CardBody([dcc.Graph(id="maxpower-temp-gauge",
                                    config={"displayModeBar": False})],
                         style={"padding": "8px"}),
        ], style=NV_CARD_STYLE)], md=3),
        dbc.Col([dbc.Card([
            dbc.CardHeader([
                html.Span("📈 ", style={"fontSize": "1rem"}),
                "Temperature Timeline",
            ], style={**NV_HEADER_STYLE, "borderLeft": "3px solid #e74c3c"}),
            dbc.CardBody([dcc.Graph(id="maxpower-temp-timeline",
                                    config={"displayModeBar": False})],
                         style={"padding": "8px"}),
        ], style=NV_CARD_STYLE)], md=5),
        dbc.Col([dbc.Card([
            dbc.CardHeader([
                html.Span("⚡ ", style={"fontSize": "1rem"}),
                "Power & Frequency",
            ], style={**NV_HEADER_STYLE, "borderLeft": "3px solid #f39c12"}),
            dbc.CardBody([dcc.Graph(id="maxpower-power-chart",
                                    config={"displayModeBar": False})],
                         style={"padding": "8px"}),
        ], style=NV_CARD_STYLE)], md=4),
    ], className="mb-3 g-2"),

    # Result panels — row 2: per-node grid + summary
    dbc.Row([
        dbc.Col([dbc.Card([
            dbc.CardHeader([
                html.Span("🖥 ", style={"fontSize": "1rem"}),
                "Per-Node Results",
            ], style={**NV_HEADER_STYLE, "borderLeft": "3px solid #3498db"}),
            dbc.CardBody(id="maxpower-node-grid",
                         style={"maxHeight": "360px", "overflowY": "auto",
                                "padding": "10px"}),
        ], style=NV_CARD_STYLE)], md=7),
        dbc.Col([dbc.Card([
            dbc.CardHeader([
                html.Span("📋 ", style={"fontSize": "1rem"}),
                "Test Summary & Findings",
            ], style={**NV_HEADER_STYLE, "borderLeft": "3px solid #2ecc71"}),
            dbc.CardBody(id="maxpower-summary-body",
                         style={"maxHeight": "360px", "overflowY": "auto",
                                "padding": "10px"}),
        ], style=NV_CARD_STYLE)], md=5),
    ], className="g-2"),

], id="tab-stress", style={"display": "none"})
