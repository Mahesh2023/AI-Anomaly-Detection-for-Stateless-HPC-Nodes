"""
Callbacks for the Benchmarking tab — STREAM + HPL + FIO.
"""
from __future__ import annotations

import json
import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

import plotly.graph_objs as go
from dash import Input, Output, html, no_update

import state
from app import app
from components.ui_helpers import empty_fig, skeleton_fig
from config import CHART_LAYOUT
from settings import OUTPUTS_DIR

_SAFE_OUTPUT_DIR = OUTPUTS_DIR.resolve()


def _safe_load_json(file_path: str | Path) -> Any:
    """Load JSON from a file path, validating it's within the outputs directory."""
    resolved = Path(file_path).resolve()
    if not str(resolved).startswith(str(_SAFE_OUTPUT_DIR.resolve())):
        raise ValueError(f"Path outside outputs directory: {file_path}")
    return json.loads(resolved.read_text(errors="replace"))


_BLUE   = "#3498db"
_ORANGE = "#f39c12"
_GREEN  = "#2ecc71"
_PURPLE = "#9b59b6"
_TEAL   = "#1abc9c"
_RED    = "#e74c3c"
_COLORS = [_BLUE, _GREEN, _ORANGE, _PURPLE, _TEAL, _RED]


# ── Helpers ───────────────────────────────────────────────────────

