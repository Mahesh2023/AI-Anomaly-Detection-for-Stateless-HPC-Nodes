"""
Layout for the Benchmarking tab — STREAM Memory Bandwidth + HPL Linpack + FIO Storage I/O.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from components.ui_helpers import page_banner
from config import CARD_BORDER, NV_CARD_STYLE, NV_HEADER_STYLE

tab_benchmarking = html.Div([
    page_banner(
        "Benchmarking",
        "STREAM memory bandwidth · HPL Linpack (GFlops) · FIO Storage I/O — runs on all cluster nodes via SLURM.",
        icon="◆", icon_color="#9b59b6",
    ),

    html.Div(id="benchmarking-last-updated", className="text-muted small text-end mb-2"),

    # ── STREAM Section ────────────────────────────────────────────
    dbc.Card([
        dbc.CardHeader([
            html.Span("💾 ", style={"marginRight": "4px"}),
            html.Span("STREAM Memory Bandwidth Benchmark", style={"fontWeight": "600"}),
            html.Span(" — CPU TRIAD (MB/s) · GPU TRIAD (GB/s) per node",
                      style={"color": "#4a6480", "fontSize": "0.78rem", "marginLeft": "8px"}),
        ], style={**NV_HEADER_STYLE, "borderLeft": "3px solid #3498db"}),
        dbc.CardBody([
            dbc.Row([
                dbc.Col([
                    dbc.Button("▶ Run STREAM", id="btn-run-stream", size="sm",
                               style={"backgroundColor": "#0e2233",
                                      "border": "1px solid #3498db",
                                      "color": "#3498db", "fontWeight": "600",
                                      "borderRadius": "4px", "fontSize": "0.82rem"}),
                    dbc.Button("CSV", id="btn-stream-csv", size="sm", outline=True,
                               color="secondary", className="ms-2"),
                    dcc.Download(id="stream-download"),
                ], width="auto"),
                dbc.Col([
                    html.Span(id="stream-status-text",
                              style={"fontSize": "0.82rem", "color": "#4a6480"}),
                ], className="d-flex align-items-center"),
            ], className="mb-3", align="center"),

            dcc.Loading(
                id="loading-stream-results",
                type="circle",
                color="#FF9900",
                children=[
                    dbc.Row([
                        dbc.Col([dbc.Card([
                            dbc.CardHeader("CPU TRIAD Bandwidth (MB/s) — higher is better",
                                           style=NV_HEADER_STYLE),
                            dbc.CardBody([dcc.Graph(id="stream-cpu-chart",
                                                   config={"displayModeBar": False})]),
                        ], style=NV_CARD_STYLE)], md=6),
                        dbc.Col([dbc.Card([
                            dbc.CardHeader("GPU TRIAD Bandwidth (GB/s) — higher is better",
                                           style=NV_HEADER_STYLE),
                            dbc.CardBody([dcc.Graph(id="stream-gpu-chart",
                                                   config={"displayModeBar": False})]),
                        ], style=NV_CARD_STYLE)], md=6),
                    ], className="mb-3 g-2"),

                    dbc.Row([
                        dbc.Col([dbc.Card([
                            dbc.CardHeader("All STREAM Kernels per Node (MB/s)",
                                           style={**NV_HEADER_STYLE,
                                                  "borderLeft": "3px solid #3498db"}),
                            dbc.CardBody([dcc.Graph(id="stream-kernels-chart",
                                                   config={"displayModeBar": False})]),
                        ], style=NV_CARD_STYLE)], md=12),
                    ], className="mb-2 g-2"),

                    html.Div(id="stream-results-table"),
                ],
            ),
        ], style={"padding": "14px"}),
    ], style=NV_CARD_STYLE, className="mb-3"),

    # ── HPL Section ───────────────────────────────────────────────
    dbc.Card([
        dbc.CardHeader([
            html.Span("⚡ ", style={"marginRight": "4px"}),
            html.Span("HPL Linpack Benchmark", style={"fontWeight": "600"}),
            html.Span(" — GFlops/s per node · matrix size auto-scaled to 80% RAM",
                      style={"color": "#4a6480", "fontSize": "0.78rem", "marginLeft": "8px"}),
        ], style={**NV_HEADER_STYLE, "borderLeft": "3px solid #f39c12"}),
        dbc.CardBody([
            dbc.Row([
                dbc.Col([
                    dbc.Button("▶ Run HPL", id="btn-run-hpl", size="sm",
                               style={"backgroundColor": "#1e1a0e",
                                      "border": "1px solid #f39c12",
                                      "color": "#f39c12", "fontWeight": "600",
                                      "borderRadius": "4px", "fontSize": "0.82rem"}),
                    dbc.Button("CSV", id="btn-hpl-csv", size="sm", outline=True,
                               color="secondary", className="ms-2"),
                    dcc.Download(id="hpl-download"),
                ], width="auto"),
                dbc.Col([
                    html.Span(id="hpl-status-text",
                              style={"fontSize": "0.82rem", "color": "#4a6480"}),
                ], className="d-flex align-items-center"),
            ], className="mb-3", align="center"),

            dcc.Loading(
                id="loading-hpl-results",
                type="circle",
                color="#FF9900",
                children=[
                    dbc.Row([
                        dbc.Col([dbc.Card([
                            dbc.CardHeader("HPL GFlops/s per Node — higher is better",
                                           style={**NV_HEADER_STYLE,
                                                  "borderLeft": "3px solid #f39c12"}),
                            dbc.CardBody([dcc.Graph(id="hpl-gflops-chart",
                                                   config={"displayModeBar": False})]),
                        ], style=NV_CARD_STYLE)], md=8),
                        dbc.Col([dbc.Card([
                            dbc.CardHeader("HPL Summary", style=NV_HEADER_STYLE),
                            dbc.CardBody(id="hpl-summary-body",
                                         style={"fontSize": "0.83rem",
                                                "maxHeight": "280px", "overflowY": "auto"}),
                        ], style=NV_CARD_STYLE)], md=4),
                    ], className="mb-2 g-2"),

                    html.Div(id="hpl-results-table"),
                ],
            ),
        ], style={"padding": "14px"}),
    ], style=NV_CARD_STYLE, className="mb-3"),

    # ── FIO Storage I/O Section ───────────────────────────────────
    dbc.Card([
        dbc.CardHeader([
            html.Span("💿 ", style={"marginRight": "4px"}),
            html.Span("Storage I/O (FIO) Benchmark", style={"fontWeight": "600"}),
            html.Span(" — Sequential & Random R/W throughput · IOPS · Latency per node",
                      style={"color": "#4a6480", "fontSize": "0.78rem", "marginLeft": "8px"}),
        ], style={**NV_HEADER_STYLE, "borderLeft": "3px solid #1abc9c"}),
        dbc.CardBody([
            dbc.Row([
                dbc.Col([
                    dbc.Button("▶ Run FIO", id="btn-run-fio", size="sm",
                               style={"backgroundColor": "#0e2220",
                                      "border": "1px solid #1abc9c",
                                      "color": "#1abc9c", "fontWeight": "600",
                                      "borderRadius": "4px", "fontSize": "0.82rem"}),
                    dbc.Button("CSV", id="btn-fio-csv", size="sm", outline=True,
                               color="secondary", className="ms-2"),
                    dcc.Download(id="fio-download"),
                ], width="auto"),
                dbc.Col([
                    html.Span(id="fio-status-text",
                              style={"fontSize": "0.82rem", "color": "#4a6480"}),
                ], className="d-flex align-items-center"),
            ], className="mb-3", align="center"),

            dcc.Loading(
                id="loading-fio-results",
                type="circle",
                color="#FF9900",
                children=[
                    dbc.Row([
                        dbc.Col([dbc.Card([
                            dbc.CardHeader("Sequential Throughput (MB/s) — higher is better",
                                           style={**NV_HEADER_STYLE,
                                                  "borderLeft": "3px solid #1abc9c"}),
                            dbc.CardBody([dcc.Graph(id="fio-seq-chart",
                                                   config={"displayModeBar": False})]),
                        ], style=NV_CARD_STYLE)], md=6),
                        dbc.Col([dbc.Card([
                            dbc.CardHeader("Random 4K IOPS — higher is better",
                                           style={**NV_HEADER_STYLE,
                                                  "borderLeft": "3px solid #e67e22"}),
                            dbc.CardBody([dcc.Graph(id="fio-iops-chart",
                                                   config={"displayModeBar": False})]),
                        ], style=NV_CARD_STYLE)], md=6),
                    ], className="mb-3 g-2"),

                    dbc.Row([
                        dbc.Col([dbc.Card([
                            dbc.CardHeader("Latency Comparison (us) — lower is better",
                                           style={**NV_HEADER_STYLE,
                                                  "borderLeft": "3px solid #e74c3c"}),
                            dbc.CardBody([dcc.Graph(id="fio-latency-chart",
                                                   config={"displayModeBar": False})]),
                        ], style=NV_CARD_STYLE)], md=6),
                        dbc.Col([dbc.Card([
                            dbc.CardHeader("FIO Summary", style=NV_HEADER_STYLE),
                            dbc.CardBody(id="fio-summary-body",
                                         style={"fontSize": "0.83rem",
                                                "maxHeight": "280px", "overflowY": "auto"}),
                        ], style=NV_CARD_STYLE)], md=6),
                    ], className="mb-2 g-2"),

                    html.Div(id="fio-results-table"),
                ],
            ),
        ], style={"padding": "14px"}),
    ], style=NV_CARD_STYLE, className="mb-3"),

    dcc.Interval(id="stream-poll-interval", interval=6000, disabled=True),
    dcc.Interval(id="hpl-poll-interval",    interval=8000, disabled=True),
    dcc.Interval(id="fio-poll-interval",    interval=7000, disabled=True),

    # ── AI Benchmark Analysis ──────────────────────────────────────
    html.Hr(style={"borderColor": CARD_BORDER, "margin": "20px 0"}),
    dbc.Row([
        dbc.Col([
            dbc.Button(
                [html.Span("🤖 "), "Run AI Analysis on STREAM & HPL"],
                id="btn-bench-ai-analysis", size="sm", className="mb-3",
                style={"backgroundColor": "#1a3a5c", "border": "1px solid #2d6aad",
                       "color": "#539fe5", "fontWeight": "700",
                       "borderRadius": "4px", "fontSize": "0.85rem"},
            ),
            html.Span(id="bench-ai-status",
                      style={"color": "#6a8aaa", "fontSize": "0.8rem",
                             "marginLeft": "12px"}),
        ], width="auto"),
    ]),
    dbc.Row([
        dbc.Col([dbc.Card([
            dbc.CardHeader([
                html.Span("🤖 ", style={"fontSize": "1rem"}),
                "AI STREAM Analysis",
            ], style={**NV_HEADER_STYLE, "borderLeft": "3px solid #3498db"}),
            dbc.CardBody(id="bench-ai-stream-body",
                         style={"maxHeight": "280px", "overflowY": "auto",
                                "fontSize": "0.85rem"}),
        ], style=NV_CARD_STYLE)], md=6),
        dbc.Col([dbc.Card([
            dbc.CardHeader([
                html.Span("🤖 ", style={"fontSize": "1rem"}),
                "AI HPL Analysis",
            ], style={**NV_HEADER_STYLE, "borderLeft": "3px solid #f39c12"}),
            dbc.CardBody(id="bench-ai-hpl-body",
                         style={"maxHeight": "280px", "overflowY": "auto",
                                "fontSize": "0.85rem"}),
        ], style=NV_CARD_STYLE)], md=6),
    ], className="mb-3 g-2"),

], id="tab-benchmarking", style={"display": "none"})
