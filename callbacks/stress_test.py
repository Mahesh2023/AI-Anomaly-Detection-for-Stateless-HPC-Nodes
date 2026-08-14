"""
Callbacks and background runner for the Stress Testing tab.
"""
from __future__ import annotations

import json
import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

import dash
import dash_bootstrap_components as dbc
import plotly.graph_objs as go
from dash import Input, Output, State, html

import state
from app import app
from components.ui_helpers import empty_fig, skeleton_fig, skeleton_loading
from config import CHART_LAYOUT, NVIDIA_GREEN
from data import get_full_cluster_status, load_latest_perftest
from predictor import load_latest_stress, run_all_predictions
from settings import OUTPUTS_DIR

_SAFE_OUTPUT_DIR = OUTPUTS_DIR.resolve()


def _safe_load_json(file_path: str | Path) -> Any:
    """Load JSON from a file path, validating it's within the outputs directory."""
    resolved = Path(file_path).resolve()
    if not str(resolved).startswith(str(_SAFE_OUTPUT_DIR.resolve())):
        raise ValueError(f"Path outside outputs directory: {file_path}")
    return json.loads(resolved.read_text(errors="replace"))


# ── Background runner ────────────────────────────────────────────

def _run_stress_in_background() -> None:
    """Submit stress test via SLURM and auto-run AI predictions on completion."""
    with state.stress_lock:
        state.stress_state.update({"status": "submitting",
                                   "message": "Submitting stress test to SLURM..."})
    try:
        from submit_stress_test import run_stress_test
        with state.stress_lock:
            state.stress_state.update({"status": "running",
                                       "message": "Stress test running on cluster..."})
        job_id = run_stress_test()
        with state.stress_lock:
            state.stress_state.update({
                "status":  "done",
                "job_id":  job_id,
                "message": f"Stress test complete (Job {job_id}). Running AI predictions...",
            })
        try:
            cluster  = get_full_cluster_status()
            stress   = load_latest_stress()
            perftest = load_latest_perftest()
            run_all_predictions(cluster, stress, perftest)
            with state.stress_lock:
                state.stress_state["message"] = f"Job {job_id} complete. AI predictions updated."
        except Exception as e:
            with state.stress_lock:
                state.stress_state["message"] = f"Job {job_id} done. Prediction failed: {e}"
    except Exception as e:
        with state.stress_lock:
            state.stress_state.update({"status": "error", "message": f"Error: {e}"})


def get_stress_history() -> list[dict[str, str]]:
    """Return dropdown options for available stress test JSON files, newest first."""
    files   = sorted(OUTPUTS_DIR.glob("stress_*.json"), reverse=True)
    results = []
    for f in files:
        if f.name.startswith("stress_raw") or f.name == "latest_stress.json":
            continue
        try:
            data    = json.loads(f.read_text())
            job_id  = data.get("job_id",    "?")
            ts      = data.get("timestamp", "")[:19]
            n_nodes = data.get("node_count", 0)
            results.append({
                "label": f"Job {job_id} — {ts} ({n_nodes} nodes)",
                "value": str(f),
            })
        except Exception:
            continue
    return results


# ── Chart builder ────────────────────────────────────────────────