def _load_latest(prefix: str) -> dict[str, Any] | None:
    """Return parsed JSON of the most recent outputs/<prefix>_*.json, or None."""
    files = sorted(OUTPUTS_DIR.glob(f"{prefix}_*.json"),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    for f in files:
        try:
            return json.loads(f.read_text())
        except Exception:
            continue
    return None


def _node_table_row(node: str, color: str, cells: list[str]) -> html.Tr:
    """One table row: node name + data cells."""
    return html.Tr([
        html.Td(node, style={"color": color, "fontWeight": "600",
                              "fontFamily": "monospace", "fontSize": "0.78rem",
                              "padding": "4px 10px", "whiteSpace": "nowrap"}),
        *[html.Td(c, style={"color": "#c8d4e0", "fontSize": "0.78rem",
                             "padding": "4px 10px", "textAlign": "right"})
          for c in cells],
    ])


# ─────────────────────────────────────────────────────────────────
# STREAM
# ─────────────────────────────────────────────────────────────────

def _render_stream(data: dict[str, Any] | None) -> tuple[go.Figure, go.Figure, go.Figure, html.Div]:
    """Return (cpu_fig, gpu_fig, kernels_fig, table_div) from stream JSON."""
    if not data:
        return empty_fig(), empty_fig(), empty_fig(), html.Div()

    nodes_data = data.get("nodes") or data  # legacy: top-level was nodes dict
    if not isinstance(nodes_data, dict):
        return empty_fig(), empty_fig(), empty_fig(), html.Div()

    nodes    = sorted(nodes_data.keys())
    cpu_vals = [nodes_data[n].get("cpu", {}).get("triad_mbs", 0) or 0 for n in nodes]

    base_layout = {**CHART_LAYOUT, "height": 260,
                   "margin": {"t": 10, "b": 50, "l": 60, "r": 10},
                   "plot_bgcolor": "#0d1926", "paper_bgcolor": "#0d1926"}

    # ── CPU Triad bar ────────────────────────────────────────────
    cpu_fig = go.Figure(
        go.Bar(x=nodes, y=cpu_vals, marker_color=_BLUE,
               text=[f"{v:,.0f}" for v in cpu_vals], textposition="outside",
               hovertemplate="%{x}<br>Triad: %{y:,.0f} MB/s<extra></extra>"),
        layout={**base_layout,
                "yaxis": {"title": "MB/s", "gridcolor": "#1a2f47",
                          "color": "#8da8c4", "tickfont": {"color": "#8da8c4"}},
                "xaxis": {"gridcolor": "#1a2f47", "color": "#8da8c4",
                          "tickfont": {"color": "#8da8c4", "size": 10}}},
    )

    # ── GPU Triad bar ────────────────────────────────────────────
    gpu_nodes, gpu_vals = [], []
    for n in nodes:
        gpus = nodes_data[n].get("gpus", [])
        for g in gpus:
            label = f"{n}\n{g.get('name', 'GPU')[:12]}"
            gpu_nodes.append(label)
            gpu_vals.append(g.get("triad_gbps", 0) or 0)

    gpu_fig = go.Figure(
        go.Bar(x=gpu_nodes if gpu_nodes else ["No GPUs"],
               y=gpu_vals if gpu_vals else [0],
               marker_color=_PURPLE,
               text=[f"{v:.1f}" for v in gpu_vals] if gpu_vals else ["—"],
               textposition="outside",
               hovertemplate="%{x}<br>Triad: %{y:.1f} GB/s<extra></extra>"),
        layout={**base_layout,
                "yaxis": {"title": "GB/s", "gridcolor": "#1a2f47",
                          "color": "#8da8c4", "tickfont": {"color": "#8da8c4"}},
                "xaxis": {"gridcolor": "#1a2f47", "color": "#8da8c4",
                          "tickfont": {"color": "#8da8c4", "size": 10}}},
    )

    # ── All kernels grouped bar ──────────────────────────────────
    kernels = ["copy_mbs", "scale_mbs", "add_mbs", "triad_mbs"]
    k_labels = ["Copy", "Scale", "Add", "Triad"]
    kernel_traces = []
    for k, label, color in zip(kernels, k_labels, _COLORS):
        vals = [nodes_data[n].get("cpu", {}).get(k, 0) or 0 for n in nodes]
        kernel_traces.append(go.Bar(
            name=label, x=nodes, y=vals, marker_color=color,
            hovertemplate=f"{label}: %{{y:,.0f}} MB/s<extra></extra>",
        ))
    kernels_fig = go.Figure(
        data=kernel_traces,
        layout={**base_layout, "height": 300, "barmode": "group",
                "legend": {"orientation": "h", "y": -0.25,
                           "font": {"color": "#8da8c4", "size": 11}},
                "yaxis": {"title": "MB/s", "gridcolor": "#1a2f47",
                          "color": "#8da8c4", "tickfont": {"color": "#8da8c4"}},
                "xaxis": {"gridcolor": "#1a2f47", "color": "#8da8c4",
                          "tickfont": {"color": "#8da8c4", "size": 10}}},
    )

    # ── Summary table ────────────────────────────────────────────
    header_cells = ["Copy", "Scale", "Add", "Triad (MB/s)", "Threads", "GPU Triad (GB/s)"]
    rows = []
    for i, n in enumerate(nodes):
        cpu  = nodes_data[n].get("cpu", {})
        gpus = nodes_data[n].get("gpus", [])
        gpu_triad = ", ".join(f"{g.get('triad_gbps', 0):.1f}" for g in gpus) or "—"
        rows.append(_node_table_row(n, _COLORS[i % len(_COLORS)], [
            f"{cpu.get('copy_mbs', 0):,.0f}",
            f"{cpu.get('scale_mbs', 0):,.0f}",
            f"{cpu.get('add_mbs', 0):,.0f}",
            f"{cpu.get('triad_mbs', 0):,.0f}",
            str(cpu.get("threads", "—")),
            gpu_triad,
        ]))

    ts  = data.get("timestamp", "")[:19].replace("T", " ")
    jid = data.get("job_id", "—")
    table = html.Div([
        html.Div([
            html.Span(f"Job {jid}  ·  {ts} UTC",
                      style={"color": "#4a6480", "fontSize": "0.73rem"}),
        ], style={"marginBottom": "6px"}),
        html.Table([
            html.Thead(html.Tr([
                html.Th("Node", style={"color": "#8da8c4", "fontSize": "0.75rem",
                                       "padding": "3px 10px", "textAlign": "left"}),
                *[html.Th(h, style={"color": "#8da8c4", "fontSize": "0.75rem",
                                    "padding": "3px 10px", "textAlign": "right"})
                  for h in header_cells],
            ])),
            html.Tbody(rows),
        ], style={"width": "100%", "borderCollapse": "collapse",
                  "backgroundColor": "#0d1926", "borderRadius": "4px"}),
    ], style={"marginTop": "10px", "overflowX": "auto"})

    return cpu_fig, gpu_fig, kernels_fig, table


# ── STREAM: submit ────────────────────────────────────────────────
@app.callback(
    Output("stream-status-text",   "children"),
    Output("stream-poll-interval", "disabled"),
    Input("btn-run-stream",        "n_clicks"),
    prevent_initial_call=True,
)
def start_stream(n_clicks: int | None) -> tuple[Any, bool]:
    with state.stream_lock:
        if state.stream_state["status"] == "running":
            return html.Span("STREAM already running…",
                             className="loading-status"), False
        state.stream_state.update(
            {"status": "running", "job_id": None, "results": None, "error": None}
        )

    def _run():
        try:
            from submit_stream import run_stream_benchmark
            job_id = run_stream_benchmark()
            # Load the saved JSON
            files = sorted(OUTPUTS_DIR.glob("stream_*.json"),
                           key=lambda p: p.stat().st_mtime, reverse=True)
            result = json.loads(files[0].read_text()) if files else {}
            with state.stream_lock:
                state.stream_state.update(
                    {"status": "done", "job_id": job_id, "results": result, "error": None}
                )
        except Exception as exc:
            with state.stream_lock:
                state.stream_state.update(
                    {"status": "error", "results": None, "error": str(exc)}
                )

    threading.Thread(target=_run, daemon=True).start()
    return html.Span("Submitting STREAM benchmark to SLURM…",
                     className="loading-status"), False


# ── STREAM: poll status ───────────────────────────────────────────
@app.callback(
    Output("stream-status-text",   "children", allow_duplicate=True),
    Output("stream-poll-interval", "disabled", allow_duplicate=True),
    Input("stream-poll-interval",  "n_intervals"),
    prevent_initial_call=True,
)
def poll_stream(n: int | None) -> tuple[Any, bool]:
    with state.stream_lock:
        st = state.stream_state.copy()
    if st["status"] == "running":
        jid = st.get("job_id") or ""
        msg = f"STREAM running (Job {jid})…" if jid else "STREAM running…"
        return html.Span(msg, className="loading-status"), False
    if st["status"] == "done":
        jid = st.get("job_id", "—")
        return html.Span(f"✓ Complete — Job {jid}",
                         style={"color": _GREEN, "fontWeight": "600"}), True
    if st["status"] == "error":
        return html.Span(f"✗ {st['error']}",
                         style={"color": "#e74c3c"}), True
    return no_update, True


# ── STREAM: render charts ─────────────────────────────────────────
@app.callback(
    Output("stream-cpu-chart",          "figure"),
    Output("stream-gpu-chart",          "figure"),
    Output("stream-kernels-chart",      "figure"),
    Output("stream-results-table",      "children"),
    Output("benchmarking-last-updated", "children"),
    Input("auto-refresh",               "n_intervals"),
    Input("stream-poll-interval",       "n_intervals"),
)
def update_stream_charts(_r: int | None, _p: int | None) -> tuple[go.Figure, go.Figure, go.Figure, Any, str]:
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    timestamp_str = f"Last updated: {now_str}"
    with state.stream_lock:
        st = state.stream_state.copy()

    if st["status"] == "idle":
        saved = _load_latest("stream")
        if saved:
            with state.stream_lock:
                state.stream_state.update(
                    {"status": "done", "results": saved, "error": None}
                )
            cpu_fig, gpu_fig, kernels_fig, table = _render_stream(saved)
            return cpu_fig, gpu_fig, kernels_fig, table, timestamp_str
        return empty_fig(), empty_fig(), empty_fig(), html.Div(
            "Click '▶ Run STREAM' to benchmark memory bandwidth on all cluster nodes.",
            style={"color": "#4a6480", "fontSize": "0.82rem"},
        ), timestamp_str

    if st["status"] == "running":
        msg = "Running STREAM benchmark…"
        return skeleton_fig(), skeleton_fig(), skeleton_fig(), html.Div(
            msg, style={"color": "#f39c12", "fontSize": "0.82rem"},
        ), timestamp_str

    if st["status"] == "error":
        err = html.Div([
            html.Span("✗ ", style={"color": "#e74c3c"}),
            html.Span(st["error"], style={"color": "#e74c3c", "fontSize": "0.82rem"}),
        ])
        return empty_fig(), empty_fig(), empty_fig(), err, timestamp_str

    cpu_fig, gpu_fig, kernels_fig, table = _render_stream(st.get("results"))
    return cpu_fig, gpu_fig, kernels_fig, table, timestamp_str


# ─────────────────────────────────────────────────────────────────
# HPL
# ─────────────────────────────────────────────────────────────────

def _render_hpl(data: dict[str, Any] | None) -> tuple[go.Figure, html.Div, html.Div]:
    """Return (gflops_fig, summary_div, table_div) from HPL JSON."""
    if not data:
        return empty_fig(), html.Div(), html.Div()

    nodes_data = data.get("nodes", {})
    if not nodes_data:
        return empty_fig(), html.Div("No node data."), html.Div()

    nodes  = sorted(nodes_data.keys())
    gflops = [nodes_data[n].get("gflops", 0) or 0 for n in nodes]
    total  = sum(gflops)

    base_layout = {**CHART_LAYOUT, "height": 300,
                   "margin": {"t": 10, "b": 60, "l": 70, "r": 20},
                   "plot_bgcolor": "#0d1926", "paper_bgcolor": "#0d1926"}

    gflops_fig = go.Figure(
        go.Bar(
            x=nodes, y=gflops,
            marker_color=[_ORANGE] * len(nodes),
            text=[f"{v:.1f}" for v in gflops], textposition="outside",
            hovertemplate="%{x}<br>GFlops/s: %{y:.2f}<extra></extra>",
        ),
        layout={**base_layout,
                "yaxis": {"title": "GFlops/s", "gridcolor": "#1a2f47",
                          "color": "#8da8c4", "tickfont": {"color": "#8da8c4"}},
                "xaxis": {"gridcolor": "#1a2f47", "color": "#8da8c4",
                          "tickfont": {"color": "#8da8c4", "size": 10}}},
    )

    ts  = data.get("timestamp", "")[:19].replace("T", " ")
    jid = data.get("job_id", "—")
    part = data.get("partition", "—")

    summary = html.Div([
        html.Div([
            html.Span("Total GFlops/s", style={"color": "#8da8c4",
                                                "fontSize": "0.75rem",
                                                "textTransform": "uppercase",
                                                "letterSpacing": "0.05em"}),
            html.Div(f"{total:.2f}", style={"color": _ORANGE, "fontSize": "1.6rem",
                                             "fontWeight": "700", "lineHeight": "1.2"}),
            html.Span("across all nodes", style={"color": "#4a6480",
                                                  "fontSize": "0.72rem"}),
        ], style={"textAlign": "center", "marginBottom": "12px",
                  "padding": "10px", "backgroundColor": "#111d2b",
                  "borderRadius": "6px"}),
        *[html.Div([
            html.Span(n, style={"color": _COLORS[i % len(_COLORS)],
                                 "fontWeight": "600", "fontSize": "0.8rem",
                                 "fontFamily": "monospace"}),
            html.Span(f"  {nodes_data[n].get('gflops', 0):.2f} GFlops",
                      style={"color": "#c8d4e0", "fontSize": "0.78rem"}),
            html.Span(f"  N={nodes_data[n].get('n', '?')}  "
                      f"RAM={nodes_data[n].get('mem_gb', '?')} GB",
                      style={"color": "#4a6480", "fontSize": "0.72rem",
                             "marginLeft": "6px"}),
        ], style={"marginBottom": "4px"})
          for i, n in enumerate(nodes)],
        html.Hr(style={"borderColor": "#213a52", "margin": "8px 0"}),
        html.Span(f"Job {jid}  ·  {part}  ·  {ts} UTC",
                  style={"color": "#4a6480", "fontSize": "0.71rem"}),
    ])

    rows = []
    for i, n in enumerate(nodes):
        nd = nodes_data[n]
        err = nd.get("error") or ""
        rows.append(_node_table_row(n, _COLORS[i % len(_COLORS)], [
            f"{nd.get('gflops', 0):.2f}",
            str(nd.get("n", "—")),
            f"{nd.get('mem_gb', '?')} GB",
            f"{nd.get('elapsed_sec', 0):.1f}s",
            err[:40] if err else "—",
        ]))

    table = html.Div([
        html.Table([
            html.Thead(html.Tr([
                html.Th(h, style={"color": "#8da8c4", "fontSize": "0.75rem",
                                  "padding": "3px 10px",
                                  "textAlign": "left" if i == 0 else "right"})
                for i, h in enumerate(["Node", "GFlops/s", "N", "RAM", "Time", "Notes"])
            ])),
            html.Tbody(rows),
        ], style={"width": "100%", "borderCollapse": "collapse",
                  "backgroundColor": "#0d1926", "borderRadius": "4px"}),
    ], style={"marginTop": "10px", "overflowX": "auto"})

    return gflops_fig, summary, table


# ── HPL: submit ───────────────────────────────────────────────────
@app.callback(
    Output("hpl-status-text",   "children"),
    Output("hpl-poll-interval", "disabled"),
    Input("btn-run-hpl",        "n_clicks"),
    prevent_initial_call=True,
)
def start_hpl(n_clicks: int | None) -> tuple[Any, bool]:
    with state.hpl_lock:
        if state.hpl_state["status"] == "running":
            return html.Span("HPL already running…",
                             className="loading-status"), False
        state.hpl_state.update(
            {"status": "running", "job_id": None, "results": None, "error": None}
        )

    def _run():
        try:
            from submit_hpl import run_hpl_benchmark
            job_id = run_hpl_benchmark()
            files = sorted(OUTPUTS_DIR.glob("hpl_*.json"),
                           key=lambda p: p.stat().st_mtime, reverse=True)
            result = json.loads(files[0].read_text()) if files else {}
            with state.hpl_lock:
                state.hpl_state.update(
                    {"status": "done", "job_id": job_id, "results": result, "error": None}
                )
        except Exception as exc:
            with state.hpl_lock:
                state.hpl_state.update(
                    {"status": "error", "results": None, "error": str(exc)}
                )

    threading.Thread(target=_run, daemon=True).start()
    return html.Span("Submitting HPL to SLURM…",
                     className="loading-status"), False


# ── HPL: poll status ──────────────────────────────────────────────
@app.callback(
    Output("hpl-status-text",   "children", allow_duplicate=True),
    Output("hpl-poll-interval", "disabled", allow_duplicate=True),
    Input("hpl-poll-interval",  "n_intervals"),
    prevent_initial_call=True,
)
def poll_hpl(n: int | None) -> tuple[Any, bool]:
    with state.hpl_lock:
        st = state.hpl_state.copy()
    if st["status"] == "running":
        jid = st.get("job_id") or ""
        msg = f"HPL running (Job {jid})…" if jid else "HPL running…"
        return html.Span(msg, className="loading-status"), False
    if st["status"] == "done":
        jid = st.get("job_id", "—")
        return html.Span(f"✓ Complete — Job {jid}",
                         style={"color": _GREEN, "fontWeight": "600"}), True
    if st["status"] == "error":
        return html.Span(f"✗ {st['error']}",
                         style={"color": "#e74c3c"}), True
    return no_update, True


# ── HPL: render charts ────────────────────────────────────────────
@app.callback(
    Output("hpl-gflops-chart",  "figure"),
    Output("hpl-summary-body",  "children"),
    Output("hpl-results-table", "children"),
    Input("auto-refresh",       "n_intervals"),
    Input("hpl-poll-interval",  "n_intervals"),
)
def update_hpl_charts(_r: int | None, _p: int | None) -> tuple[go.Figure, Any, Any]:
    with state.hpl_lock:
        st = state.hpl_state.copy()

    if st["status"] == "idle":
        saved = _load_latest("hpl")
        if saved:
            with state.hpl_lock:
                state.hpl_state.update(
                    {"status": "done", "results": saved, "error": None}
                )
            return _render_hpl(saved)
        return empty_fig(), html.Div(
            "Click '▶ Run HPL' to run the Linpack benchmark on all cluster nodes.",
            style={"color": "#4a6480", "fontSize": "0.82rem"},
        ), html.Div()

    if st["status"] == "running":
        return skeleton_fig(), html.Div(
            "HPL Linpack running — this may take several minutes…",
            style={"color": _ORANGE, "fontSize": "0.82rem"},
        ), html.Div()

    if st["status"] == "error":
        err = html.Div([
            html.Span("✗ ", style={"color": "#e74c3c"}),
            html.Span(st["error"], style={"color": "#e74c3c", "fontSize": "0.82rem"}),
        ])
        return empty_fig(), err, html.Div()

    return _render_hpl(st.get("results"))


# ─────────────────────────────────────────────────────────────────
# FIO Storage I/O
# ─────────────────────────────────────────────────────────────────

def _render_fio(data: dict[str, Any] | None) -> tuple[go.Figure, go.Figure, go.Figure, html.Div, html.Div]:
    """Return (seq_fig, iops_fig, latency_fig, summary_div, table_div) from FIO JSON."""
    if not data:
        return empty_fig(), empty_fig(), empty_fig(), html.Div(), html.Div()

    nodes_data = data.get("nodes", {})
    if not nodes_data:
        return empty_fig(), empty_fig(), empty_fig(), html.Div("No node data."), html.Div()

    nodes = sorted(nodes_data.keys())

    base_layout = {**CHART_LAYOUT, "height": 300,
                   "margin": {"t": 10, "b": 60, "l": 70, "r": 20},
                   "plot_bgcolor": "#0d1926", "paper_bgcolor": "#0d1926"}

    # ── Sequential throughput grouped bar ─────────────────────────
    seq_w_vals = []
    seq_r_vals = []
    for n in nodes:
        sw = nodes_data[n].get("SEQ_WRITE", {}).get("parsed", {})
        sr = nodes_data[n].get("SEQ_READ", {}).get("parsed", {})
        try:
            seq_w_vals.append(float(sw.get("bw_mbs", 0)))
        except (ValueError, TypeError):
            seq_w_vals.append(0)
        try:
            seq_r_vals.append(float(sr.get("bw_mbs", 0)))
        except (ValueError, TypeError):
            seq_r_vals.append(0)

    seq_fig = go.Figure(
        data=[
            go.Bar(name="Seq Write", x=nodes, y=seq_w_vals, marker_color=_TEAL,
                   text=[f"{v:.0f}" for v in seq_w_vals], textposition="outside",
                   hovertemplate="%{x}<br>Seq Write: %{y:.1f} MB/s<extra></extra>"),
            go.Bar(name="Seq Read", x=nodes, y=seq_r_vals, marker_color=_BLUE,
                   text=[f"{v:.0f}" for v in seq_r_vals], textposition="outside",
                   hovertemplate="%{x}<br>Seq Read: %{y:.1f} MB/s<extra></extra>"),
        ],
        layout={**base_layout, "barmode": "group",
                "legend": {"orientation": "h", "y": -0.25,
                           "font": {"color": "#8da8c4", "size": 11}},
                "yaxis": {"title": "MB/s", "gridcolor": "#1a2f47",
                          "color": "#8da8c4", "tickfont": {"color": "#8da8c4"}},
                "xaxis": {"gridcolor": "#1a2f47", "color": "#8da8c4",
                          "tickfont": {"color": "#8da8c4", "size": 10}}},
    )

    # ── Random 4K IOPS grouped bar ────────────────────────────────
    rw_iops = []
    rr_iops = []
    for n in nodes:
        rw = nodes_data[n].get("RAND_WRITE", {}).get("parsed", {})
        rr = nodes_data[n].get("RAND_READ", {}).get("parsed", {})
        try:
            rw_iops.append(float(rw.get("iops", 0)))
        except (ValueError, TypeError):
            rw_iops.append(0)
        try:
            rr_iops.append(float(rr.get("iops", 0)))
        except (ValueError, TypeError):
            rr_iops.append(0)

    iops_fig = go.Figure(
        data=[
            go.Bar(name="Rand Write IOPS", x=nodes, y=rw_iops, marker_color="#e67e22",
                   text=[f"{v:,.0f}" for v in rw_iops], textposition="outside",
                   hovertemplate="%{x}<br>Rand Write: %{y:,.0f} IOPS<extra></extra>"),
            go.Bar(name="Rand Read IOPS", x=nodes, y=rr_iops, marker_color=_ORANGE,
                   text=[f"{v:,.0f}" for v in rr_iops], textposition="outside",
                   hovertemplate="%{x}<br>Rand Read: %{y:,.0f} IOPS<extra></extra>"),
        ],
        layout={**base_layout, "barmode": "group",
                "legend": {"orientation": "h", "y": -0.25,
                           "font": {"color": "#8da8c4", "size": 11}},
                "yaxis": {"title": "IOPS", "gridcolor": "#1a2f47",
                          "color": "#8da8c4", "tickfont": {"color": "#8da8c4"}},
                "xaxis": {"gridcolor": "#1a2f47", "color": "#8da8c4",
                          "tickfont": {"color": "#8da8c4", "size": 10}}},
    )

    # ── Latency comparison bar ────────────────────────────────────
    sec_labels = ["Seq Write", "Seq Read", "Rand Write", "Rand Read"]
    sec_keys = ["SEQ_WRITE", "SEQ_READ", "RAND_WRITE", "RAND_READ"]
    lat_colors = [_TEAL, _BLUE, "#e67e22", _ORANGE]
    lat_traces = []
    for sec_key, label, color in zip(sec_keys, sec_labels, lat_colors):
        vals = []
        for n in nodes:
            parsed = nodes_data[n].get(sec_key, {}).get("parsed", {})
            try:
                vals.append(float(parsed.get("lat_mean_us", 0)))
            except (ValueError, TypeError):
                vals.append(0)
        lat_traces.append(go.Bar(
            name=label, x=nodes, y=vals, marker_color=color,
            hovertemplate=f"{label}: %{{y:,.1f}} us<extra></extra>",
        ))

    latency_fig = go.Figure(
        data=lat_traces,
        layout={**base_layout, "barmode": "group",
                "legend": {"orientation": "h", "y": -0.25,
                           "font": {"color": "#8da8c4", "size": 11}},
                "yaxis": {"title": "Latency (us)", "gridcolor": "#1a2f47",
                          "color": "#8da8c4", "tickfont": {"color": "#8da8c4"}},
                "xaxis": {"gridcolor": "#1a2f47", "color": "#8da8c4",
                          "tickfont": {"color": "#8da8c4", "size": 10}}},
    )

    # ── Summary panel ─────────────────────────────────────────────
    ts  = data.get("timestamp", "")[:19].replace("T", " ")
    jid = data.get("job_id", "—")

    avg_seq_w = sum(seq_w_vals) / max(len(seq_w_vals), 1)
    avg_seq_r = sum(seq_r_vals) / max(len(seq_r_vals), 1)
    avg_rw = sum(rw_iops) / max(len(rw_iops), 1)
    avg_rr = sum(rr_iops) / max(len(rr_iops), 1)

    summary = html.Div([
        html.Div([
            html.Span("Avg Sequential", style={"color": "#8da8c4",
                                                "fontSize": "0.75rem",
                                                "textTransform": "uppercase",
                                                "letterSpacing": "0.05em"}),
            html.Div(f"W: {avg_seq_w:.0f}  R: {avg_seq_r:.0f} MB/s",
                     style={"color": _TEAL, "fontSize": "1.1rem",
                            "fontWeight": "700", "lineHeight": "1.2"}),
        ], style={"textAlign": "center", "marginBottom": "8px",
                  "padding": "8px", "backgroundColor": "#111d2b",
                  "borderRadius": "6px"}),
        html.Div([
            html.Span("Avg Random 4K IOPS", style={"color": "#8da8c4",
                                                     "fontSize": "0.75rem",
                                                     "textTransform": "uppercase",
                                                     "letterSpacing": "0.05em"}),
            html.Div(f"W: {avg_rw:,.0f}  R: {avg_rr:,.0f}",
                     style={"color": _ORANGE, "fontSize": "1.1rem",
                            "fontWeight": "700", "lineHeight": "1.2"}),
        ], style={"textAlign": "center", "marginBottom": "8px",
                  "padding": "8px", "backgroundColor": "#111d2b",
                  "borderRadius": "6px"}),
        *[html.Div([
            html.Span(n, style={"color": _COLORS[i % len(_COLORS)],
                                 "fontWeight": "600", "fontSize": "0.8rem",
                                 "fontFamily": "monospace"}),
            html.Span(
                f"  SW:{float(nodes_data[n].get('SEQ_WRITE', {}).get('parsed', {}).get('bw_mbs', 0)):.0f}"
                f" SR:{float(nodes_data[n].get('SEQ_READ', {}).get('parsed', {}).get('bw_mbs', 0)):.0f} MB/s",
                style={"color": "#c8d4e0", "fontSize": "0.74rem"}),
        ], style={"marginBottom": "3px"})
          for i, n in enumerate(nodes)],
        html.Hr(style={"borderColor": "#213a52", "margin": "8px 0"}),
        html.Span(f"Job {jid}  ·  {ts} UTC",
                  style={"color": "#4a6480", "fontSize": "0.71rem"}),
    ])

    # ── Results table ─────────────────────────────────────────────
    header_cells = ["Seq W (MB/s)", "Seq R (MB/s)", "Rand W IOPS", "Rand R IOPS",
                    "Lat SW (us)", "Lat SR (us)"]
    rows = []
    for i, n in enumerate(nodes):
        sw = nodes_data[n].get("SEQ_WRITE", {}).get("parsed", {})
        sr = nodes_data[n].get("SEQ_READ", {}).get("parsed", {})
        rw = nodes_data[n].get("RAND_WRITE", {}).get("parsed", {})
        rr = nodes_data[n].get("RAND_READ", {}).get("parsed", {})
        rows.append(_node_table_row(n, _COLORS[i % len(_COLORS)], [
            f"{float(sw.get('bw_mbs', 0)):.1f}",
            f"{float(sr.get('bw_mbs', 0)):.1f}",
            f"{float(rw.get('iops', 0)):,.0f}",
            f"{float(rr.get('iops', 0)):,.0f}",
            f"{float(sw.get('lat_mean_us', 0)):,.1f}",
            f"{float(sr.get('lat_mean_us', 0)):,.1f}",
        ]))

    table = html.Div([
        html.Div([
            html.Span(f"Job {jid}  ·  {ts} UTC",
                      style={"color": "#4a6480", "fontSize": "0.73rem"}),
        ], style={"marginBottom": "6px"}),
        html.Table([
            html.Thead(html.Tr([
                html.Th("Node", style={"color": "#8da8c4", "fontSize": "0.75rem",
                                       "padding": "3px 10px", "textAlign": "left"}),
                *[html.Th(h, style={"color": "#8da8c4", "fontSize": "0.75rem",
                                    "padding": "3px 10px", "textAlign": "right"})
                  for h in header_cells],
            ])),
            html.Tbody(rows),
        ], style={"width": "100%", "borderCollapse": "collapse",
                  "backgroundColor": "#0d1926", "borderRadius": "4px"}),
    ], style={"marginTop": "10px", "overflowX": "auto"})

    return seq_fig, iops_fig, latency_fig, summary, table


# ── FIO: submit ───────────────────────────────────────────────────
@app.callback(
    Output("fio-status-text",   "children"),
    Output("fio-poll-interval", "disabled"),
    Input("btn-run-fio",        "n_clicks"),
    prevent_initial_call=True,
)
def start_fio(n_clicks: int | None) -> tuple[Any, bool]:
    with state.fio_lock:
        if state.fio_state["status"] == "running":
            return html.Span("FIO already running…",
                             className="loading-status"), False
        state.fio_state.update(
            {"status": "running", "job_id": None, "results": None, "error": None}
        )

    def _run():
        try:
            from benchmarks.fio import run_fio_benchmark
            job_id = run_fio_benchmark()
            files = sorted(OUTPUTS_DIR.glob("fio_*.json"),
                           key=lambda p: p.stat().st_mtime, reverse=True)
            result = json.loads(files[0].read_text()) if files else {}
            with state.fio_lock:
                state.fio_state.update(
                    {"status": "done", "job_id": job_id, "results": result, "error": None}
                )
        except Exception as exc:
            with state.fio_lock:
                state.fio_state.update(
                    {"status": "error", "results": None, "error": str(exc)}
                )

    threading.Thread(target=_run, daemon=True).start()
    return html.Span("Submitting FIO benchmark to SLURM…",
                     className="loading-status"), False


# ── FIO: poll status ──────────────────────────────────────────────
@app.callback(
    Output("fio-status-text",   "children", allow_duplicate=True),
    Output("fio-poll-interval", "disabled", allow_duplicate=True),
    Input("fio-poll-interval",  "n_intervals"),
    prevent_initial_call=True,
)
def poll_fio(n: int | None) -> tuple[Any, bool]:
    with state.fio_lock:
        st = state.fio_state.copy()
    if st["status"] == "running":
        jid = st.get("job_id") or ""
        msg = f"FIO running (Job {jid})…" if jid else "FIO running…"
        return html.Span(msg, className="loading-status"), False
    if st["status"] == "done":
        jid = st.get("job_id", "—")
        return html.Span(f"✓ Complete — Job {jid}",
                         style={"color": _GREEN, "fontWeight": "600"}), True
    if st["status"] == "error":
        return html.Span(f"✗ {st['error']}",
                         style={"color": "#e74c3c"}), True
    return no_update, True


# ── FIO: render charts ────────────────────────────────────────────
@app.callback(
    Output("fio-seq-chart",     "figure"),
    Output("fio-iops-chart",    "figure"),
    Output("fio-latency-chart", "figure"),
    Output("fio-summary-body",  "children"),
    Output("fio-results-table", "children"),
    Input("auto-refresh",       "n_intervals"),
    Input("fio-poll-interval",  "n_intervals"),
)
def update_fio_charts(_r: int | None, _p: int | None) -> tuple[go.Figure, go.Figure, go.Figure, Any, Any]:
    with state.fio_lock:
        st = state.fio_state.copy()

    if st["status"] == "idle":
        saved = _load_latest("fio")
        if saved:
            with state.fio_lock:
                state.fio_state.update(
                    {"status": "done", "results": saved, "error": None}
                )
            return _render_fio(saved)
        return empty_fig(), empty_fig(), empty_fig(), html.Div(
            "Click '▶ Run FIO' to benchmark storage I/O on all cluster nodes.",
            style={"color": "#4a6480", "fontSize": "0.82rem"},
        ), html.Div()

    if st["status"] == "running":
        msg = "Running FIO storage benchmark…"
        return skeleton_fig(), skeleton_fig(), skeleton_fig(), html.Div(
            msg, style={"color": _ORANGE, "fontSize": "0.82rem"},
        ), html.Div()

    if st["status"] == "error":
        err = html.Div([
            html.Span("✗ ", style={"color": "#e74c3c"}),
            html.Span(st["error"], style={"color": "#e74c3c", "fontSize": "0.82rem"}),
        ])
        return empty_fig(), empty_fig(), empty_fig(), err, html.Div()

    return _render_fio(st.get("results"))


# ── FIO: CSV download ─────────────────────────────────────────────
@app.callback(
    Output("fio-download", "data"),
    Input("btn-fio-csv",   "n_clicks"),
    prevent_initial_call=True,
)
def download_fio_csv(n_clicks: int | None) -> dict[str, str] | Any:
    """Export FIO benchmark results as CSV."""
    if not n_clicks:
        return no_update
    import csv
    import io
    latest = OUTPUTS_DIR / "latest_fio.json"
    if not latest.exists():
        return no_update
    data = json.loads(latest.read_text(errors="replace"))
    nodes_data = data.get("nodes", {})
    if not nodes_data:
        return no_update
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["node", "seq_write_mbs", "seq_read_mbs",
                     "rand_write_iops", "rand_read_iops",
                     "seq_write_lat_us", "seq_read_lat_us",
                     "rand_write_lat_us", "rand_read_lat_us"])
    for name in sorted(nodes_data.keys()):
        sw = nodes_data[name].get("SEQ_WRITE", {}).get("parsed", {})
        sr = nodes_data[name].get("SEQ_READ", {}).get("parsed", {})
        rw = nodes_data[name].get("RAND_WRITE", {}).get("parsed", {})
        rr = nodes_data[name].get("RAND_READ", {}).get("parsed", {})
        writer.writerow([
            name,
            sw.get("bw_mbs", 0),
            sr.get("bw_mbs", 0),
            rw.get("iops", 0),
            rr.get("iops", 0),
            sw.get("lat_mean_us", 0),
            sr.get("lat_mean_us", 0),
            rw.get("lat_mean_us", 0),
            rr.get("lat_mean_us", 0),
        ])
    return dict(content=buf.getvalue(), filename=f"fio_{data.get('job_id', 'export')}.csv")


