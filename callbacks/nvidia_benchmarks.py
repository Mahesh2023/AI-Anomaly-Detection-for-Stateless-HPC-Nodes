"""
Dashboard callbacks for the NVIDIA Container Benchmarks tab.

Each button launches its benchmark in a daemon thread; a 3-second polling
interval picks up results and renders them into the appropriate cards.

Enhanced features:
- Per-GPU utilization & VRAM indicators during active benchmarks
- Elapsed time / ETA progress tracking
- Detailed error tracebacks on failure
- Cancel running benchmarks / Retry failed ones
- GPU info summary card
- Collapsible results history panel
"""
from __future__ import annotations

import logging
import threading
import time
import traceback
from datetime import datetime
from typing import Any

import plotly.graph_objs as go
from dash import Input, Output, State, dcc, html, no_update

from app import app
from components.ui_helpers import skeleton_loading
from config import ACCENT, CARD_BG, CARD_BORDER, CHART_LAYOUT
from state import nvidia_lock, nvidia_state

logger = logging.getLogger(__name__)

# Benchmark keys in canonical order
_BENCH_KEYS = ("hpl", "stream", "hpcg", "hplmxp", "osu", "nccl", "cpu_hpl", "sanity")

# ======================================================================
# GPU metrics polling helper
# ======================================================================

def _poll_gpu_metrics() -> None:
    """Query nvidia-smi for per-GPU utilization and memory. Updates state."""
    try:
        from benchmarks._slurm import run_ssh
        cmd = (
            "nvidia-smi "
            "--query-gpu=utilization.gpu,memory.used,memory.total "
            "--format=csv,noheader,nounits 2>/dev/null"
        )
        rc, stdout, _ = run_ssh(cmd, timeout=10, quiet=True)
        if rc != 0 or not stdout.strip():
            return
        util_list, mem_used_list, mem_total_list = [], [], []
        for line in stdout.strip().splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 3:
                try:
                    util_list.append(int(parts[0]))
                    mem_used_list.append(int(parts[1]))
                    mem_total_list.append(int(parts[2]))
                except (ValueError, TypeError):
                    continue
        if util_list:
            with nvidia_lock:
                nvidia_state["gpu_utilization"] = util_list
                nvidia_state["gpu_memory_used"] = mem_used_list
                nvidia_state["gpu_memory_total"] = mem_total_list
    except Exception:
        logger.debug("GPU metrics collection skipped (nvidia-smi unavailable or failed)")


# ======================================================================
# Worker threads (enhanced with traceback capture and cancel support)
# ======================================================================

class _CancelledError(Exception):
    """Raised when a benchmark is cancelled by the user."""


def _check_cancel(key: str) -> None:
    """Raise _CancelledError if the cancel flag is set."""
    with nvidia_lock:
        if nvidia_state.get(f"{key}_cancel"):
            raise _CancelledError(f"{key.upper()} benchmark cancelled by user")


def _run_benchmark_worker(key: str, run_func: Any, *args: Any, **kwargs: Any) -> None:
    """Generic worker that wraps benchmark execution with enhanced tracking.

    Sets started_at, captures full traceback on error, respects cancel flag.
    """
    with nvidia_lock:
        nvidia_state[f"{key}_status"] = "running"
        nvidia_state[f"{key}_started_at"] = time.monotonic()
        nvidia_state[f"{key}_error"] = None
        nvidia_state[f"{key}_traceback"] = None
        nvidia_state[f"{key}_cancel"] = False
    try:
        _check_cancel(key)
        result = run_func(*args, **kwargs)
        _check_cancel(key)
        with nvidia_lock:
            nvidia_state[f"{key}_result"] = result
            nvidia_state[f"{key}_status"] = "done"
    except _CancelledError as e:
        with nvidia_lock:
            nvidia_state[f"{key}_status"] = "error"
            nvidia_state[f"{key}_error"] = str(e)
            nvidia_state[f"{key}_traceback"] = "Cancelled by user."
    except Exception as e:
        tb = traceback.format_exc()
        logger.error("Benchmark %s failed:\n%s", key, tb)
        with nvidia_lock:
            nvidia_state[f"{key}_status"] = "error"
            nvidia_state[f"{key}_error"] = str(e)
            nvidia_state[f"{key}_traceback"] = tb


def _run_hpl_worker(nodes=None, gpus_per_node=None, problem_size=None,
                    block_size=512, time_limit="01:00:00") -> None:
    from benchmarks.nvidia_hpl import run_nvidia_hpl
    _run_benchmark_worker("hpl", run_nvidia_hpl,
                          nodes=nodes, gpus_per_node=gpus_per_node,
                          problem_size=problem_size, block_size=block_size,
                          time_limit=time_limit)


def _run_stream_worker(mode="gpu", nodes=1, gpus_per_node=None,
                       num_elements=None, num_threads=None) -> None:
    from benchmarks.nvidia_stream import run_nvidia_stream
    kwargs: dict[str, Any] = {"mode": mode, "nodes": nodes}
    if mode == "gpu":
        if gpus_per_node is not None:
            kwargs["gpus_per_node"] = gpus_per_node
    else:
        if num_threads is not None:
            kwargs["num_threads"] = num_threads
    if num_elements is not None:
        kwargs["num_elements"] = num_elements
    _run_benchmark_worker("stream", run_nvidia_stream, **kwargs)


def _run_hpcg_worker(nodes=None, gpus_per_node=None, nx=256, ny=256,
                     nz=256, runtime_sec=60, time_limit="01:00:00") -> None:
    from benchmarks.nvidia_hpcg import run_nvidia_hpcg
    _run_benchmark_worker("hpcg", run_nvidia_hpcg,
                          nodes=nodes, gpus_per_node=gpus_per_node,
                          nx=nx, ny=ny, nz=nz, runtime_sec=runtime_sec,
                          time_limit=time_limit)


