"""
Callbacks for the Max Power Stress Test section of the Stress Testing tab.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

import dash_bootstrap_components as dbc
import plotly.graph_objs as go
from dash import Input, Output, State, html, no_update

import state as st
from app import app
from components.ui_helpers import empty_fig, skeleton_fig, skeleton_loading
from config import CHART_LAYOUT, NVIDIA_GREEN
from settings import OUTPUTS_DIR, short_node_name

_SAFE_OUTPUT_DIR = OUTPUTS_DIR.resolve()


def _safe_load_json(file_path: str | Path) -> Any:
    """Load JSON from a file path, validating it's within the outputs directory."""
    resolved = Path(file_path).resolve()
    if not str(resolved).startswith(str(_SAFE_OUTPUT_DIR.resolve())):
        raise ValueError(f"Path outside outputs directory: {file_path}")
    return json.loads(resolved.read_text(errors="replace"))


_RED = "#d13212"
_GREEN = "#2ecc71"
_ORANGE = "#f39c12"
_BLUE = "#3498db"


# ── Background runner ────────────────────────────────────────────

def _run_maxpower_in_background(duration: int, standalone: bool) -> None:
    """Execute the max power stress test in a background thread."""
    with st.maxpower_lock:
        st.maxpower_state.update({
            "status": "running",
            "message": f"{'Standalone' if standalone else 'SLURM'} max power test — "
                       f"duration {duration}s",
            "duration_sec": duration,
            "elapsed_sec": 0,
            "progress_pct": 0,
        })

    start = time.time()

    # Progress updater
    def _update_progress():
        while True:
            with st.maxpower_lock:
                if st.maxpower_state["status"] != "running":
                    break
                elapsed = int(time.time() - start)
                pct = min(99, int(elapsed * 100 / max(duration, 1)))
                st.maxpower_state["elapsed_sec"] = elapsed
                st.maxpower_state["progress_pct"] = pct
            time.sleep(5)

    progress_thread = threading.Thread(target=_update_progress, daemon=True)
    progress_thread.start()

    try:
        if standalone:
            from benchmarks.max_power import run_max_power_standalone
            result = run_max_power_standalone(duration=duration)
        else:
            from benchmarks.max_power import run_max_power_test
            result = run_max_power_test(duration=duration)

        job_id = result.get("job_id", "?")
        n_nodes = result.get("node_count", 0)
        with st.maxpower_lock:
            st.maxpower_state.update({
                "status": "done",
                "job_id": job_id,
                "progress_pct": 100,
                "message": f"Complete — Job {job_id}, {n_nodes} node(s) tested",
            })
    except Exception as e:
        with st.maxpower_lock:
            st.maxpower_state.update({
                "status": "error",
                "message": f"Error: {e}",
            })


# ── Visualisation helpers ────────────────────────────────────────

def _build_temp_gauge(report: dict[str, Any]) -> go.Figure:
    """Build a temperature gauge from maxpower results."""
    nodes = report.get("nodes", {})
    if not nodes:
        return empty_fig("No data", height=260)

    peak_temps = [n.get("peak_cpu_temp_c", 0) for n in nodes.values()]
    peak = max(peak_temps) if peak_temps else 0

    if peak >= 90:
        color, label = "#e74c3c", "CRITICAL"
    elif peak >= 75:
        color, label = _ORANGE, "Warm"
    elif peak > 0:
        color, label = _GREEN, "Normal"
    else:
        color, label = _BLUE, "No sensor"

    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=peak,
        number={"suffix": "°C", "font": {"size": 28, "color": "white"}},
        title={"text": label, "font": {"size": 14, "color": color}},
        gauge={
            "axis": {"range": [0, 110], "tickcolor": "#213a52",
                     "tickfont": {"color": "#4a6480", "size": 9}},
            "bar": {"color": color, "thickness": 0.7},
            "bgcolor": "rgba(0,0,0,0)", "bordercolor": "#213a52",
            "steps": [
                {"range": [0,  60], "color": "rgba(46,204,113,0.12)"},
                {"range": [60, 80], "color": "rgba(243,156,18,0.12)"},
                {"range": [80, 110], "color": "rgba(231,76,60,0.12)"},
            ],
            "threshold": {"line": {"color": "white", "width": 2},
                          "thickness": 0.8, "value": peak},
        },
    ))
    fig.update_layout(
        template="plotly_dark", height=260,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(t=30, b=10, l=20, r=20),
    )
    return fig