# ── AI Benchmark Analysis callback ────────────────────────────────
@app.callback(
    Output("bench-ai-stream-body", "children"),
    Output("bench-ai-hpl-body",    "children"),
    Output("bench-ai-status",      "children"),
    Input("btn-bench-ai-analysis", "n_clicks"),
    prevent_initial_call=True,
)
def _run_bench_ai_analysis(n_clicks: int | None) -> tuple[Any, Any, Any]:
    """Analyse native STREAM & HPL results with the AI model."""
    if not n_clicks:
        return no_update, no_update, no_update

    from components.ui_helpers import render_ai_text
    from predictor.benchmarks import (
        load_all_benchmark_data,
    )
    from predictor.llm import query as _query_llm

    bench_data = load_all_benchmark_data()
    has_stream = bench_data.get("native_stream") is not None
    has_hpl    = bench_data.get("native_hpl") is not None

    if not has_stream and not has_hpl:
        msg = "No STREAM or HPL results found. Run benchmarks first."
        return (html.P(msg, className="text-muted"),
                html.P(msg, className="text-muted"), msg)

    # STREAM-specific AI analysis
    if has_stream:
        from predictor.benchmarks import _build_native_stream_summary
        summary = _build_native_stream_summary(bench_data["native_stream"])
        prompt = (
            f"Analyze these STREAM memory bandwidth benchmark results. "
            f"Write exactly 4 short bullet points:\n\n{summary[:1500]}\n\n"
            f"Write one bullet per topic (no sub-bullets):\n"
            f"- Overall memory bandwidth rating (excellent/good/fair/poor)\n"
            f"- Node-to-node consistency (are nodes balanced?)\n"
            f"- CPU vs GPU bandwidth comparison\n"
            f"- One recommendation to improve memory performance"
        )
        stream_div = render_ai_text(_query_llm(prompt, max_tokens=350))
    else:
        stream_div = html.P("No STREAM results available yet.", className="text-muted")

    # HPL-specific AI analysis
    if has_hpl:
        from predictor.benchmarks import _build_native_hpl_summary
        summary = _build_native_hpl_summary(bench_data["native_hpl"])
        prompt = (
            f"Analyze these HPL Linpack benchmark results. "
            f"Write exactly 4 short bullet points:\n\n{summary[:1500]}\n\n"
            f"Write one bullet per topic (no sub-bullets):\n"
            f"- Overall compute performance rating (excellent/good/fair/poor)\n"
            f"- Node-to-node performance consistency\n"
            f"- Efficiency compared to theoretical peak\n"
            f"- One recommendation to improve Linpack performance"
        )
        hpl_div = render_ai_text(_query_llm(prompt, max_tokens=350))
    else:
        hpl_div = html.P("No HPL results available yet.", className="text-muted")

    parts = []
    if has_stream:
        parts.append("STREAM")
    if has_hpl:
        parts.append("HPL")
    status = f"AI analysis complete — analyzed: {', '.join(parts)}"
    return stream_div, hpl_div, status