def _run_hplmxp_worker(nodes=None, gpus_per_node=None, n=None,
                       nb=2048, time_limit="01:00:00") -> None:
    from benchmarks.nvidia_hpl_mxp import run_nvidia_hplmxp
    _run_benchmark_worker("hplmxp", run_nvidia_hplmxp,
                          nodes=nodes, gpus_per_node=gpus_per_node,
                          n=n, nb=nb, time_limit=time_limit)


def _run_osu_worker(operation="allreduce", nodes=2,
                    ntasks_per_node=None, test_params=None,
                    time_limit="00:30:00") -> None:
    from benchmarks.nvidia_osu import run_nvidia_osu
    _run_benchmark_worker("osu", run_nvidia_osu,
                          operation=operation, nodes=nodes,
                          ntasks_per_node=ntasks_per_node,
                          test_params=test_params, time_limit=time_limit)


def _run_nccl_worker(operation="allreduce", nodes=2,
                     gpus_per_node=None, test_params=None,
                     time_limit="00:30:00") -> None:
    from benchmarks.nvidia_nccl import run_nvidia_nccl
    _run_benchmark_worker("nccl", run_nvidia_nccl,
                          operation=operation, nodes=nodes,
                          gpus_per_node=gpus_per_node,
                          test_params=test_params, time_limit=time_limit)


def _run_cpu_hpl_worker(nodes=1, problem_size=None, block_size=256,
                        ranks_per_node=2,
                        time_limit="02:00:00") -> None:
    from benchmarks.nvidia_hpl import run_nvidia_hpl_cpu
    _run_benchmark_worker("cpu_hpl", run_nvidia_hpl_cpu,
                          nodes=nodes, problem_size=problem_size,
                          block_size=block_size,
                          ranks_per_node=ranks_per_node,
                          time_limit=time_limit)


def _run_sanity_worker(nodes=1, gpus_per_node=None,
                       run_nccl_test=True, target_node=None,
                       time_limit="00:15:00") -> None:
    from benchmarks.nvidia_sanity import run_nvidia_sanity
    _run_benchmark_worker("sanity", run_nvidia_sanity,
                          nodes=nodes, gpus_per_node=gpus_per_node,
                          run_nccl_test=run_nccl_test,
                          target_node=target_node,
                          time_limit=time_limit)


# ======================================================================
# Result renderers
# ======================================================================

def _stat_card(label: str, value: Any, unit: str = "", colour: str = ACCENT) -> html.Div:
    """Small inline metric card."""
    return html.Div([
        html.Div(label, style={"fontSize": "0.75rem", "color": "#aaa",
                                "textTransform": "uppercase"}),
        html.Div(f"{value} {unit}".strip(),
                 style={"fontSize": "1.6rem", "fontWeight": "700", "color": colour}),
    ], style={
        "backgroundColor": CARD_BG, "border": f"1px solid {CARD_BORDER}",
        "borderRadius": "6px", "padding": "12px 18px",
        "marginRight": "12px", "marginBottom": "8px",
        "display": "inline-block", "minWidth": "150px",
    })


def _raw_output_details(raw: str) -> html.Details:
    """Collapsible raw output section."""
    return html.Details([
        html.Summary("Raw Output", style={"cursor": "pointer", "color": "#ccc"}),
        html.Pre(raw, style={"color": "#ccc", "fontSize": "0.8rem",
                              "maxHeight": "300px", "overflowY": "auto"}),
    ])


def _render_hpl(data: dict[str, Any] | None) -> str | html.Div:
    if not data:
        return "No HPL data available."
    return html.Div([
        html.Div([
            _stat_card("Performance", data.get("gflops", "N/A"), "GFLOPS"),
            _stat_card("Time", data.get("time_s", "N/A"), "s", colour="#36A2EB"),
            _stat_card("Problem Size (N)", data.get("n", "N/A")),
            _stat_card("Residual", data.get("residual_check", "N/A"),
                       colour="#2ecc71" if data.get("residual_check") == "PASSED" else "#e74c3c"),
        ], style={"display": "flex", "flexWrap": "wrap", "marginBottom": "12px"}),
        _raw_output_details(data.get("raw_output", "")),
    ])


def _render_stream(data: dict[str, Any] | None) -> str | html.Div:
    if not data:
        return "No STREAM data available."
    kernels = ["Copy", "Scale", "Add", "Triad"]
    values = [data.get(f"{k.lower()}_mbps", 0) or 0 for k in kernels]
    fig = go.Figure(
        data=[go.Bar(
            x=kernels, y=values,
            marker_color=["#FF9900", "#36A2EB", "#4BC0C0", "#9966FF"],
            text=[f"{v:.1f}" for v in values], textposition="outside",
        )],
        layout=go.Layout(
            **CHART_LAYOUT,
            title="STREAM Bandwidth (MB/s)",
            yaxis_title="Bandwidth (MB/s)", xaxis_title="Kernel", height=350,
        ),
    )
    return html.Div([
        dcc.Graph(figure=fig, config={"displayModeBar": False}),
        _raw_output_details(data.get("raw_output", "")),
    ])


def _render_hpcg(data: dict[str, Any] | None) -> str | html.Div:
    if not data:
        return "No HPCG data available."
    return html.Div([
        html.Div([
            _stat_card("Performance", data.get("gflops", "N/A"), "GFLOPS"),
            _stat_card("Valid", "YES" if data.get("valid") else "NO",
                       colour="#2ecc71" if data.get("valid") else "#e74c3c"),
        ], style={"display": "flex", "flexWrap": "wrap", "marginBottom": "12px"}),
        _raw_output_details(data.get("raw_output", "")),
    ])