def _build_temp_timeline(report: dict[str, Any]) -> go.Figure:
    """Build temperature timeline from monitor stats."""
    monitor = report.get("monitor_stats", {})
    if not monitor:
        return empty_fig("No monitoring data", height=260)

    fig = go.Figure()
    for node, mdata in monitor.items():
        stats = mdata.get("stats", {})
        cpu_stat = stats.get("cpu_temp_c", {})
        gpu_stat = stats.get("gpu_temp_c", {})

        # Build synthetic timeline from stats
        if cpu_stat.get("samples", 0) > 0:
            short = short_node_name(node)
            fig.add_trace(go.Scatter(
                x=["Min", "Avg", "Max"],
                y=[cpu_stat.get("min", 0), cpu_stat.get("avg", 0), cpu_stat.get("max", 0)],
                mode="lines+markers", name=f"{short} CPU",
                line=dict(width=2), marker=dict(size=8),
            ))
        if gpu_stat.get("samples", 0) > 0 and gpu_stat.get("max", 0) > 0:
            short = short_node_name(node)
            fig.add_trace(go.Scatter(
                x=["Min", "Avg", "Max"],
                y=[gpu_stat.get("min", 0), gpu_stat.get("avg", 0), gpu_stat.get("max", 0)],
                mode="lines+markers", name=f"{short} GPU",
                line=dict(width=2, dash="dash"), marker=dict(size=8, symbol="diamond"),
            ))

    fig.update_layout(
        **{**CHART_LAYOUT, "legend": dict(font=dict(size=9), orientation="h", y=-0.25)},
        height=260,
        margin=dict(t=30, b=40, l=50, r=20),
        yaxis_title="Temperature (°C)",
    )
    return fig


def _build_power_chart(report: dict[str, Any]) -> go.Figure:
    """Build power and frequency chart."""
    nodes = report.get("nodes", {})
    if not nodes:
        return empty_fig("No data", height=260)

    node_names, freq_avg, freq_min, freq_max, gpu_power = [], [], [], [], []
    for name in sorted(nodes.keys()):
        nd = nodes[name]
        short = short_node_name(name)
        node_names.append(short)
        freq_avg.append(nd.get("cpu_freq_avg_mhz", 0))
        freq_min.append(nd.get("cpu_freq_min_mhz", 0))
        freq_max.append(nd.get("cpu_freq_max_mhz", 0))
        gpu_power.append(nd.get("peak_gpu_power_w", 0))

    fig = go.Figure()
    fig.add_trace(go.Bar(name="CPU Freq Avg (MHz)", x=node_names, y=freq_avg,
                         marker_color=_BLUE, opacity=0.8))
    if any(p > 0 for p in gpu_power):
        fig.add_trace(go.Bar(name="GPU Peak Power (W)", x=node_names, y=gpu_power,
                             marker_color=_ORANGE, opacity=0.8))

    fig.update_layout(
        **{**CHART_LAYOUT, "legend": dict(font=dict(size=9), orientation="h", y=-0.25)},
        height=260, barmode="group",
        margin=dict(t=30, b=40, l=50, r=20),
    )
    return fig