def _build_stress_charts(stress: dict[str, Any] | None) -> tuple[go.Figure, go.Figure, go.Figure, html.Div | html.P]:
    """Return (cpu_fig, disk_fig, mem_fig, summary_body) from a stress data dict."""
    if not stress or not stress.get("nodes"):
        no = html.P("No data in this stress test run.", className="text-muted")
        return (empty_fig("No stress data"), empty_fig("No stress data"),
                empty_fig("No stress data"), no)

    nodes_data  = stress["nodes"]
    node_names  = sorted(nodes_data.keys())
    cpu_rows, disk_rows, mem_rows, summary_items = [], [], [], []

    for name in node_names:
        sections  = nodes_data[name]
        cpu_bench = sections.get("CPU_BENCH", {})
        cpu_p     = cpu_bench.get("parsed", {}) if isinstance(cpu_bench, dict) else {}
        cpu_ms    = cpu_p.get("cpu_elapsed_ms", "0")
        single_ms = cpu_p.get("single_core_ms", "0")
        try:
            cpu_rows.append({"Node": name, "Multi-core (ms)": int(cpu_ms),
                             "Single-core (ms)": int(single_ms)})
        except (ValueError, TypeError):
            cpu_rows.append({"Node": name, "Multi-core (ms)": 0, "Single-core (ms)": 0})

        disk_bench = sections.get("DISK_BENCH", {})
        disk_p     = disk_bench.get("parsed", {}) if isinstance(disk_bench, dict) else {}
        try:
            w_mbps = float(disk_p.get("seq_write_mbps", "0"))
            r_mbps = float(disk_p.get("seq_read_mbps",  "0"))
            iops   = int(disk_p.get("random_4k_iops",   "0"))
        except (ValueError, TypeError):
            w_mbps, r_mbps, iops = 0, 0, 0
        disk_rows.append({"Node": name, "Write MB/s": w_mbps,
                          "Read MB/s": r_mbps, "4K IOPS": iops})

        mem_bench = sections.get("MEM_BENCH", {})
        mem_p     = mem_bench.get("parsed", {}) if isinstance(mem_bench, dict) else {}
        try:
            mem_512 = int(mem_p.get("mem_512mb_throughput_ms", "0"))
            rand_64 = int(mem_p.get("random_64mb_ms",          "0"))
        except (ValueError, TypeError):
            mem_512, rand_64 = 0, 0
        mem_rows.append({"Node": name, "512MB zero (ms)": mem_512,
                         "64MB random (ms)": rand_64})

        info   = sections.get("STRESS_INFO", {})
        info_p = info.get("parsed", {}) if isinstance(info, dict) else {}
        summary_items.append(html.Div([
            html.Strong(name, className="me-2"),
            dbc.Badge(f"CPUs: {info_p.get('ncpu', '?')}", color="info",    className="me-1"),
            dbc.Badge(f"CPU: {cpu_ms}ms",                  color="primary", className="me-1"),
            dbc.Badge(f"Disk W: {w_mbps}MB/s",             color="success", className="me-1"),
            dbc.Badge(f"IOPS: {iops}",                     color="warning", className="me-1"),
        ], className="mb-2"))

    import pandas as pd  # lazy import — only needed when rendering stress results

    if cpu_rows:
        df_cpu  = pd.DataFrame(cpu_rows)
        cpu_fig = go.Figure()
        cpu_fig.add_trace(go.Bar(name="Multi-core",  x=df_cpu["Node"],
                                  y=df_cpu["Multi-core (ms)"],  marker_color="#e74c3c"))
        cpu_fig.add_trace(go.Bar(name="Single-core", x=df_cpu["Node"],
                                  y=df_cpu["Single-core (ms)"], marker_color="#3498db"))
        cpu_fig.update_layout(**{**CHART_LAYOUT, "barmode": "group", "height": 280,
                               "margin": dict(t=30, b=40)})
    else:
        cpu_fig = empty_fig("No CPU bench data")

    if disk_rows:
        df_disk  = pd.DataFrame(disk_rows)
        disk_fig = go.Figure()
        disk_fig.add_trace(go.Bar(name="Seq Write MB/s", x=df_disk["Node"],
                                   y=df_disk["Write MB/s"], marker_color="#2ecc71"))
        disk_fig.add_trace(go.Bar(name="Seq Read MB/s",  x=df_disk["Node"],
                                   y=df_disk["Read MB/s"], marker_color="#9b59b6"))
        disk_fig.update_layout(**{**CHART_LAYOUT, "barmode": "group", "height": 280,
                                "margin": dict(t=30, b=40)})
    else:
        disk_fig = empty_fig("No disk bench data")

    if mem_rows:
        df_mem  = pd.DataFrame(mem_rows)
        mem_fig = go.Figure()
        mem_fig.add_trace(go.Bar(name="512MB zero copy", x=df_mem["Node"],
                                  y=df_mem["512MB zero (ms)"], marker_color="#e67e22"))
        mem_fig.add_trace(go.Bar(name="64MB urandom",    x=df_mem["Node"],
                                  y=df_mem["64MB random (ms)"], marker_color="#1abc9c"))
        mem_fig.update_layout(**{**CHART_LAYOUT, "barmode": "group", "height": 280,
                               "margin": dict(t=30, b=40)})
    else:
        mem_fig = empty_fig("No memory bench data")

    summary_body = html.Div([
        html.P([html.Strong("Job ID: "),    str(stress.get("job_id",     "N/A"))]),
        html.P([html.Strong("Timestamp: "), str(stress.get("timestamp",  "N/A"))]),
        html.P([html.Strong("Nodes: "),     str(stress.get("node_count", 0))]),
        html.Hr(),
        *summary_items,
    ]) if summary_items else html.P("No summary data", className="text-muted")

    return cpu_fig, disk_fig, mem_fig, summary_body


# ── Callbacks ────────────────────────────────────────────────────

@app.callback(
    [
        Output("stress-cpu-chart",    "figure"),
        Output("stress-disk-chart",   "figure"),
        Output("stress-mem-chart",    "figure"),
        Output("stress-summary-body", "children"),
        Output("stress-last-updated", "children"),
    ],
    Input("auto-refresh", "n_intervals"),
    State("active-tab", "data"),
)
def update_stress_panels(n_intervals: int | None, active_tab: str | None) -> tuple[go.Figure, go.Figure, go.Figure, Any, str]:
    # Skip expensive work when tab is hidden (unless a job is running)
    with state.stress_lock:
        st = state.stress_state.copy()
    if active_tab != "stress" and st["status"] not in ("submitting", "running"):
        raise dash.exceptions.PreventUpdate
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if st["status"] in ("submitting", "running"):
        msg  = st.get("message", "Running stress test...")
        skel = skeleton_loading(msg, bar_color="orange", num_lines=3)
        return skeleton_fig(280), skeleton_fig(280), skeleton_fig(280), skel, f"Last updated: {now_str}"
    cpu_fig, disk_fig, mem_fig, summary_body = _build_stress_charts(load_latest_stress())
    return cpu_fig, disk_fig, mem_fig, summary_body, f"Last updated: {now_str}"