def _render_hplmxp(data: dict[str, Any] | None) -> str | html.Div:
    if not data:
        return "No HPL-MxP data available."
    return html.Div([
        html.Div([
            _stat_card("Performance", data.get("gflops", "N/A"), "GFLOPS"),
            _stat_card("Problem Size (N)", data.get("n", "N/A")),
            _stat_card("Residual", data.get("residual_check", "N/A"),
                       colour="#2ecc71" if data.get("residual_check") == "PASSED" else "#e74c3c"),
        ], style={"display": "flex", "flexWrap": "wrap", "marginBottom": "12px"}),
        _raw_output_details(data.get("raw_output", "")),
    ])


def _render_osu(data: dict[str, Any] | None) -> str | html.Div:
    if not data:
        return "No OSU data available."
    dp = data.get("data_points", [])
    op = data.get("operation", "allreduce")
    is_bw = op in ("bw", "bibw", "mbw-mr")
    sizes = [p["size"] for p in dp]
    values = [p.get("bandwidth_mbps" if is_bw else "latency_us", 0) for p in dp]
    metric = "Bandwidth (MB/s)" if is_bw else "Latency (us)"
    fig = go.Figure(
        data=[go.Scatter(
            x=sizes, y=values, mode="lines+markers",
            marker=dict(color="#FF6384", size=6),
            line=dict(color="#FF6384", width=2), name=op,
        )],
        layout=go.Layout(
            **CHART_LAYOUT,
            title=f"OSU {op.title()} -- {metric}",
            xaxis_title="Message Size (bytes)", yaxis_title=metric,
            xaxis_type="log", height=380,
        ),
    )
    return html.Div([
        dcc.Graph(figure=fig, config={"displayModeBar": False}),
        _raw_output_details(data.get("raw_output", "")),
    ])


def _render_nccl(data: dict[str, Any] | None) -> str | html.Div:
    if not data:
        return "No NCCL data available."
    dp = data.get("data_points", [])
    op = data.get("operation", "allreduce")
    sizes = [p["size"] for p in dp]
    busbw = [p.get("busbw_gbps", 0) for p in dp]
    fig = go.Figure(
        data=[go.Scatter(
            x=sizes, y=busbw, mode="lines+markers",
            marker=dict(color="#FFCE56", size=6),
            line=dict(color="#FFCE56", width=2), name=f"{op} busbw",
        )],
        layout=go.Layout(
            **CHART_LAYOUT,
            title=f"NCCL {op.title()} -- Bus Bandwidth",
            xaxis_title="Message Size (bytes)", yaxis_title="Bus Bandwidth (GB/s)",
            xaxis_type="log", height=380,
        ),
    )
    return html.Div([
        dcc.Graph(figure=fig, config={"displayModeBar": False}),
        _raw_output_details(data.get("raw_output", "")),
    ])


def _render_cpu_hpl(data: dict[str, Any] | None) -> str | html.Div:
    if not data:
        return "No CPU-HPL data available."
    return html.Div([
        html.Div([
            _stat_card("Performance", data.get("gflops", "N/A"), "GFLOPS", colour="#e67e22"),
            _stat_card("Time", data.get("time_s", "N/A"), "s", colour="#36A2EB"),
            _stat_card("Problem Size (N)", data.get("n", "N/A")),
            _stat_card("Ranks", data.get("total_ranks", "N/A")),
            _stat_card("Residual", data.get("residual_check", "N/A"),
                       colour="#2ecc71" if data.get("residual_check") == "PASSED" else "#e74c3c"),
        ], style={"display": "flex", "flexWrap": "wrap", "marginBottom": "12px"}),
        _raw_output_details(data.get("raw_output", "")),
    ])


def _render_sanity(data: dict[str, Any] | None) -> str | html.Div:
    if not data:
        return "No sanity check data available."
    passed = data.get("passed", False)
    status_color = "#2ecc71" if passed else "#e74c3c"
    status_text = "HEALTHY" if passed else "ISSUES FOUND"
    children = [
        html.Div([
            _stat_card("Status", status_text, colour=status_color),
            _stat_card("GPUs", data.get("gpu_count", "N/A"), colour="#76b900"),
            _stat_card("Issues", data.get("fail_count", "N/A"),
                       colour="#2ecc71" if data.get("fail_count", 1) == 0 else "#e74c3c"),
        ], style={"display": "flex", "flexWrap": "wrap", "marginBottom": "12px"}),
    ]
    # Driver / UCX / NCCL info
    info_items = []
    if data.get("driver_version"):
        info_items.append(f"Driver: {data['driver_version']}")
    if data.get("ucx_version"):
        info_items.append(f"UCX: {data['ucx_version']}")
    if data.get("nccl_version"):
        info_items.append(f"NCCL: {data['nccl_version']}")
    if data.get("nccl_test_passed") is not None:
        nccl_ok = data["nccl_test_passed"]
        info_items.append(f"NCCL Test: {'PASS' if nccl_ok else 'FAIL'}")
    if data.get("ib_devices"):
        info_items.append(f"IB Devices: {', '.join(data['ib_devices'])}")
    if info_items:
        children.append(html.Div(
            " | ".join(info_items),
            style={"color": "#8da8c4", "fontSize": "0.82rem", "marginBottom": "10px"},
        ))
    children.append(_raw_output_details(data.get("raw_output", "")))
    return html.Div(children)


_RENDERERS = {
    "hpl": _render_hpl,
    "stream": _render_stream,
    "hpcg": _render_hpcg,
    "hplmxp": _render_hplmxp,
    "osu": _render_osu,
    "nccl": _render_nccl,
    "cpu_hpl": _render_cpu_hpl,
    "sanity": _render_sanity,
}


# ======================================================================
# Progress / error rendering helpers
# ======================================================================