def _build_node_grid(report: dict[str, Any]) -> html.Div | html.P:
    """Build per-node result cards."""
    nodes = report.get("nodes", {})
    if not nodes:
        return html.P("No per-node data available.", className="text-muted")

    cards = []
    for name in sorted(nodes.keys()):
        nd = nodes[name]
        throttled = nd.get("throttle_detected", False)
        peak_temp = nd.get("peak_cpu_temp_c", 0)
        peak_gpu = nd.get("peak_gpu_temp_c", 0)
        duration = nd.get("duration_actual_sec", nd.get("duration_requested_sec", 0))
        status = nd.get("status", "unknown")

        if throttled:
            border, bg, icon = "#e74c3c", "rgba(231,76,60,0.08)", "🔴"
        elif peak_temp >= 80:
            border, bg, icon = _ORANGE, "rgba(243,156,18,0.08)", "🟡"
        elif status == "completed":
            border, bg, icon = _GREEN, "rgba(46,204,113,0.08)", "🟢"
        else:
            border, bg, icon = "#6a8aaa", "rgba(106,138,170,0.08)", "⚪"

        short = short_node_name(name)
        details = [
            html.Div([
                html.Span(f"{icon} ", style={"fontSize": "0.9rem"}),
                html.Strong(short, style={"fontSize": "0.85rem"}),
                html.Span(f" {status}",
                          style={"float": "right", "color": border,
                                 "fontWeight": "600", "fontSize": "0.8rem"}),
            ], style={"marginBottom": "4px"}),
        ]

        badges = []
        if nd.get("cpu_model"):
            badges.append(dbc.Badge(nd["cpu_model"][:30], color="secondary",
                                    className="me-1", style={"fontSize": "0.65rem"}))
        badges.append(dbc.Badge(f"CPU: {peak_temp}°C", color="danger" if peak_temp >= 80 else "info",
                                className="me-1", style={"fontSize": "0.65rem"}))
        if peak_gpu > 0:
            badges.append(dbc.Badge(f"GPU: {peak_gpu}°C",
                                    color="danger" if peak_gpu >= 80 else "info",
                                    className="me-1", style={"fontSize": "0.65rem"}))
        freq = nd.get("cpu_freq_avg_mhz", 0)
        if freq > 0:
            badges.append(dbc.Badge(f"{freq} MHz", color="primary",
                                    className="me-1", style={"fontSize": "0.65rem"}))
        if throttled:
            badges.append(dbc.Badge("THROTTLED", color="danger",
                                    className="me-1", style={"fontSize": "0.65rem"}))
        badges.append(dbc.Badge(f"{duration}s", color="secondary",
                                className="me-1", style={"fontSize": "0.65rem"}))

        details.append(html.Div(badges, style={"marginBottom": "3px"}))

        mem_alloc = nd.get("mem_alloc_gb", 0)
        io_size = nd.get("io_size_mb", 0)
        threads = nd.get("threads", 0)
        details.append(html.Div(
            f"{threads} threads | {mem_alloc}GB mem | {io_size}MB I/O",
            style={"fontSize": "0.72rem", "color": "#4a6480"},
        ))

        cards.append(html.Div(details, style={
            "border": f"1px solid {border}", "borderRadius": "8px",
            "padding": "8px 10px", "marginBottom": "6px", "backgroundColor": bg,
        }))

    return html.Div(cards)


def _build_summary(report: dict[str, Any] | None) -> html.Div | html.P:
    """Build test summary and findings."""
    if not report:
        return html.P("No results available.", className="text-muted")

    items = []
    items.append(html.Div([
        html.Strong("Job: "), f"{report.get('job_id', 'N/A')}  |  ",
        html.Strong("Mode: "), f"{report.get('mode', 'N/A')}  |  ",
        html.Strong("Nodes: "), f"{report.get('node_count', 0)}  |  ",
        html.Strong("Time: "), f"{report.get('timestamp', 'N/A')[:19]}",
    ], style={"fontSize": "0.82rem", "color": "#8da8c4", "marginBottom": "10px",
              "borderBottom": "1px solid #213a52", "paddingBottom": "8px"}))

    # Cluster summary
    cs = report.get("cluster_summary", {})
    if cs:
        items.append(html.Div([
            html.Span("Peak CPU Temp: ", style={"color": "#6a8aaa", "fontSize": "0.82rem"}),
            html.Span(f"{cs.get('peak_cpu_temp_c', 0)}°C",
                      style={"fontWeight": "700", "fontSize": "0.9rem",
                             "color": "#e74c3c" if cs.get("peak_cpu_temp_c", 0) >= 80 else _GREEN}),
        ], className="mb-1"))
        if cs.get("peak_gpu_temp_c", 0) > 0:
            items.append(html.Div([
                html.Span("Peak GPU Temp: ", style={"color": "#6a8aaa", "fontSize": "0.82rem"}),
                html.Span(f"{cs.get('peak_gpu_temp_c', 0)}°C",
                          style={"fontWeight": "700", "fontSize": "0.9rem",
                                 "color": "#e74c3c" if cs.get("peak_gpu_temp_c", 0) >= 80 else _GREEN}),
            ], className="mb-1"))
        if cs.get("peak_gpu_power_w", 0) > 0:
            items.append(html.Div([
                html.Span("Peak GPU Power: ", style={"color": "#6a8aaa", "fontSize": "0.82rem"}),
                html.Span(f"{cs.get('peak_gpu_power_w', 0)}W",
                          style={"fontWeight": "700", "fontSize": "0.9rem", "color": _ORANGE}),
            ], className="mb-1"))
        throttled = cs.get("throttled_nodes", [])
        if throttled:
            items.append(html.Div([
                html.Span("⚠ THROTTLED: ", style={"color": "#e74c3c", "fontWeight": "700",
                                                    "fontSize": "0.85rem"}),
                html.Span(", ".join(throttled),
                          style={"color": "#e74c3c", "fontSize": "0.82rem"}),
            ], className="mb-2"))
        else:
            items.append(html.Div([
                html.Span("✓ ", style={"color": _GREEN}),
                html.Span("No thermal throttling detected",
                          style={"color": _GREEN, "fontWeight": "600", "fontSize": "0.82rem"}),
            ], className="mb-2"))

    # Per-node summary
    nodes = report.get("nodes", {})
    for name in sorted(nodes.keys()):
        nd = nodes[name]
        short = short_node_name(name)
        throttled = nd.get("throttle_detected", False)
        icon = "🔴" if throttled else "🟢"
        items.append(html.Div([
            html.Span(f"{icon} {short}: ", style={"fontWeight": "600", "fontSize": "0.8rem"}),
            html.Span(
                f"CPU {nd.get('peak_cpu_temp_c', 0)}°C "
                f"| Freq {nd.get('cpu_freq_avg_mhz', 0)}-{nd.get('cpu_freq_max_mhz', 0)} MHz "
                f"| Mem {nd.get('mem_used_gb', 0)}GB "
                + (f"| GPU {nd.get('peak_gpu_temp_c', 0)}°C {nd.get('peak_gpu_power_w', 0)}W"
                   if nd.get("peak_gpu_temp_c", 0) > 0 else ""),
                style={"fontSize": "0.78rem", "color": "#8da8c4"},
            ),
        ], style={"marginBottom": "3px"}))

    return html.Div(items)


