"""
Dashboard layout for the unified Benchmarks tab.
Runs all HPC benchmarks via Apptainer containerised runtime.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from components.ui_helpers import page_banner
from config import ACCENT, CARD_BG, CARD_BORDER, NV_CARD_STYLE, NV_HEADER_STYLE

# ---------------------------------------------------------------------------
# Button definitions  (label, element-id, colour)
# ---------------------------------------------------------------------------
_BENCHMARK_BUTTONS = [
    ("Run HPL",        "btn-nvidia-hpl",      "#FF9900"),
    ("Run STREAM",     "btn-nvidia-stream",    "#36A2EB"),
    ("Run HPCG",       "btn-nvidia-hpcg",      "#4BC0C0"),
    ("Run HPL-MxP",    "btn-nvidia-hplmxp",    "#9966FF"),
    ("Run OSU MPI",    "btn-nvidia-osu",       "#FF6384"),
    ("Run NCCL Tests", "btn-nvidia-nccl",      "#FFCE56"),
    ("Run CPU-HPL",    "btn-nvidia-cpu-hpl",   "#e67e22"),
    ("Run Sanity",     "btn-nvidia-sanity",    "#2ecc71"),
]

# ---------------------------------------------------------------------------
# Dropdown options
# ---------------------------------------------------------------------------
_OSU_OPS = [
    {"label": "AllReduce",  "value": "allreduce"},
    {"label": "AllGather",  "value": "allgather"},
    {"label": "AllToAll",   "value": "alltoall"},
    {"label": "Broadcast",  "value": "bcast"},
    {"label": "Latency",    "value": "latency"},
    {"label": "Bandwidth",  "value": "bw"},
    {"label": "Bi-BW",      "value": "bibw"},
]

_NCCL_OPS = [
    {"label": "AllReduce",  "value": "allreduce"},
    {"label": "AllGather",  "value": "allgather"},
    {"label": "AllToAll",   "value": "alltoall"},
    {"label": "Broadcast",  "value": "broadcast"},
    {"label": "Reduce",     "value": "reduce"},
]


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _action_buttons():
    """Row of small coloured action buttons."""
    return dbc.Row(
        [
            dbc.Col(
                dbc.Button(
                    label, id=btn_id, size="sm", className="me-2 mb-2",
                    style={"backgroundColor": colour, "border": "none",
                           "fontWeight": "600", "letterSpacing": "0.03em"},
                ),
                width="auto",
            )
            for label, btn_id, colour in _BENCHMARK_BUTTONS
        ],
        className="g-2 mb-3",
    )


def _result_card(title, body_id, extra_children=None):
    """Wrap a results section inside a themed Card."""
    body_children = list(extra_children or [])
    body_children.append(html.Div(id=body_id, children="No results yet."))
    return dbc.Card(
        [
            dbc.CardHeader(
                html.Div(title, style=NV_HEADER_STYLE),
                style={"padding": "0"},
            ),
            dbc.CardBody(body_children),
        ],
        style=NV_CARD_STYLE,
        className="mb-3",
    )


def _gpu_info_card():
    """GPU hardware summary card (populated by callback)."""
    _info_style = {
        "fontSize": "0.8rem", "color": "#8da8c4",
        "display": "inline-block", "marginRight": "24px",
    }
    _val_style = {
        "fontWeight": "700", "color": "#e8eaed", "marginLeft": "6px",
    }
    return dbc.Card([
        dbc.CardHeader(
            html.Div([
                html.Span("GPU ", style={"color": "#76b900", "fontWeight": "700"}),
                "Hardware Info",
            ], style=NV_HEADER_STYLE),
            style={"padding": "0"},
        ),
        dbc.CardBody(
            id="nvidia-gpu-info-body",
            children=html.Div(
                "Detecting GPUs ...",
                style={"color": "#4a6480", "fontSize": "0.8rem"},
            ),
        ),
    ], style={**NV_CARD_STYLE, "borderLeft": "3px solid #76b900"}, className="mb-3")


def _gpu_live_metrics_bar():
    """Inline bar showing live GPU utilization and VRAM during benchmarks."""
    return html.Div(
        id="nvidia-gpu-live-metrics",
        style={"marginBottom": "10px"},
    )


def _cancel_button():
    """Cancel button shown during running benchmarks."""
    return dbc.Button(
        "Cancel Running Benchmark",
        id="btn-nvidia-cancel",
        color="danger",
        size="sm",
        outline=True,
        className="me-2 mb-2",
        style={"display": "none", "fontSize": "0.8rem"},
    )


def _retry_button():
    """Retry button shown after benchmark failure."""
    return dbc.Button(
        "Retry Last Failed Benchmark",
        id="btn-nvidia-retry",
        color="warning",
        size="sm",
        outline=True,
        className="me-2 mb-2",
        style={"display": "none", "fontSize": "0.8rem"},
    )


def _history_panel():
    """Collapsible results history panel."""
    return html.Div([
        html.Hr(style={"borderColor": CARD_BORDER, "margin": "20px 0"}),
        html.Div([
            html.Span("Results History",
                       style={"color": "#c8d4e0", "fontWeight": "600",
                              "fontSize": "0.9rem", "cursor": "pointer"}),
            html.Span(" (last 5 per benchmark)",
                       style={"color": "#4a6480", "fontSize": "0.75rem"}),
        ], id="nvidia-history-toggle",
           n_clicks=0,
           style={"cursor": "pointer", "marginBottom": "8px"}),
        dbc.Collapse(
            id="nvidia-history-collapse",
            is_open=False,
            children=html.Div(
                id="nvidia-history-body",
                children=html.Div(
                    "Click to load history ...",
                    style={"color": "#4a6480", "fontSize": "0.8rem"},
                ),
            ),
        ),
    ])


# ---------------------------------------------------------------------------
# Main tab layout
# ---------------------------------------------------------------------------

tab_nvidia_benchmarks = html.Div(
    id="tab-nvidia-benchmarks",
    style={"display": "none"},
    children=[
        page_banner(
            title="Benchmarks",
            description=(
                "Run HPC benchmarks via Apptainer container runtime. "
                "GPU, CPU, and cluster sanity checks — all containerised."
            ),
            icon="▶", icon_color="#76b900",
        ),

        html.Div(id="nvidia-last-updated", className="text-muted small text-end mb-2"),

        # GPU Info summary card
        _gpu_info_card(),

        _action_buttons(),

        # Cancel / Retry controls
        html.Div([
            _cancel_button(),
            _retry_button(),
        ], style={"display": "flex", "flexWrap": "wrap"}),

        # Status indicator
        html.Div(
            id="nvidia-bench-status", className="mb-3",
            style={"color": ACCENT, "fontWeight": "600"},
        ),

        # Live GPU metrics bar (utilization + VRAM during runs)
        _gpu_live_metrics_bar(),

        # Result cards
        _result_card("HPL (High-Performance Linpack)", "nvidia-hpl-results"),
        _result_card("STREAM Memory Bandwidth", "nvidia-stream-results"),
        _result_card("HPCG (High-Performance Conjugate Gradients)", "nvidia-hpcg-results"),
        _result_card("HPL-MxP (Mixed-Precision Linpack)", "nvidia-hplmxp-results"),

        _result_card("OSU MPI Benchmarks", "nvidia-osu-results", extra_children=[
            html.Label("Operation:", style={"color": "#ccc", "marginRight": "8px"}),
            dcc.Dropdown(
                id="nvidia-osu-op-select", options=_OSU_OPS, value="allreduce",
                clearable=False,
                style={"width": "220px", "marginBottom": "12px",
                       "backgroundColor": CARD_BG, "color": "#fff"},
            ),
        ]),

        _result_card("NCCL Communication Tests", "nvidia-nccl-results", extra_children=[
            html.Label("Operation:", style={"color": "#ccc", "marginRight": "8px"}),
            dcc.Dropdown(
                id="nvidia-nccl-op-select", options=_NCCL_OPS, value="allreduce",
                clearable=False,
                style={"width": "220px", "marginBottom": "12px",
                       "backgroundColor": CARD_BG, "color": "#fff"},
            ),
        ]),

        _result_card("CPU-HPL (NUMA-Aware Linpack)", "nvidia-cpu-hpl-results"),
        _result_card("Sanity Check", "nvidia-sanity-results"),

        # Data store and polling
        dcc.Store(id="nvidia-bench-store", data={}),
        dcc.Store(id="nvidia-last-failed", data=""),
        dcc.Interval(id="nvidia-bench-poll", interval=3000, disabled=True),

        # Results history panel
        _history_panel(),

        # ── AI Benchmark Analysis ──────────────────────────────────
        html.Hr(style={"borderColor": CARD_BORDER, "margin": "20px 0"}),
        dbc.Row([
            dbc.Col([
                dbc.Button(
                    [html.Span("🤖 "), "Run AI Benchmark Analysis"],
                    id="btn-nvidia-ai-analysis", size="sm", className="mb-3",
                    style={"backgroundColor": "#1a3a5c", "border": "1px solid #2d6aad",
                           "color": "#539fe5", "fontWeight": "700",
                           "borderRadius": "4px", "fontSize": "0.85rem"},
                ),
                html.Span(id="nvidia-ai-status",
                          style={"color": "#6a8aaa", "fontSize": "0.8rem",
                                 "marginLeft": "12px"}),
            ], width="auto"),
        ]),
        dbc.Row([
            dbc.Col([dbc.Card([
                dbc.CardHeader([
                    html.Span("🤖 ", style={"fontSize": "1rem"}),
                    "AI Performance Analysis",
                ], style={**NV_HEADER_STYLE, "borderLeft": "3px solid #539fe5"}),
                dbc.CardBody(id="nvidia-ai-perf-body",
                             style={"maxHeight": "320px", "overflowY": "auto",
                                    "fontSize": "0.85rem"}),
            ], style=NV_CARD_STYLE)], md=6),
            dbc.Col([dbc.Card([
                dbc.CardHeader([
                    html.Span("⚡ ", style={"fontSize": "1rem"}),
                    "AI Network & Communication Analysis",
                ], style={**NV_HEADER_STYLE, "borderLeft": "3px solid #FFCE56"}),
                dbc.CardBody(id="nvidia-ai-network-body",
                             style={"maxHeight": "320px", "overflowY": "auto",
                                    "fontSize": "0.85rem"}),
            ], style=NV_CARD_STYLE)], md=6),
        ], className="mb-3 g-2"),
    ],
)