def _format_elapsed(started_at: float | None) -> str:
    """Format elapsed time since started_at (monotonic) as H:MM:SS."""
    if started_at is None:
        return ""
    elapsed = time.monotonic() - started_at
    if elapsed < 0:
        return ""
    m, s = divmod(int(elapsed), 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def _render_error_detail(key: str, error_msg: str | Exception, tb_text: str | None) -> html.Div:
    """Render a detailed error card with traceback and retry guidance."""
    children = [
        html.Div([
            html.Span(f"{key.upper()} ", style={"fontWeight": "700"}),
            html.Span("FAILED", style={"color": "#e74c3c", "fontWeight": "700"}),
        ], style={"marginBottom": "6px"}),
        html.Div(
            str(error_msg),
            style={"color": "#ff6b6b", "fontSize": "0.85rem", "marginBottom": "8px"},
        ),
    ]
    if tb_text and tb_text != "Cancelled by user.":
        children.append(html.Details([
            html.Summary("Show Traceback",
                         style={"cursor": "pointer", "color": "#aaa",
                                "fontSize": "0.8rem"}),
            html.Pre(
                tb_text,
                style={"color": "#ff9999", "fontSize": "0.75rem",
                       "maxHeight": "250px", "overflowY": "auto",
                       "backgroundColor": "#1a1a2e", "padding": "8px",
                       "borderRadius": "4px", "marginTop": "4px"},
            ),
        ]))
    children.append(
        html.Div(
            'Use the "Retry" button above to re-run this benchmark.',
            style={"color": "#6a8aaa", "fontSize": "0.75rem", "marginTop": "6px"},
        )
    )
    return html.Div(children)


def _render_gpu_metrics(util_list: list[int] | None, mem_used_list: list[int] | None, mem_total_list: list[int] | None) -> html.Div | None:
    """Render per-GPU utilization bars and VRAM usage indicators."""
    if not util_list:
        return None
    bars = []
    for i, (util, used, total) in enumerate(
        zip(util_list, mem_used_list or [], mem_total_list or [])
    ):
        mem_pct = (used / total * 100) if total else 0
        mem_text = f"{used}/{total} MiB" if total else "N/A"
        bar_color = "#76b900" if util < 80 else ("#FF9900" if util < 95 else "#e74c3c")
        bars.append(html.Div([
            html.Span(f"GPU {i}", style={"color": "#8da8c4", "fontSize": "0.72rem",
                                          "width": "45px", "display": "inline-block"}),
            # Utilization bar
            html.Div([
                html.Div(style={
                    "width": f"{util}%", "height": "100%",
                    "backgroundColor": bar_color, "borderRadius": "3px",
                    "transition": "width 0.5s ease",
                }),
            ], style={
                "width": "120px", "height": "10px", "backgroundColor": "#1a2f44",
                "borderRadius": "3px", "display": "inline-block",
                "verticalAlign": "middle", "marginRight": "8px",
            }),
            html.Span(f"{util}%", style={"color": "#c8d4e0", "fontSize": "0.72rem",
                                          "marginRight": "12px", "width": "35px",
                                          "display": "inline-block"}),
            # VRAM indicator
            html.Span("VRAM ", style={"color": "#4a6480", "fontSize": "0.7rem"}),
            html.Div([
                html.Div(style={
                    "width": f"{mem_pct:.0f}%", "height": "100%",
                    "backgroundColor": "#36A2EB", "borderRadius": "3px",
                    "transition": "width 0.5s ease",
                }),
            ], style={
                "width": "80px", "height": "8px", "backgroundColor": "#1a2f44",
                "borderRadius": "3px", "display": "inline-block",
                "verticalAlign": "middle", "marginRight": "6px",
            }),
            html.Span(mem_text, style={"color": "#8da8c4", "fontSize": "0.68rem"}),
        ], style={"marginBottom": "3px", "lineHeight": "1.6"}))

    return html.Div([
        html.Div("Live GPU Metrics",
                 style={"color": "#4a6480", "fontSize": "0.72rem",
                        "fontWeight": "600", "marginBottom": "4px",
                        "textTransform": "uppercase", "letterSpacing": "0.05em"}),
    ] + bars, style={
        "backgroundColor": CARD_BG, "border": f"1px solid {CARD_BORDER}",
        "borderRadius": "6px", "padding": "8px 12px",
    })


# ======================================================================
# Input coercion helper
# ======================================================================

def _int_or_none(val: Any) -> int | None:
    """Coerce a UI input to int or None (blank / empty → None)."""
    if val is None or val == "" or val == []:
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None


def _str_or_none(val: Any) -> str | None:
    """Coerce a UI input to non-empty str or None."""
    if val is None:
        return None
    s = str(val).strip()
    return s if s else None


# ======================================================================
# Button callbacks -- launch benchmarks
# ======================================================================

@app.callback(
    Output("nvidia-bench-status", "children", allow_duplicate=True),
    Output("nvidia-hpl-results", "children", allow_duplicate=True),
    Output("nvidia-bench-poll", "disabled", allow_duplicate=True),
    Input("btn-nvidia-hpl", "n_clicks"),
    State("bench-hpl-nodes", "value"),
    State("bench-hpl-gpus", "value"),
    State("bench-hpl-n", "value"),
    State("bench-hpl-nb", "value"),
    State("bench-hpl-time", "value"),
    prevent_initial_call=True,
)
def _launch_hpl(n, nodes, gpus, prob_n, nb, tlimit):
    if not n:
        return no_update, no_update, no_update
    threading.Thread(
        target=_run_hpl_worker,
        kwargs=dict(
            nodes=_int_or_none(nodes),
            gpus_per_node=_int_or_none(gpus),
            problem_size=_int_or_none(prob_n),
            block_size=_int_or_none(nb) or 512,
            time_limit=_str_or_none(tlimit) or "01:00:00",
        ),
        daemon=True,
    ).start()
    return "HPL benchmark running ...", skeleton_loading(), False


@app.callback(
    Output("nvidia-bench-status", "children", allow_duplicate=True),
    Output("nvidia-stream-results", "children", allow_duplicate=True),
    Output("nvidia-bench-poll", "disabled", allow_duplicate=True),
    Input("btn-nvidia-stream", "n_clicks"),
    State("bench-stream-mode", "value"),
    State("bench-stream-nodes", "value"),
    State("bench-stream-gpus", "value"),
    State("bench-stream-elements", "value"),
    State("bench-stream-threads", "value"),
    prevent_initial_call=True,
)
def _launch_stream(n, mode, nodes, gpus, elements, threads):
    if not n:
        return no_update, no_update, no_update
    threading.Thread(
        target=_run_stream_worker,
        kwargs=dict(
            mode=mode or "gpu",
            nodes=_int_or_none(nodes) or 1,
            gpus_per_node=_int_or_none(gpus),
            num_elements=_int_or_none(elements),
            num_threads=_int_or_none(threads),
        ),
        daemon=True,
    ).start()
    return "STREAM benchmark running ...", skeleton_loading(), False


@app.callback(
    Output("nvidia-bench-status", "children", allow_duplicate=True),
    Output("nvidia-hpcg-results", "children", allow_duplicate=True),
    Output("nvidia-bench-poll", "disabled", allow_duplicate=True),
    Input("btn-nvidia-hpcg", "n_clicks"),
    State("bench-hpcg-nodes", "value"),
    State("bench-hpcg-gpus", "value"),
    State("bench-hpcg-nx", "value"),
    State("bench-hpcg-ny", "value"),
    State("bench-hpcg-nz", "value"),
    State("bench-hpcg-runtime", "value"),
    State("bench-hpcg-time", "value"),
    prevent_initial_call=True,
)
def _launch_hpcg(n, nodes, gpus, nx, ny, nz, runtime, tlimit):
    if not n:
        return no_update, no_update, no_update
    threading.Thread(
        target=_run_hpcg_worker,
        kwargs=dict(
            nodes=_int_or_none(nodes),
            gpus_per_node=_int_or_none(gpus),
            nx=_int_or_none(nx) or 256,
            ny=_int_or_none(ny) or 256,
            nz=_int_or_none(nz) or 256,
            runtime_sec=_int_or_none(runtime) or 60,
            time_limit=_str_or_none(tlimit) or "01:00:00",
        ),
        daemon=True,
    ).start()
    return "HPCG benchmark running ...", skeleton_loading(), False


@app.callback(
    Output("nvidia-bench-status", "children", allow_duplicate=True),
    Output("nvidia-hplmxp-results", "children", allow_duplicate=True),
    Output("nvidia-bench-poll", "disabled", allow_duplicate=True),
    Input("btn-nvidia-hplmxp", "n_clicks"),
    State("bench-hplmxp-nodes", "value"),
    State("bench-hplmxp-gpus", "value"),
    State("bench-hplmxp-n", "value"),
    State("bench-hplmxp-nb", "value"),
    State("bench-hplmxp-time", "value"),
    prevent_initial_call=True,
)
def _launch_hplmxp(n, nodes, gpus, prob_n, nb, tlimit):
    if not n:
        return no_update, no_update, no_update
    threading.Thread(
        target=_run_hplmxp_worker,
        kwargs=dict(
            nodes=_int_or_none(nodes),
            gpus_per_node=_int_or_none(gpus),
            n=_int_or_none(prob_n),
            nb=_int_or_none(nb) or 2048,
            time_limit=_str_or_none(tlimit) or "01:00:00",
        ),
        daemon=True,
    ).start()
    return "HPL-MxP benchmark running ...", skeleton_loading(), False


@app.callback(
    Output("nvidia-bench-status", "children", allow_duplicate=True),
    Output("nvidia-osu-results", "children", allow_duplicate=True),
    Output("nvidia-bench-poll", "disabled", allow_duplicate=True),
    Input("btn-nvidia-osu", "n_clicks"),
    State("nvidia-osu-op-select", "value"),
    State("bench-osu-nodes", "value"),
    State("bench-osu-tasks", "value"),
    State("bench-osu-msgrange", "value"),
    State("bench-osu-time", "value"),
    prevent_initial_call=True,
)
def _launch_osu(n, op, nodes, tasks, msgrange, tlimit):
    if not n:
        return no_update, no_update, no_update
    op = op or "allreduce"
    threading.Thread(
        target=_run_osu_worker,
        kwargs=dict(
            operation=op,
            nodes=_int_or_none(nodes) or 2,
            ntasks_per_node=_int_or_none(tasks),
            test_params=_str_or_none(msgrange),
            time_limit=_str_or_none(tlimit) or "00:30:00",
        ),
        daemon=True,
    ).start()
    return f"OSU {op} benchmark running ...", skeleton_loading(), False


@app.callback(
    Output("nvidia-bench-status", "children", allow_duplicate=True),
    Output("nvidia-nccl-results", "children", allow_duplicate=True),
    Output("nvidia-bench-poll", "disabled", allow_duplicate=True),
    Input("btn-nvidia-nccl", "n_clicks"),
    State("nvidia-nccl-op-select", "value"),
    State("bench-nccl-nodes", "value"),
    State("bench-nccl-gpus", "value"),
    State("bench-nccl-minbytes", "value"),
    State("bench-nccl-maxbytes", "value"),
    State("bench-nccl-factor", "value"),
    State("bench-nccl-time", "value"),
    prevent_initial_call=True,
)
def _launch_nccl(n, op, nodes, gpus, minb, maxb, factor, tlimit):
    if not n:
        return no_update, no_update, no_update
    op = op or "allreduce"
    # Build test_params from min/max/factor if any are provided
    mb = _str_or_none(minb)
    mx = _str_or_none(maxb)
    f = _int_or_none(factor)
    test_params = None
    if mb or mx or f:
        test_params = (f"-b {mb or '8'} -e {mx or '128M'} "
                       f"-f {f or 2} -g 1")
    threading.Thread(
        target=_run_nccl_worker,
        kwargs=dict(
            operation=op,
            nodes=_int_or_none(nodes) or 2,
            gpus_per_node=_int_or_none(gpus),
            test_params=test_params,
            time_limit=_str_or_none(tlimit) or "00:30:00",
        ),
        daemon=True,
    ).start()
    return f"NCCL {op} test running ...", skeleton_loading(), False


@app.callback(
    Output("nvidia-bench-status", "children", allow_duplicate=True),
    Output("nvidia-cpu-hpl-results", "children", allow_duplicate=True),
    Output("nvidia-bench-poll", "disabled", allow_duplicate=True),
    Input("btn-nvidia-cpu-hpl", "n_clicks"),
    State("bench-cpuhpl-nodes", "value"),
    State("bench-cpuhpl-n", "value"),
    State("bench-cpuhpl-nb", "value"),
    State("bench-cpuhpl-ranks", "value"),
    State("bench-cpuhpl-time", "value"),
    prevent_initial_call=True,
)
def _launch_cpu_hpl(n, nodes, prob_n, nb, ranks, tlimit):
    if not n:
        return no_update, no_update, no_update
    threading.Thread(
        target=_run_cpu_hpl_worker,
        kwargs=dict(
            nodes=_int_or_none(nodes) or 1,
            problem_size=_int_or_none(prob_n),
            block_size=_int_or_none(nb) or 256,
            ranks_per_node=_int_or_none(ranks) or 2,
            time_limit=_str_or_none(tlimit) or "02:00:00",
        ),
        daemon=True,
    ).start()
    return "CPU-HPL benchmark running ...", skeleton_loading(), False


@app.callback(
    Output("nvidia-bench-status", "children", allow_duplicate=True),
    Output("nvidia-sanity-results", "children", allow_duplicate=True),
    Output("nvidia-bench-poll", "disabled", allow_duplicate=True),
    Input("btn-nvidia-sanity", "n_clicks"),
    State("bench-sanity-nodes", "value"),
    State("bench-sanity-gpus", "value"),
    State("bench-sanity-target", "value"),
    State("bench-sanity-opts", "value"),
    State("bench-sanity-time", "value"),
    prevent_initial_call=True,
)
def _launch_sanity(n, nodes, gpus, target, opts, tlimit):
    if not n:
        return no_update, no_update, no_update
    opts = opts or []
    threading.Thread(
        target=_run_sanity_worker,
        kwargs=dict(
            nodes=_int_or_none(nodes) or 1,
            gpus_per_node=_int_or_none(gpus),
            run_nccl_test="nccl" in opts,
            target_node=_str_or_none(target),
            time_limit=_str_or_none(tlimit) or "00:15:00",
        ),
        daemon=True,
    ).start()
    return "Sanity check running ...", skeleton_loading(), False


# ======================================================================
# Cancel callback
# ======================================================================

@app.callback(
    Output("nvidia-bench-status", "children", allow_duplicate=True),
    Input("btn-nvidia-cancel", "n_clicks"),
    prevent_initial_call=True,
)
def _cancel_benchmark(n: int | None) -> Any:
    """Set the cancel flag for all running benchmarks."""
    if not n:
        return no_update
    cancelled = []
    with nvidia_lock:
        for key in _BENCH_KEYS:
            if nvidia_state.get(f"{key}_status") == "running":
                nvidia_state[f"{key}_cancel"] = True
                cancelled.append(key.upper())
    if cancelled:
        return f"Cancelling: {', '.join(cancelled)} ..."
    return "No running benchmarks to cancel."


# ======================================================================
# Retry callback
# ======================================================================

@app.callback(
    Output("nvidia-bench-status", "children", allow_duplicate=True),
    Output("nvidia-bench-poll", "disabled", allow_duplicate=True),
    Output("nvidia-last-failed", "data", allow_duplicate=True),
    Input("btn-nvidia-retry", "n_clicks"),
    State("nvidia-last-failed", "data"),
    prevent_initial_call=True,
)
def _retry_benchmark(n: int | None, last_failed: str | None) -> tuple[Any, Any, Any]:
    """Re-launch the last failed benchmark."""
    if not n or not last_failed:
        return no_update, no_update, no_update

    _WORKER_MAP = {
        "hpl": _run_hpl_worker,
        "stream": _run_stream_worker,
        "hpcg": _run_hpcg_worker,
        "hplmxp": _run_hplmxp_worker,
        "osu": _run_osu_worker,
        "nccl": _run_nccl_worker,
        "cpu_hpl": _run_cpu_hpl_worker,
        "sanity": _run_sanity_worker,
    }
    worker = _WORKER_MAP.get(last_failed)
    if not worker:
        return f"Unknown benchmark: {last_failed}", no_update, no_update

    threading.Thread(target=worker, daemon=True).start()
    return f"Retrying {last_failed.upper()} benchmark ...", False, ""


# ======================================================================
# Polling callback -- update all result panels (enhanced)
# ======================================================================

@app.callback(
    Output("nvidia-hpl-results", "children"),
    Output("nvidia-stream-results", "children"),
    Output("nvidia-hpcg-results", "children"),
    Output("nvidia-hplmxp-results", "children"),
    Output("nvidia-osu-results", "children"),
    Output("nvidia-nccl-results", "children"),
    Output("nvidia-cpu-hpl-results", "children"),
    Output("nvidia-sanity-results", "children"),
    Output("nvidia-bench-status", "children"),
    Output("nvidia-bench-poll", "disabled"),
    Output("btn-nvidia-cancel", "style"),
    Output("btn-nvidia-retry", "style"),
    Output("nvidia-last-failed", "data"),
    Output("nvidia-gpu-live-metrics", "children"),
    Output("nvidia-last-updated", "children"),
    Input("nvidia-bench-poll", "n_intervals"),
)
def _poll_nvidia_benchmarks(_: int | None) -> tuple[Any, ...]:
    """Periodically check nvidia_state and render completed results."""
    _CANCEL_VISIBLE = {"display": "inline-block", "fontSize": "0.8rem"}
    _CANCEL_HIDDEN = {"display": "none", "fontSize": "0.8rem"}
    _RETRY_VISIBLE = {"display": "inline-block", "fontSize": "0.8rem"}
    _RETRY_HIDDEN = {"display": "none", "fontSize": "0.8rem"}

    try:
        hpl = stream = hpcg = hplmxp = osu = nccl = cpu_hpl = sanity = no_update
        status = no_update
        disable = no_update
        cancel_style = _CANCEL_HIDDEN
        retry_style = _RETRY_HIDDEN
        last_failed = no_update
        gpu_metrics = no_update
        any_running = False
        any_error = False
        msgs = []

        outputs = {}
        first_error_key = None
        with nvidia_lock:
            for key in _BENCH_KEYS:
                renderer = _RENDERERS[key]
                st = nvidia_state.get(f"{key}_status")
                if st == "running":
                    any_running = True
                    elapsed = _format_elapsed(nvidia_state.get(f"{key}_started_at"))
                    elapsed_str = f" ({elapsed})" if elapsed else ""
                    msgs.append(f"{key.upper()} running{elapsed_str}")
                elif st == "done":
                    try:
                        outputs[key] = renderer(nvidia_state.get(f"{key}_result", {}))
                    except Exception:
                        outputs[key] = html.Div(
                            f"{key.upper()}: error rendering results",
                            style={"color": "#ff4444"},
                        )
                    nvidia_state[f"{key}_status"] = "rendered"
                elif st == "error":
                    any_error = True
                    if first_error_key is None:
                        first_error_key = key
                    outputs[key] = _render_error_detail(
                        key,
                        nvidia_state.get(f"{key}_error", "unknown"),
                        nvidia_state.get(f"{key}_traceback", ""),
                    )
                    nvidia_state[f"{key}_status"] = "rendered"

            # Read GPU metrics for live display
            util = nvidia_state.get("gpu_utilization")
            mem_used = nvidia_state.get("gpu_memory_used")
            mem_total = nvidia_state.get("gpu_memory_total")

        hpl     = outputs.get("hpl", no_update)
        stream  = outputs.get("stream", no_update)
        hpcg    = outputs.get("hpcg", no_update)
        hplmxp  = outputs.get("hplmxp", no_update)
        osu     = outputs.get("osu", no_update)
        nccl    = outputs.get("nccl", no_update)
        cpu_hpl = outputs.get("cpu_hpl", no_update)
        sanity  = outputs.get("sanity", no_update)

        if any_running:
            status = " | ".join(msgs)
            cancel_style = _CANCEL_VISIBLE
            # Poll GPU metrics in background during active runs
            threading.Thread(target=_poll_gpu_metrics, daemon=True).start()
            # Render live GPU metrics
            gpu_metrics = _render_gpu_metrics(util, mem_used, mem_total)
            if gpu_metrics is None:
                gpu_metrics = ""
        elif not outputs:
            status = ""
            disable = True
            gpu_metrics = ""
        else:
            gpu_metrics = ""
            # Clear live GPU metrics when no benchmarks running
            with nvidia_lock:
                nvidia_state["gpu_utilization"] = None
                nvidia_state["gpu_memory_used"] = None
                nvidia_state["gpu_memory_total"] = None

        if any_error and first_error_key:
            retry_style = _RETRY_VISIBLE
            last_failed = first_error_key

        ts = f"Last updated: {datetime.now().strftime('%H:%M:%S')}"
        return (hpl, stream, hpcg, hplmxp, osu, nccl, cpu_hpl, sanity,
                status, disable,
                cancel_style, retry_style, last_failed, gpu_metrics, ts)
    except Exception as e:
        return (no_update, no_update, no_update, no_update,
                no_update, no_update, no_update, no_update,
                f"Polling error: {e}", False,
                _CANCEL_HIDDEN, _RETRY_HIDDEN, no_update, "", no_update)


# ======================================================================
# GPU Info summary callback
# ======================================================================

@app.callback(
    Output("nvidia-gpu-info-body", "children"),
    Input("nvidia-bench-poll", "n_intervals"),
    Input("nvidia-bench-poll", "disabled"),
    prevent_initial_call=False,
)
def _update_gpu_info(_: int | None, disabled: bool | None) -> Any:
    """Populate the GPU info summary card (runs once at load, cached 60s)."""
    try:
        from data.gpu_info import get_gpu_summary
        info = get_gpu_summary()

        _lbl = {"fontSize": "0.78rem", "color": "#6a8aaa",
                "textTransform": "uppercase", "letterSpacing": "0.02em"}
        _val = {"fontWeight": "700", "color": "#e8eaed",
                "fontSize": "0.95rem", "marginLeft": "6px"}
        _item = {"display": "inline-block", "marginRight": "28px",
                 "marginBottom": "4px"}

        items = []
        if info.get("gpu_model") and info["gpu_model"] != "Unknown (SSH unavailable)":
            items.extend([
                html.Div([
                    html.Span("Model:", style=_lbl),
                    html.Span(info["gpu_model"], style=_val),
                ], style=_item),
                html.Div([
                    html.Span("Count:", style=_lbl),
                    html.Span(str(info["gpu_count"]), style={**_val, "color": "#76b900"}),
                ], style=_item),
                html.Div([
                    html.Span("Memory:", style=_lbl),
                    html.Span(info["gpu_memory"], style=_val),
                ], style=_item),
                html.Div([
                    html.Span("Driver:", style=_lbl),
                    html.Span(info["driver_version"], style=_val),
                ], style=_item),
            ])
        else:
            items.append(html.Div(
                "GPU info unavailable — SSH to cluster required",
                style={"color": "#4a6480", "fontSize": "0.8rem"},
            ))

        return html.Div(items, style={"display": "flex", "flexWrap": "wrap",
                                       "alignItems": "center"})
    except Exception as exc:
        return html.Div(
            f"Error loading GPU info: {exc}",
            style={"color": "#ff6b6b", "fontSize": "0.8rem"},
        )


# ======================================================================
# History panel callbacks
# ======================================================================

@app.callback(
    Output("nvidia-history-collapse", "is_open"),
    Output("nvidia-history-body", "children"),
    Input("nvidia-history-toggle", "n_clicks"),
    State("nvidia-history-collapse", "is_open"),
    prevent_initial_call=True,
)
def _toggle_history(n_clicks: int | None, is_open: bool) -> tuple[Any, Any]:
    """Toggle the results history panel and load data."""
    if not n_clicks:
        return no_update, no_update

    new_open = not is_open
    if not new_open:
        return False, no_update

    # Load history when opening
    try:
        from data.nvidia_history import get_benchmark_history
        history = get_benchmark_history(max_per_type=5)

        if not history:
            return True, html.Div(
                "No NVIDIA benchmark results found in outputs directory.",
                style={"color": "#4a6480", "fontSize": "0.8rem"},
            )

        _BENCH_LABELS = {
            "hpl": ("HPL", "#FF9900"),
            "stream": ("STREAM", "#36A2EB"),
            "hpcg": ("HPCG", "#4BC0C0"),
            "hplmxp": ("HPL-MxP", "#9966FF"),
            "osu": ("OSU MPI", "#FF6384"),
            "nccl": ("NCCL", "#FFCE56"),
            "cpu_hpl": ("CPU-HPL", "#e67e22"),
            "sanity": ("Sanity", "#2ecc71"),
        }

        sections = []
        for key in _BENCH_KEYS:
            results = history.get(key, [])
            if not results:
                continue
            label, color = _BENCH_LABELS.get(key, (key.upper(), ACCENT))

            rows = []
            for r in results:
                fname = r.get("_filename", "?")
                mtime = r.get("_mtime")
                ts = (datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M")
                      if mtime else "?")
                # Extract key metric for compact display
                metric = ""
                if key in ("hpl", "hplmxp", "cpu_hpl"):
                    gf = r.get("gflops")
                    metric = f"{gf} GFLOPS" if gf else ""
                elif key == "stream":
                    triad = r.get("triad_mbps")
                    metric = f"Triad: {triad} MB/s" if triad else ""
                elif key == "hpcg":
                    gf = r.get("gflops")
                    metric = f"{gf} GFLOPS" if gf else ""
                elif key in ("osu", "nccl"):
                    op = r.get("operation", "")
                    metric = f"Op: {op}" if op else ""
                elif key == "sanity":
                    ok = r.get("passed")
                    metric = "PASS" if ok else "FAIL" if ok is not None else ""

                rows.append(html.Tr([
                    html.Td(ts, style={"color": "#8da8c4", "fontSize": "0.75rem",
                                       "padding": "4px 8px"}),
                    html.Td(metric, style={"color": "#c8d4e0", "fontSize": "0.75rem",
                                           "padding": "4px 8px"}),
                    html.Td(fname, style={"color": "#4a6480", "fontSize": "0.7rem",
                                          "padding": "4px 8px"}),
                ]))

            sections.append(html.Div([
                html.Div(label, style={
                    "color": color, "fontWeight": "700", "fontSize": "0.82rem",
                    "marginBottom": "4px", "marginTop": "8px",
                }),
                html.Table([
                    html.Thead(html.Tr([
                        html.Th("Date", style={"color": "#4a6480", "fontSize": "0.7rem",
                                               "padding": "2px 8px", "fontWeight": "600"}),
                        html.Th("Result", style={"color": "#4a6480", "fontSize": "0.7rem",
                                                 "padding": "2px 8px", "fontWeight": "600"}),
                        html.Th("File", style={"color": "#4a6480", "fontSize": "0.7rem",
                                               "padding": "2px 8px", "fontWeight": "600"}),
                    ])),
                    html.Tbody(rows),
                ], style={"width": "100%", "borderCollapse": "collapse"}),
            ]))

        return True, html.Div(sections)

    except Exception as exc:
        return True, html.Div(
            f"Error loading history: {exc}",
            style={"color": "#ff6b6b", "fontSize": "0.8rem"},
        )


# ======================================================================
# AI Benchmark Analysis callback
# ======================================================================

@app.callback(
    Output("nvidia-ai-perf-body",    "children"),
    Output("nvidia-ai-network-body", "children"),
    Output("nvidia-ai-status",       "children"),
    Input("btn-nvidia-ai-analysis",  "n_clicks"),
    prevent_initial_call=True,
)
def _run_nvidia_ai_analysis(n_clicks: int | None) -> tuple[Any, Any, Any]:
    """Load all benchmark data and run AI analysis."""
    if not n_clicks:
        return no_update, no_update, no_update

    try:
        from components.ui_helpers import render_ai_text
        from predictor.benchmarks import (
            load_all_benchmark_data,
            predict_benchmark_performance,
            predict_network_performance,
        )

        bench_data = load_all_benchmark_data()
        if not bench_data:
            msg = "No benchmark results found. Run benchmarks first."
            return html.P(msg, className="text-muted"), \
                   html.P(msg, className="text-muted"), msg

        perf_text = predict_benchmark_performance(bench_data)
        perf_div  = render_ai_text(perf_text)

        perftest = bench_data.get("perftest")
        if perftest:
            net_text = predict_network_performance(perftest)
            net_div  = render_ai_text(net_text)
        else:
            net_div = html.P("No IB perftest data available. "
                             "Run IB Network tests to enable network analysis.",
                             className="text-muted")

        benchmarks_found = len([k for k in bench_data if bench_data[k]])
        status = f"AI analysis complete — {benchmarks_found} benchmark(s) analyzed."
        return perf_div, net_div, status
    except Exception as e:
        err = html.P(f"AI analysis error: {e}",
                     style={"color": "#ff4444", "fontSize": "0.85rem"})
        return err, err, f"Error: {e}"