def _empty_maxpower_outputs() -> tuple[go.Figure, go.Figure, go.Figure, html.P, html.P]:
    """Return empty state for all max power output elements."""
    no = html.P("Click 'Launch Max Power Test' to begin.", className="text-muted")
    return (
        empty_fig("No Data", height=260),
        empty_fig("No Data", height=260),
        empty_fig("No Data", height=260),
        no, no,
    )


def _format_maxpower(report: dict[str, Any]) -> tuple[go.Figure, go.Figure, go.Figure, html.Div | html.P, html.Div | html.P]:
    """Convert a report dict into the 5 dash output values."""
    return (
        _build_temp_gauge(report),
        _build_temp_timeline(report),
        _build_power_chart(report),
        _build_node_grid(report),
        _build_summary(report),
    )


# ── Callbacks ────────────────────────────────────────────────────

@app.callback(
    Output("maxpower-status-bar",     "children"),
    Output("maxpower-poll-interval",  "disabled"),
    Input("btn-launch-maxpower",      "n_clicks"),
    State("maxpower-duration",        "value"),
    State("maxpower-standalone-check", "value"),
    prevent_initial_call=True,
)
def launch_maxpower(n_clicks: int | None, duration: int | None, standalone_check: list[str] | None) -> tuple[Any, bool]:
    """Launch the max power stress test in background."""
    if not n_clicks:
        return no_update, no_update

    standalone = "standalone" in (standalone_check or [])
    duration = int(duration or 300)

    with st.maxpower_lock:
        if st.maxpower_state["status"] == "running":
            return html.Div([
                html.Span("⚡ Already running: ", style={"color": _ORANGE}),
                html.Span(st.maxpower_state["message"],
                          style={"color": "#8da8c4", "fontSize": "0.82rem"}),
            ]), False

    threading.Thread(
        target=_run_maxpower_in_background,
        args=(duration, standalone),
        daemon=True,
    ).start()

    mode = "standalone" if standalone else "SLURM"
    return html.Div([
        dbc.Progress(value=0, id="maxpower-progress-inline",
                     style={"height": "6px", "marginBottom": "6px"},
                     color="danger"),
        html.Span(f"⚡ Starting {mode} max power test ({duration}s)...",
                  style={"color": _RED, "fontWeight": "600", "fontSize": "0.82rem"}),
    ]), False