@app.callback(
    Output("stream-download", "data"),
    Input("btn-stream-csv", "n_clicks"),
    prevent_initial_call=True,
)
def download_stream_csv(n_clicks: int | None) -> dict[str, str] | Any:
    """Export STREAM benchmark results as CSV."""
    if not n_clicks:
        return no_update
    import csv
    import io

    from benchmarks.stream import LOCAL_OUT_DIR
    latest = LOCAL_OUT_DIR / "latest_stream.json"
    if not latest.exists():
        return no_update
    data = json.loads(latest.read_text(errors="replace"))
    nodes_data = data.get("nodes") or data
    if not isinstance(nodes_data, dict) or not nodes_data:
        return no_update
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["node", "copy_mbs", "scale_mbs", "add_mbs", "triad_mbs",
                     "threads", "gpu_triad_gbps"])
    for name in sorted(nodes_data.keys()):
        cpu = nodes_data[name].get("cpu", {})
        gpus = nodes_data[name].get("gpus", [])
        gpu_triad = max((g.get("triad_gbps", 0) for g in gpus), default=0)
        writer.writerow([
            name,
            cpu.get("copy_mbs", 0),
            cpu.get("scale_mbs", 0),
            cpu.get("add_mbs", 0),
            cpu.get("triad_mbs", 0),
            cpu.get("threads", ""),
            gpu_triad,
        ])
    return dict(content=buf.getvalue(), filename=f"stream_{data.get('job_id', 'export')}.csv")


@app.callback(
    Output("hpl-download", "data"),
    Input("btn-hpl-csv", "n_clicks"),
    prevent_initial_call=True,
)
def download_hpl_csv(n_clicks: int | None) -> dict[str, str] | Any:
    """Export HPL benchmark results as CSV."""
    if not n_clicks:
        return no_update
    import csv
    import io

    from benchmarks.hpl import LOCAL_OUT_DIR
    latest = LOCAL_OUT_DIR / "latest_hpl.json"
    if not latest.exists():
        return no_update
    data = json.loads(latest.read_text(errors="replace"))
    nodes_data = data.get("nodes", {})
    if not nodes_data:
        return no_update
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["node", "gflops", "n", "mem_gb", "elapsed_sec", "error"])
    for name in sorted(nodes_data.keys()):
        nd = nodes_data[name]
        writer.writerow([
            name,
            nd.get("gflops", 0),
            nd.get("n", ""),
            nd.get("mem_gb", ""),
            nd.get("elapsed_sec", 0),
            nd.get("error", ""),
        ])
    return dict(content=buf.getvalue(), filename=f"hpl_{data.get('job_id', 'export')}.csv")