@app.callback(
    Output("modal-stress-confirm", "is_open"),
    Input("btn-submit-stress", "n_clicks"),
    Input("btn-stress-cancel", "n_clicks"),
    State("modal-stress-confirm", "is_open"),
    prevent_initial_call=True,
)
def toggle_stress_confirm_modal(n_submit: int | None, n_cancel: int | None, is_open: bool) -> bool:
    """Open the confirmation modal when Run is clicked; close on Cancel."""
    ctx = dash.callback_context
    if not ctx.triggered:
        return dash.no_update
    trigger_id = ctx.triggered[0]["prop_id"].split(".")[0]
    if trigger_id == "btn-submit-stress":
        # Don't open if already running
        with state.stress_lock:
            if state.stress_state["status"] in ("submitting", "running"):
                return False
        return True
    if trigger_id == "btn-stress-cancel":
        return False
    return is_open


@app.callback(
    [
        Output("stress-submit-status", "children"),
        Output("stress-poll-interval", "disabled"),
        Output("modal-stress-confirm", "is_open", allow_duplicate=True),
    ],
    Input("btn-stress-confirm", "n_clicks"),
    prevent_initial_call=True,
)
def confirm_and_submit_stress_test(n_clicks: int | None) -> tuple[Any, bool, bool]:
    """Actually submit the stress test after user confirms the modal."""
    with state.stress_lock:
        if state.stress_state["status"] in ("submitting", "running"):
            return (
                html.Span(
                    f"Already running: {state.stress_state['message']}",
                    className="loading-status",
                ),
                False,
                False,
            )
        state.stress_state.update({"status": "submitting",
                                   "message": "Starting...", "job_id": None})
    threading.Thread(target=_run_stress_in_background, daemon=True).start()
    return (
        html.Span("Submitting stress test to SLURM...", className="loading-status"),
        False,
        False,
    )


@app.callback(
    [
        Output("stress-submit-status",    "children",  allow_duplicate=True),
        Output("stress-poll-interval",    "disabled",  allow_duplicate=True),
        Output("stress-history-dropdown", "options"),
    ],
    Input("stress-poll-interval", "n_intervals"),
    prevent_initial_call=True,
)
def poll_stress_status(n_intervals: int | None) -> tuple[Any, bool, list[dict[str, str]]]:
    with state.stress_lock:
        status = state.stress_state["status"]
        msg    = state.stress_state["message"]

    history     = get_stress_history()
    keep_polling = status in ("submitting", "running")
    if keep_polling:
        status_el = html.Span(msg, className="loading-status")
    elif status == "done":
        status_el = html.Span(f"✓ {msg}", style={"color": NVIDIA_GREEN})
    elif status == "error":
        status_el = html.Span(f"✗ {msg}", style={"color": "#e74c3c"})
    else:
        status_el = msg
    return status_el, not keep_polling, history


@app.callback(
    [
        Output("stress-cpu-chart",    "figure",   allow_duplicate=True),
        Output("stress-disk-chart",   "figure",   allow_duplicate=True),
        Output("stress-mem-chart",    "figure",   allow_duplicate=True),
        Output("stress-summary-body", "children", allow_duplicate=True),
    ],
    Input("stress-history-dropdown", "value"),
    prevent_initial_call=True,
)
def load_stress_from_history(selected_file: str | None) -> tuple[go.Figure, go.Figure, go.Figure, Any]:
    if not selected_file:
        return (dash.no_update,) * 4
    try:
        stress = _safe_load_json(selected_file)
    except Exception as e:
        no = html.P(f"Error loading file: {e}", className="text-danger")
        return empty_fig("Error"), empty_fig("Error"), empty_fig("Error"), no
    return _build_stress_charts(stress)


@app.callback(
    Output("stress-download", "data"),
    Input("btn-stress-csv", "n_clicks"),
    prevent_initial_call=True,
)
def download_stress_csv(n_clicks: int | None) -> dict[str, str] | Any:
    """Export stress test results as CSV."""
    if not n_clicks:
        return dash.no_update
    import csv
    import io

    from benchmarks.stress import LOCAL_OUT_DIR
    latest = LOCAL_OUT_DIR / "latest_stress.json"
    if not latest.exists():
        return dash.no_update
    data = json.loads(latest.read_text(errors="replace"))
    nodes = data.get("nodes", {})
    if not nodes:
        return dash.no_update
    buf = io.StringIO()
    writer = csv.writer(buf)
    first = next(iter(nodes.values()))
    writer.writerow(["node"] + list(first.keys()))
    for name, nd in sorted(nodes.items()):
        writer.writerow([name] + list(nd.values()))
    return dict(content=buf.getvalue(), filename=f"stress_{data.get('job_id', 'export')}.csv")