@app.callback(
    Output("maxpower-status-bar",       "children",  allow_duplicate=True),
    Output("maxpower-poll-interval",    "disabled",  allow_duplicate=True),
    Output("maxpower-temp-gauge",       "figure"),
    Output("maxpower-temp-timeline",    "figure"),
    Output("maxpower-power-chart",      "figure"),
    Output("maxpower-node-grid",        "children"),
    Output("maxpower-summary-body",     "children"),
    Output("maxpower-history-dropdown", "options"),
    Input("maxpower-poll-interval",     "n_intervals"),
    prevent_initial_call=True,
)
def poll_maxpower(n_intervals: int | None) -> tuple[Any, ...]:
    """Poll max power test status and update UI."""
    from benchmarks.max_power import get_maxpower_history, load_latest_maxpower

    with st.maxpower_lock:
        status = st.maxpower_state["status"]
        msg = st.maxpower_state["message"]
        pct = st.maxpower_state["progress_pct"]
        elapsed = st.maxpower_state["elapsed_sec"]
        duration = st.maxpower_state["duration_sec"]

    history = get_maxpower_history()

    if status == "running":
        status_bar = html.Div([
            dbc.Progress(value=pct, style={"height": "6px", "marginBottom": "6px"},
                         color="danger", striped=True, animated=True),
            html.Span(f"⚡ {msg} — {elapsed}s / {duration}s ({pct}%)",
                      style={"color": _RED, "fontWeight": "600", "fontSize": "0.82rem"}),
        ])
        skel = skeleton_loading("Max power test running...", bar_color="red", num_lines=3)
        return (status_bar, False,
                skeleton_fig(260), skeleton_fig(260), skeleton_fig(260),
                skel, skel, history)

    if status == "done":
        status_bar = html.Div([
            dbc.Progress(value=100, style={"height": "6px", "marginBottom": "6px"},
                         color="success"),
            html.Span(f"✓ {msg}", style={"color": NVIDIA_GREEN, "fontWeight": "600",
                                          "fontSize": "0.82rem"}),
        ])
        report = load_latest_maxpower()
        if report:
            outputs = _format_maxpower(report)
        else:
            outputs = _empty_maxpower_outputs()
        return (status_bar, True, *outputs, history)

    if status == "error":
        status_bar = html.Span(f"✗ {msg}",
                               style={"color": "#e74c3c", "fontWeight": "600",
                                      "fontSize": "0.82rem"})
        return (status_bar, True, *_empty_maxpower_outputs(), history)

    # Idle: show latest results if available
    report = load_latest_maxpower()
    if report:
        outputs = _format_maxpower(report)
    else:
        outputs = _empty_maxpower_outputs()
    return ("", True, *outputs, history)


@app.callback(
    Output("maxpower-temp-gauge",    "figure",   allow_duplicate=True),
    Output("maxpower-temp-timeline", "figure",   allow_duplicate=True),
    Output("maxpower-power-chart",   "figure",   allow_duplicate=True),
    Output("maxpower-node-grid",     "children", allow_duplicate=True),
    Output("maxpower-summary-body",  "children", allow_duplicate=True),
    Input("maxpower-history-dropdown", "value"),
    prevent_initial_call=True,
)
def load_maxpower_from_history(selected_file: str | None) -> tuple[go.Figure, go.Figure, go.Figure, Any, Any]:
    """Load a historical max power test result."""
    if not selected_file:
        return (no_update,) * 5
    try:
        report = _safe_load_json(selected_file)
    except Exception as e:
        no = html.P(f"Error loading: {e}", className="text-danger")
        return (empty_fig("Error", 260), empty_fig("Error", 260),
                empty_fig("Error", 260), no, no)
    return _format_maxpower(report)


@app.callback(
    Output("maxpower-temp-gauge",    "figure",   allow_duplicate=True),
    Output("maxpower-temp-timeline", "figure",   allow_duplicate=True),
    Output("maxpower-power-chart",   "figure",   allow_duplicate=True),
    Output("maxpower-node-grid",     "children", allow_duplicate=True),
    Output("maxpower-summary-body",  "children", allow_duplicate=True),
    Input("auto-refresh",            "n_intervals"),
    State("active-tab", "data"),
    prevent_initial_call=True,
)
def auto_refresh_maxpower(n_intervals: int | None, active_tab: str | None) -> tuple[go.Figure, go.Figure, go.Figure, Any, Any]:
    """Auto-refresh max power results on the main refresh interval."""
    with st.maxpower_lock:
        if st.maxpower_state["status"] == "running":
            return (no_update,) * 5
    # Skip when stress tab is hidden
    if active_tab != "stress":
        return (no_update,) * 5

    from benchmarks.max_power import load_latest_maxpower
    report = load_latest_maxpower()
    if report:
        return _format_maxpower(report)
    return _empty_maxpower_outputs()
