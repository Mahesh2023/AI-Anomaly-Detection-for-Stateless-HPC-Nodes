"""
layouts/benchmarks.py — Unified Benchmarks tab.

Each benchmark (HPL, STREAM, HPCG, HPL-MxP, OSU MPI, NCCL, CPU-HPL,
Sanity) and IB Network gets its own sub-tab with custom input fields.
Shared controls (GPU info, cancel/retry, status, stores, history,
AI analysis) sit above or below the sub-tab strip.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from components.ui_helpers import page_banner
from config import (
    ACCENT,
    CARD_BORDER,
    NV_CARD_STYLE,
    NV_HEADER_STYLE,
)

# ── helpers ───────────────────────────────────────────────────────────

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


def _result_card(title, body_id, extra_children=None):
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


def _bench_button(label, btn_id, colour):
    return dbc.Button(
        label, id=btn_id, size="sm",
        style={"backgroundColor": colour, "border": "none",
               "fontWeight": "600", "letterSpacing": "0.03em",
               "whiteSpace": "nowrap", "width": "100%",
               "height": "31px"},
    )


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

_STREAM_MODES = [
    {"label": "GPU", "value": "gpu"},
    {"label": "CPU", "value": "cpu"},
]

_SUBTAB_STYLE = {"color": "#8da8c4"}
_SUBTAB_ACTIVE = {"color": "#d1d9e2", "fontWeight": "600"}

# ── Per-benchmark sub-tab content ────────────────────────────────────

# --- HPL (GPU) --------------------------------------------------------
_hpl_content = html.Div([
    html.Div([
        dbc.Row([
            dbc.Col(_field("Nodes", _num_input("bench-hpl-nodes"),
                           "blank = auto"), md=2),
            dbc.Col(_field("GPUs / Node", _num_input("bench-hpl-gpus"),
                           "blank = auto"), md=2),
            dbc.Col(_field("Problem Size (N)", _num_input("bench-hpl-n"),
                           "blank = ~80% mem"), md=2),
            dbc.Col(_field("Block Size (NB)",
                           _num_input("bench-hpl-nb", value=512)), md=2),
            dbc.Col(_field("Time Limit",
                           _text_input("bench-hpl-time",
                                       placeholder="01:00:00")), md=2),
            dbc.Col(_btn_field(
                _bench_button("Run HPL", "btn-nvidia-hpl", "#FF9900"),
            ), md=2),
        ], className="g-3"),
    ], style=_PANEL),
    _result_card("HPL (High-Performance Linpack)", "nvidia-hpl-results"),
], style={"padding": "12px 0"})

# --- STREAM -----------------------------------------------------------
_stream_content = html.Div([
    html.Div([
        dbc.Row([
            dbc.Col(_field("Mode",
                           _dropdown("bench-stream-mode", _STREAM_MODES,
                                     "gpu")), md=2),
            dbc.Col(_field("Nodes",
                           _num_input("bench-stream-nodes", value=1)), md=2),
            dbc.Col(_field("GPUs / Node", _num_input("bench-stream-gpus"),
                           "GPU mode only"), md=2),
            dbc.Col(_field("Elements",
                           _num_input("bench-stream-elements"),
                           "blank = default"), md=2),
            dbc.Col(_field("CPU Threads",
                           _num_input("bench-stream-threads"),
                           "CPU mode only"), md=2),
            dbc.Col(_btn_field(
                _bench_button("Run STREAM", "btn-nvidia-stream", "#36A2EB"),
            ), md=2),
        ], className="g-3"),
    ], style=_PANEL),
    _result_card("STREAM Memory Bandwidth", "nvidia-stream-results"),
], style={"padding": "12px 0"})

# --- HPCG -------------------------------------------------------------
_hpcg_content = html.Div([
    html.Div([
        dbc.Row([
            dbc.Col(_field("Nodes", _num_input("bench-hpcg-nodes"),
                           "blank = auto"), md=2),
            dbc.Col(_field("GPUs / Node", _num_input("bench-hpcg-gpus"),
                           "blank = auto"), md=2),
            dbc.Col(_field("nx",
                           _num_input("bench-hpcg-nx", value=256)), md=2),
            dbc.Col(_field("ny",
                           _num_input("bench-hpcg-ny", value=256)), md=2),
            dbc.Col(_field("nz",
                           _num_input("bench-hpcg-nz", value=256)), md=2),
            dbc.Col(_field("Runtime (s)",
                           _num_input("bench-hpcg-runtime", value=60)),
                    md=2),
        ], className="g-3 mb-2"),
        dbc.Row([
            dbc.Col(_field("Time Limit",
                           _text_input("bench-hpcg-time",
                                       placeholder="01:00:00")), md=2),
            dbc.Col(_btn_field(
                _bench_button("Run HPCG", "btn-nvidia-hpcg", "#4BC0C0"),
            ), md=2),
        ], className="g-3"),
    ], style=_PANEL),
    _result_card("HPCG (High-Performance Conjugate Gradients)",
                 "nvidia-hpcg-results"),
], style={"padding": "12px 0"})

# --- HPL-MxP ----------------------------------------------------------
_hplmxp_content = html.Div([
    html.Div([
        dbc.Row([
            dbc.Col(_field("Nodes", _num_input("bench-hplmxp-nodes"),
                           "blank = auto"), md=2),
            dbc.Col(_field("GPUs / Node", _num_input("bench-hplmxp-gpus"),
                           "blank = auto"), md=2),
            dbc.Col(_field("Problem Size (N)",
                           _num_input("bench-hplmxp-n"),
                           "blank = ~80% mem"), md=2),
            dbc.Col(_field("Block Size (NB)",
                           _num_input("bench-hplmxp-nb", value=2048)),
                    md=2),
            dbc.Col(_field("Time Limit",
                           _text_input("bench-hplmxp-time",
                                       placeholder="01:00:00")), md=2),
            dbc.Col(_btn_field(
                _bench_button("Run HPL-MxP", "btn-nvidia-hplmxp", "#9966FF"),
            ), md=2),
        ], className="g-3"),
    ], style=_PANEL),
    _result_card("HPL-MxP (Mixed-Precision Linpack)",
                 "nvidia-hplmxp-results"),
], style={"padding": "12px 0"})

# --- OSU MPI ----------------------------------------------------------
_osu_content = html.Div([
    html.Div([
        dbc.Row([
            dbc.Col(_field("Operation",
                           _dropdown("nvidia-osu-op-select", _OSU_OPS,
                                     "allreduce")), md=2),
            dbc.Col(_field("Nodes",
                           _num_input("bench-osu-nodes", value=2)), md=2),
            dbc.Col(_field("Tasks / Node", _num_input("bench-osu-tasks"),
                           "blank = auto"), md=2),
            dbc.Col(_field("Msg Range",
                           _text_input("bench-osu-msgrange",
                                       placeholder="-m 1024:1048576"),
                           "e.g. -m 1024:4M"), md=2),
            dbc.Col(_field("Time Limit",
                           _text_input("bench-osu-time",
                                       placeholder="00:30:00")), md=2),
            dbc.Col(_btn_field(
                _bench_button("Run OSU", "btn-nvidia-osu", "#FF6384"),
            ), md=2),
        ], className="g-3"),
    ], style=_PANEL),
    _result_card("OSU MPI Benchmarks", "nvidia-osu-results"),
], style={"padding": "12px 0"})

# --- NCCL -------------------------------------------------------------
_nccl_content = html.Div([
    html.Div([
        dbc.Row([
            dbc.Col(_field("Operation",
                           _dropdown("nvidia-nccl-op-select", _NCCL_OPS,
                                     "allreduce")), md=2),
            dbc.Col(_field("Nodes",
                           _num_input("bench-nccl-nodes", value=2)), md=2),
            dbc.Col(_field("GPUs / Node", _num_input("bench-nccl-gpus"),
                           "blank = auto"), md=2),
            dbc.Col(_field("Min Bytes",
                           _text_input("bench-nccl-minbytes",
                                       placeholder="8")), md=2),
            dbc.Col(_field("Max Bytes",
                           _text_input("bench-nccl-maxbytes",
                                       placeholder="128M")), md=2),
            dbc.Col(_field("Factor",
                           _num_input("bench-nccl-factor", value=2)), md=2),
        ], className="g-3 mb-2"),
        dbc.Row([
            dbc.Col(_field("Time Limit",
                           _text_input("bench-nccl-time",
                                       placeholder="00:30:00")), md=2),
            dbc.Col(_btn_field(
                _bench_button("Run NCCL", "btn-nvidia-nccl", "#FFCE56"),
            ), md=2),
        ], className="g-3"),
    ], style=_PANEL),
    _result_card("NCCL Communication Tests", "nvidia-nccl-results"),
], style={"padding": "12px 0"})

# --- CPU-HPL ----------------------------------------------------------
_cpu_hpl_content = html.Div([
    html.Div([
        dbc.Row([
            dbc.Col(_field("Nodes",
                           _num_input("bench-cpuhpl-nodes", value=1)), md=2),
            dbc.Col(_field("Problem Size (N)",
                           _num_input("bench-cpuhpl-n"),
                           "blank = auto"), md=2),
            dbc.Col(_field("Block Size (NB)",
                           _num_input("bench-cpuhpl-nb", value=256)), md=2),
            dbc.Col(_field("Ranks / Node",
                           _num_input("bench-cpuhpl-ranks", value=2)), md=2),
            dbc.Col(_field("Time Limit",
                           _text_input("bench-cpuhpl-time",
                                       placeholder="02:00:00")), md=2),
            dbc.Col(_btn_field(
                _bench_button("Run CPU-HPL", "btn-nvidia-cpu-hpl", "#e67e22"),
            ), md=2),
        ], className="g-3"),
    ], style=_PANEL),
    _result_card("CPU-HPL (NUMA-Aware Linpack)", "nvidia-cpu-hpl-results"),
], style={"padding": "12px 0"})

# --- Sanity -----------------------------------------------------------
_sanity_content = html.Div([
    html.Div([
        dbc.Row([
            dbc.Col(_field("Nodes",
                           _num_input("bench-sanity-nodes", value=1)), md=2),
            dbc.Col(_field("GPUs / Node", _num_input("bench-sanity-gpus"),
                           "blank = auto"), md=2),
            dbc.Col(_field("Target Node",
                           _text_input("bench-sanity-target",
                                       placeholder="any"),
                           "specific hostname"), md=2),
            dbc.Col(html.Div([
                html.Div("Options", style=_LBL),
                dbc.Checklist(
                    id="bench-sanity-opts",
                    options=[{"label": " Run NCCL Test", "value": "nccl"}],
                    value=["nccl"],
                    switch=True,
                    style={"fontSize": "0.8rem", "color": "#8da8c4",
                           "height": "31px", "display": "flex",
                           "alignItems": "center"},
                ),
                html.Div("\u00a0", style=_HINT),
            ]), md=2),
            dbc.Col(_field("Time Limit",
                           _text_input("bench-sanity-time",
                                       placeholder="00:15:00")), md=2),
            dbc.Col(_btn_field(
                _bench_button("Run Sanity", "btn-nvidia-sanity", "#2ecc71"),
            ), md=2),
        ], className="g-3"),
    ], style=_PANEL),
    _result_card("Sanity Check", "nvidia-sanity-results"),
], style={"padding": "12px 0"})

# ── IB Network sub-tab ───────────────────────────────────────────────

_ib_content = html.Div([
    html.Div(id="network-last-updated",
             className="text-muted small text-end mb-2"),

    dbc.Row([
        dbc.Col([
            html.Div([
                html.Span("", className="live-dot"),
                html.Span("InfiniBand Network Testing",
                          style={"fontSize": "0.88rem", "fontWeight": "700",
                                 "color": "#8da8c4", "textTransform": "uppercase",
                                 "letterSpacing": "0.06em"}),
            ]),
        ], md=5),
        dbc.Col([
            dbc.Button("\U0001f50d Validate IB Fabric (All Nodes)",
                       id="btn-run-ib-validation", size="sm", className="me-2",
                       style={"backgroundColor": "#1a2f1a",
                              "border": "1px solid #2ecc71",
                              "color": "#2ecc71", "fontWeight": "600",
                              "borderRadius": "4px", "fontSize": "0.8rem"}),
            dbc.Button("\u25b6 Run IB Perftest",
                       id="btn-submit-perftest", size="sm", className="me-2",
                       style={"backgroundColor": "#2d1f4e",
                              "border": "1px solid #6a3fa0",
                              "color": "#b07ee8", "fontWeight": "600",
                              "borderRadius": "4px", "fontSize": "0.8rem"}),
            html.Span(id="perftest-submit-status",
                      style={"color": "#6a8aaa", "fontSize": "0.8rem"}),
        ], md=7, style={"textAlign": "right"}),
    ], className="mb-3 align-items-center"),

    dbc.Card([
        dbc.CardHeader([
            html.Span("\U0001f50d ", style={"marginRight": "4px"}),
            html.Span("IB Pre-Flight Validation \u2014 All Nodes",
                      style={"fontWeight": "600"}),
            html.Span(" \u2014 port state \u00b7 IPoIB MTU \u00b7 SM \u00b7 "
                      "RDMA links \u00b7 firmware",
                      style={"color": "#4a6480", "fontSize": "0.78rem",
                             "marginLeft": "8px"}),
        ], style={**NV_HEADER_STYLE, "borderLeft": "3px solid #2ecc71"}),
        dbc.CardBody([
            html.Div(id="ib-validation-status",
                     style={"color": "#4a6480", "fontSize": "0.83rem",
                            "marginBottom": "8px"}),
            html.Div(id="ib-validation-results"),
        ], style={"padding": "12px"}),
    ], style=NV_CARD_STYLE, className="mb-3"),

    dbc.Card([
        dbc.CardHeader("IB Node Discovery",
                       style={**NV_HEADER_STYLE,
                              "borderLeft": "3px solid #9b59b6"}),
        dbc.CardBody(id="perftest-node-discovery",
                     style={"fontSize": "0.85rem"}),
    ], style=NV_CARD_STYLE, className="mb-3"),

    dbc.Row([
        dbc.Col([dbc.Card([
            dbc.CardHeader("IB Write Bandwidth (Gb/s)",
                           style=NV_HEADER_STYLE),
            dbc.CardBody([dcc.Graph(id="perftest-write-bw-chart",
                                    config={"displayModeBar": False})]),
        ], style=NV_CARD_STYLE)], md=6),
        dbc.Col([dbc.Card([
            dbc.CardHeader("IB Read Bandwidth (Gb/s)",
                           style=NV_HEADER_STYLE),
            dbc.CardBody([dcc.Graph(id="perftest-read-bw-chart",
                                    config={"displayModeBar": False})]),
        ], style=NV_CARD_STYLE)], md=6),
    ], className="mb-3 g-2"),

    dbc.Row([
        dbc.Col([dbc.Card([
            dbc.CardHeader("Pairwise Bandwidth Heatmap",
                           style={**NV_HEADER_STYLE,
                                  "borderLeft": "3px solid #9b59b6"}),
            dbc.CardBody([dcc.Graph(id="perftest-heatmap",
                                    config={"displayModeBar": False})]),
        ], style=NV_CARD_STYLE)], md=12),
    ], className="mb-3 g-2"),

    dbc.Card([
        dbc.CardHeader("Perftest Results Summary", style=NV_HEADER_STYLE),
        dbc.CardBody(id="perftest-results-body",
                     style={"fontSize": "0.85rem"}),
    ], style=NV_CARD_STYLE, className="mb-3"),

    dcc.Interval(id="perftest-poll-interval",
                 interval=5000, disabled=True),
    dcc.Interval(id="ib-validation-poll-interval",
                 interval=3000, disabled=True),
], style={"padding": "12px 0"})

# ── Unified tab ───────────────────────────────────────────────────────

tab_benchmarks = html.Div([
    page_banner(
        "Benchmarks",
        "HPC benchmarks via Apptainer containers and InfiniBand network "
        "testing.",
        icon="\u25b6", icon_color="#76b900",
    ),

    # ── Shared GPU controls (above sub-tabs) ─────────────────────────
    html.Div(id="nvidia-last-updated",
             className="text-muted small text-end mb-2"),

    dbc.Card([
        dbc.CardHeader(
            html.Div([
                html.Span("GPU ",
                          style={"color": "#76b900", "fontWeight": "700"}),
                "Hardware Info",
            ], style=NV_HEADER_STYLE),
            style={"padding": "0"},
        ),
        dbc.CardBody(
            id="nvidia-gpu-info-body",
            children=html.Div("Detecting GPUs ...",
                              style={"color": "#4a6480",
                                     "fontSize": "0.8rem"}),
        ),
    ], style={**NV_CARD_STYLE, "borderLeft": "3px solid #76b900"},
       className="mb-3"),

    # Cancel / Retry / Status
    html.Div([
        dbc.Button("Cancel Running Benchmark",
                   id="btn-nvidia-cancel", color="danger", size="sm",
                   outline=True, className="me-2 mb-2",
                   style={"display": "none", "fontSize": "0.8rem"}),
        dbc.Button("Retry Last Failed Benchmark",
                   id="btn-nvidia-retry", color="warning", size="sm",
                   outline=True, className="me-2 mb-2",
                   style={"display": "none", "fontSize": "0.8rem"}),
    ], style={"display": "flex", "flexWrap": "wrap"}),

    html.Div(id="nvidia-bench-status", className="mb-3",
             style={"color": ACCENT, "fontWeight": "600"}),
    html.Div(id="nvidia-gpu-live-metrics",
             style={"marginBottom": "10px"}),

    # ── Sub-tabs — one per benchmark + IB Network ────────────────────
    dbc.Tabs([
        dbc.Tab(_hpl_content,    label="HPL",
                tab_id="subtab-hpl",
                label_style=_SUBTAB_STYLE,
                active_label_style=_SUBTAB_ACTIVE),
        dbc.Tab(_stream_content, label="STREAM",
                tab_id="subtab-stream",
                label_style=_SUBTAB_STYLE,
                active_label_style=_SUBTAB_ACTIVE),
        dbc.Tab(_hpcg_content,   label="HPCG",
                tab_id="subtab-hpcg",
                label_style=_SUBTAB_STYLE,
                active_label_style=_SUBTAB_ACTIVE),
        dbc.Tab(_hplmxp_content, label="HPL-MxP",
                tab_id="subtab-hplmxp",
                label_style=_SUBTAB_STYLE,
                active_label_style=_SUBTAB_ACTIVE),
        dbc.Tab(_osu_content,    label="OSU MPI",
                tab_id="subtab-osu",
                label_style=_SUBTAB_STYLE,
                active_label_style=_SUBTAB_ACTIVE),
        dbc.Tab(_nccl_content,   label="NCCL",
                tab_id="subtab-nccl",
                label_style=_SUBTAB_STYLE,
                active_label_style=_SUBTAB_ACTIVE),
        dbc.Tab(_cpu_hpl_content, label="CPU-HPL",
                tab_id="subtab-cpu-hpl",
                label_style=_SUBTAB_STYLE,
                active_label_style=_SUBTAB_ACTIVE),
        dbc.Tab(_sanity_content, label="Sanity",
                tab_id="subtab-sanity",
                label_style=_SUBTAB_STYLE,
                active_label_style=_SUBTAB_ACTIVE),
        dbc.Tab(_ib_content,     label="IB Network",
                tab_id="subtab-ib",
                label_style=_SUBTAB_STYLE,
                active_label_style=_SUBTAB_ACTIVE),
    ], id="benchmarks-subtabs", active_tab="subtab-hpl",
       className="mb-3"),

    # ── Shared stores / polling (below sub-tabs) ─────────────────────
    dcc.Store(id="nvidia-bench-store", data={}),
    dcc.Store(id="nvidia-last-failed", data=""),
    dcc.Interval(id="nvidia-bench-poll", interval=3000, disabled=True),

    # ── Results history ───────────────────────────────────────────────
    html.Div([
        html.Hr(style={"borderColor": CARD_BORDER, "margin": "20px 0"}),
        html.Div([
            html.Span("Results History",
                       style={"color": "#c8d4e0", "fontWeight": "600",
                              "fontSize": "0.9rem", "cursor": "pointer"}),
            html.Span(" (last 5 per benchmark)",
                       style={"color": "#4a6480", "fontSize": "0.75rem"}),
        ], id="nvidia-history-toggle", n_clicks=0,
           style={"cursor": "pointer", "marginBottom": "8px"}),
        dbc.Collapse(
            id="nvidia-history-collapse", is_open=False,
            children=html.Div(
                id="nvidia-history-body",
                children=html.Div(
                    "Click to load history ...",
                    style={"color": "#4a6480", "fontSize": "0.8rem"},
                ),
            ),
        ),
    ]),

    # ── AI Benchmark Analysis ─────────────────────────────────────────
    html.Hr(style={"borderColor": CARD_BORDER, "margin": "20px 0"}),
    dbc.Row([
        dbc.Col([
            dbc.Button(
                [html.Span("\U0001f916 "),
                 "Run AI Benchmark Analysis"],
                id="btn-nvidia-ai-analysis", size="sm", className="mb-3",
                style={"backgroundColor": "#1a3a5c",
                       "border": "1px solid #2d6aad",
                       "color": "#539fe5", "fontWeight": "700",
                       "borderRadius": "4px", "fontSize": "0.85rem"}),
            html.Span(id="nvidia-ai-status",
                      style={"color": "#6a8aaa", "fontSize": "0.8rem",
                             "marginLeft": "12px"}),
        ], width="auto"),
    ]),
    dbc.Row([
        dbc.Col([dbc.Card([
            dbc.CardHeader([
                html.Span("\U0001f916 ", style={"fontSize": "1rem"}),
                "AI Performance Analysis",
            ], style={**NV_HEADER_STYLE,
                      "borderLeft": "3px solid #539fe5"}),
            dbc.CardBody(id="nvidia-ai-perf-body",
                         style={"maxHeight": "320px", "overflowY": "auto",
                                "fontSize": "0.85rem"}),
        ], style=NV_CARD_STYLE)], md=6),
        dbc.Col([dbc.Card([
            dbc.CardHeader([
                html.Span("\u26a1 ", style={"fontSize": "1rem"}),
                "AI Network & Communication Analysis",
            ], style={**NV_HEADER_STYLE,
                      "borderLeft": "3px solid #FFCE56"}),
            dbc.CardBody(id="nvidia-ai-network-body",
                         style={"maxHeight": "320px", "overflowY": "auto",
                                "fontSize": "0.85rem"}),
        ], style=NV_CARD_STYLE)], md=6),
    ], className="mb-3 g-2"),
], id="tab-benchmarks", style={"display": "none"})
