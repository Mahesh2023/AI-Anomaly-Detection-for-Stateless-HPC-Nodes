"""
Callbacks for the Cluster Overview tab, sidebar, health check trigger,
and the main data refresh callback (update_all).
"""
from __future__ import annotations

import logging
import random
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import dash
import dash_bootstrap_components as dbc
import plotly.graph_objs as go
from dash import Input, Output, State, dash_table, html

import state
from app import app
from components.ui_helpers import empty_fig
from config import (
    CARD_BG,
    CARD_BORDER,
    CHART_LAYOUT,
    NVIDIA_GREEN,
)
from data import (
    get_historical_jobs,
    load_latest_bmc_inventory,
)
from predictor import inject_anomalies, load_latest_stress
from settings import short_node_name

logger = logging.getLogger(__name__)

# ── Colour palette shared by chart helpers ───────────────────────
_NODE_COLORS = [NVIDIA_GREEN, "#3498db", "#e74c3c", "#f39c12", "#9b59b6",
                "#1abc9c", "#e67e22", "#2ecc71"]


def _get_cluster_type_display() -> str:
    """Return a human-readable name for the configured cluster type.

    Falls back to ``"Cluster"`` if the provider is not available.
    """
    try:
        from providers.factory import get_cluster_type_name
        return get_cluster_type_name()
    except Exception:
        return "Cluster"


def _scheduler_status(basic: dict) -> str:
    """Return the scheduler-active status from a node's basic info.

    Checks the generic ``scheduler_active`` field first, then falls
    back to the SLURM-specific ``slurmd_active`` for backward compat.
    """
    return (
        basic.get("scheduler_active")
        or basic.get("slurmd_active")
        or "unknown"
    )


# ── Sidebar cluster summary ──────────────────────────────────────

@app.callback(
    Output("sidebar-cluster-info", "children"),
    Input("cluster-status-store", "data"),
)
def update_sidebar_info(cluster):
    if not cluster or not cluster.get("nodes"):
        return "No data"
    nodes = cluster["nodes"]
    ok = sum(1 for nd in nodes.values() if nd.get("state") == "OK")
    warn_c = len(nodes) - ok
    return html.Div([
        html.Div([
            html.Span(f"{len(nodes)}",
                      style={"color": "#d1d9e2", "fontWeight": "700", "fontSize": "0.85rem"}),
            html.Span(" nodes", style={"color": "#4a6480"}),
        ]),
        html.Div([
            html.Span(f"{ok} ", style={"color": NVIDIA_GREEN, "fontWeight": "600"}),
            html.Span("healthy", style={"color": "#4a6480"}),
            html.Span(f"  {warn_c} ",
                      style={"color": "#f39c12", "fontWeight": "600", "marginLeft": "6px"})
            if warn_c else "",
            html.Span("warn" if warn_c else "", style={"color": "#4a6480"}) if warn_c else "",
        ], style={"marginTop": "2px"}),
    ])


# ── Health check trigger ─────────────────────────────────────────

@app.callback(
    [
        Output("healthcheck-status", "children"),
        Output("health-poll-interval", "disabled"),
    ],
    Input("btn-run-healthcheck", "n_clicks"),
    prevent_initial_call=True,
)
def submit_healthcheck(n_clicks):
    with state.health_lock:
        if state.health_state.get("status") == "running":
            return html.Span("Health check already running…",
                             className="loading-status"), False
        state.health_state.update({"status": "running", "error": None})

    def _run_health():
        try:
            res = subprocess.run(
                [sys.executable,
                 str(Path(__file__).parent.parent / "submit_healthcheck.py")],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
            if res.returncode != 0:
                with state.health_lock:
                    state.health_state.update({
                        "status": "error",
                        "error": res.stdout.strip() or "Health check failed",
                    })
            else:
                with state.health_lock:
                    state.health_state.update({"status": "done", "error": None})
        except Exception as e:
            with state.health_lock:
                state.health_state.update({"status": "error", "error": str(e)})

    threading.Thread(target=_run_health, daemon=True).start()
    return html.Span("Running health check…", className="loading-status"), False


@app.callback(
    [
        Output("healthcheck-status", "children", allow_duplicate=True),
        Output("health-poll-interval", "disabled", allow_duplicate=True),
    ],
    Input("health-poll-interval", "n_intervals"),
    prevent_initial_call=True,
)
def poll_health_status(n):
    with state.health_lock:
        st = state.health_state.copy()
    if st.get("status") == "running":
        return html.Span("Health check running…", className="loading-status"), False
    if st.get("status") == "done":
        return html.Span("✓ Health check complete",
                         style={"color": NVIDIA_GREEN}), True
    if st.get("status") == "error":
        return html.Span(f"✗ Health check failed: {st.get('error')}",
                         style={"color": "#e74c3c"}), True
    return dash.no_update, True


# ═══════════════════════════════════════════════════════════════════
# Helper functions for the main data-refresh callback
# ═══════════════════════════════════════════════════════════════════

def _build_stat_cards(nodes: dict[str, Any], node_names: list[str]) -> tuple[list[Any], int, int, set[str]]:
    """Build the overview stat-card row and return summary counts.

    Returns
    -------
    tuple
        (cards, ok_count, warn_count, all_flags)
    """
    total      = len(node_names)
    ok_count   = sum(1 for nd in nodes.values() if nd["state"] == "OK")
    warn_count = total - ok_count
    all_flags  = set()
    for nd in nodes.values():
        all_flags.update(nd.get("flags", []))

    total_cpus   = 0
    total_mem_gb = 0
    for nd in nodes.values():
        try: total_cpus += int(nd.get("cpu", {}).get("cpus", 0))
        except (ValueError, TypeError): pass
        try: total_mem_gb += float(nd.get("memory", {}).get("total_gb", 0))
        except (ValueError, TypeError): pass

    def _stat_box(label, value, color="#d1d9e2"):
        return dbc.Col(html.Div([
            html.Div(label, className="stat-label"),
            html.Div(str(value), className="stat-value", style={"color": color}),
        ], className="stat-card"), md=2)

    cards = [
        _stat_box("NodesTotal",    total,                    NVIDIA_GREEN),
        _stat_box("NodesUp",       ok_count,                 NVIDIA_GREEN),
        _stat_box("NodesDown",     warn_count,               "#e74c3c" if warn_count else NVIDIA_GREEN),
        _stat_box("CoresTotal",    f"{total_cpus:,}",        "#fff"),
        _stat_box("Memory (GB)",   f"{total_mem_gb:,.0f}",   "#fff"),
        _stat_box("Flags",         len(all_flags),           "#e74c3c" if all_flags else NVIDIA_GREEN),
    ]
    return cards, ok_count, warn_count, all_flags


def _build_info_panels(job: dict[str, Any], ok_count: int, warn_count: int) -> tuple[Any, go.Figure, Any]:
    """Build the job-info body, health-pie chart, and historical-jobs panel.

    Returns
    -------
    tuple
        (job_body, pie_fig, history_body)
    """
    # ── Job info ─────────────────────────────────────────────────
    job_body = html.Div([
        html.P([html.Strong("Job ID: "),    str(job.get("job_id",    "N/A"))]),
        html.P([html.Strong("Batch Host: "),str(job.get("batch_host","N/A"))]),
        html.P([html.Strong("Timestamp: "), str(job.get("timestamp", "N/A"))]),
        html.P([html.Strong("Partition: "), str(job.get("totals", {}).get("partition", "N/A"))]),
    ])

    # ── Health pie chart ─────────────────────────────────────────
    pie_fig = go.Figure(data=[go.Pie(
        labels=["OK", "WARN"],
        values=[ok_count, warn_count],
        marker_colors=["#28a745", "#ffc107"],
        hole=0.4,
    )])
    pie_fig.update_layout(**{**CHART_LAYOUT, "height": 220,
                            "margin": dict(t=10, b=10, l=10, r=10),
                            "showlegend": True})

    # ── Historical jobs ──────────────────────────────────────────
    hist_jobs = get_historical_jobs()
    if hist_jobs:
        hist_items = []
        for hj in hist_jobs[:10]:
            badge_color = "success" if hj.get("totals", {}).get("warn_unknown", 0) == 0 else "warning"
            hist_items.append(html.Div([
                html.Span(f"Job {hj['job_id']}", className="fw-bold me-2"),
                dbc.Badge(f"{hj.get('totals',{}).get('total_nodes',0)} nodes",
                          color=badge_color, className="me-1"),
                html.Small(hj.get("timestamp", "")[:19], className="text-muted"),
            ], className="mb-2"))
        history_body = html.Div(hist_items)
    else:
        history_body = html.P("No historical data", className="text-muted")

    return job_body, pie_fig, history_body


def _bmc_badges(hostname: str, bmc_by_host: dict[str, dict]) -> list:
    """Return inline BMC health badges for a node (power, health)."""
    bn = bmc_by_host.get(hostname)
    if not bn:
        return []
    _badge = {"fontSize": "0.62rem", "padding": "1px 6px", "borderRadius": "3px",
              "marginLeft": "6px", "fontWeight": "600", "verticalAlign": "middle"}
    badges: list = []
    if bn.get("status") != "ok":
        badges.append(html.Span("BMC unreachable", style={
            **_badge, "backgroundColor": "rgba(231,76,60,0.2)", "color": "#e74c3c"}))
        return badges
    sys_info = bn.get("system", {})
    power = sys_info.get("power_state", "")
    if power:
        pw_c = NVIDIA_GREEN if power == "On" else "#e74c3c"
        badges.append(html.Span(f"PWR {power}", style={
            **_badge, "backgroundColor": f"rgba({','.join(_hex_to_rgb(pw_c))},0.18)",
            "color": pw_c}))
    sys_h = sys_info.get("system_health_rollup", "")
    if sys_h and sys_h != "OK":
        hc = "#e74c3c" if sys_h == "Critical" else "#f39c12"
        badges.append(html.Span(f"HW {sys_h}", style={
            **_badge, "backgroundColor": f"rgba({','.join(_hex_to_rgb(hc))},0.18)",
            "color": hc}))
    return badges


def _hex_to_rgb(hex_color: str) -> tuple[str, str, str]:
    """Convert ``#RRGGBB`` to ``('R','G','B')`` decimal strings."""
    h = hex_color.lstrip("#")
    return (str(int(h[0:2], 16)), str(int(h[2:4], 16)), str(int(h[4:6], 16)))


def _build_node_details(nodes: dict[str, Any], node_names: list[str]) -> tuple[Any, Any, Any]:
    """Build the node summary table, status grid, and health-checks panel.

    Returns
    -------
    tuple
        (summary_table, node_status_panel, health_checks_panel)
    """
    # Load BMC inventory for hardware health enrichment
    try:
        bmc_inv = load_latest_bmc_inventory() or {}
    except Exception:
        bmc_inv = {}
    bmc_by_host: dict[str, dict] = {}
    for bn in bmc_inv.get("nodes", []):
        h = bn.get("hostname", "")
        if h:
            bmc_by_host[h] = bn
    # ── Node summary DataTable ───────────────────────────────────
    table_rows = []
    for name in node_names:
        nd   = nodes[name]
        basic = nd["basic"]
        mem   = nd["memory"]
        cpu   = nd["cpu"]
        mem_total = mem.get("total", mem.get("total_gb", ""))
        if isinstance(mem_total, (int, float)):
            mem_total = f"{mem_total} GB"
        table_rows.append({
            "Node":     name,
            "State":    nd["state"],
            "OS":       basic.get("os", "")[:40],
            "Kernel":   basic.get("kernel", ""),
            "CPUs":     cpu.get("cpus", ""),
            "Memory":   mem_total,
            "Load Avg": basic.get("loadavg", ""),
            "Uptime":   basic.get("uptime", "")[:30],
            "Scheduler": _scheduler_status(basic),
            "Flags":    ", ".join(nd.get("flags", [])) or "None",
        })

    if table_rows:
        import pandas as pd  # lazy import — only needed when table is rendered
        df_table = pd.DataFrame(table_rows)
        summary_table = dash_table.DataTable(
            data=df_table.to_dict("records"),
            columns=[{"name": c, "id": c} for c in df_table.columns],
            style_table={"overflowX": "auto"},
            style_header={
                "backgroundColor": "#1d2f44",
                "color": "#8da8c4",
                "fontWeight": "600",
                "fontSize": "0.78rem",
                "borderBottom": f"2px solid {CARD_BORDER}",
                "textTransform": "uppercase",
                "letterSpacing": "0.04em",
            },
            style_cell={
                "backgroundColor": CARD_BG,
                "color": "#c8d4e0",
                "border": f"1px solid {CARD_BORDER}",
                "textAlign": "left",
                "fontSize": "0.82rem",
                "padding": "8px 12px",
                "fontFamily": "-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
            },
            style_data_conditional=[
                {"if": {"row_index": "odd"}, "backgroundColor": "#162231"},
                {"if": {"filter_query": '{State} = "WARN"'},
                 "backgroundColor": "#2a1f0a", "color": "#f39c12"},
                {"if": {"filter_query": '{State} = "OK"'},
                 "backgroundColor": "#0f2820", "color": "#2ecc71"},
            ],
            page_size=20, sort_action="native", filter_action="native",
        )
    else:
        summary_table = html.P("No node data", className="text-muted")

    # ── Node status grid ─────────────────────────────────────────
    node_status_items = []
    for name in node_names:
        nd      = nodes[name]
        st_val  = nd.get("state", "OK")
        flags   = nd.get("flags", [])
        sched   = _scheduler_status(nd.get("basic", {}))
        has_error = st_val != "OK" or flags or "inactive" in str(sched).lower()

        is_stub = nd.get("_no_health_data", False)
        if is_stub:
            dot_color    = "#4a6480"
            status_label = "Pending"
        elif "inactive" in str(sched).lower():
            dot_color    = "#e74c3c"
            status_label = "Scheduler DOWN"
        elif any("error" in f.lower() or "mce" in f.lower() or "ecc" in f.lower()
                 for f in flags):
            dot_color    = "#e74c3c"
            status_label = "HW Error"
        elif any("high" in f.lower() or "pressure" in f.lower() for f in flags):
            dot_color    = "#f39c12"
            status_label = "Warning"
        elif st_val != "OK":
            dot_color    = "#f39c12"
            status_label = "WARN"
        else:
            dot_color    = NVIDIA_GREEN
            status_label = "Healthy"

        tag_cls = ("tag-err"  if dot_color == "#e74c3c" else
                   "tag-warn" if dot_color == "#f39c12" else "tag-ok")

        node_status_items.append(html.Div([
            html.Div([
                html.Span("●", style={"color": dot_color, "fontSize": "0.65rem",
                                       "marginRight": "9px", "verticalAlign": "middle"}),
                html.Span(short_node_name(name),
                          style={"fontWeight": "600", "fontSize": "0.84rem",
                                 "color": "#d1d9e2"}),
                html.Span(status_label, className=tag_cls,
                          style={"marginLeft": "9px"}),
            ] + _bmc_badges(name, bmc_by_host),
            style={"display": "flex", "alignItems": "center", "marginBottom": "3px"}),
            html.Div([
                html.Span(
                    "awaiting health check" if nd.get("_no_health_data") else
                    f"{nd.get('cpu', {}).get('cpus', '?')} cores",
                    style={"color": "#3d5a78", "fontSize": "0.72rem",
                           "fontStyle": "italic" if nd.get("_no_health_data") else "normal",
                           "marginRight": "12px"}),
            ] + ([] if nd.get("_no_health_data") else [
                html.Span(f"{nd.get('memory', {}).get('total', '?')} mem",
                          style={"color": "#4a6480", "fontSize": "0.72rem"}),
            ]) + ([html.Span(f" · {', '.join(flags)}",
                             style={"color": "#e74c3c", "fontSize": "0.72rem",
                                    "marginLeft": "6px"})]
                  if flags else []),
            style={"marginLeft": "22px"}),
        ], style={
            "padding": "7px 12px",
            "borderBottom": f"1px solid {CARD_BORDER}",
            "backgroundColor": "rgba(209,50,18,0.05)" if has_error else "transparent",
        }))

    node_status_panel = (html.Div(node_status_items) if node_status_items
                         else html.P("No nodes", className="text-muted"))

    # ── Health checks pass/fail table ────────────────────────────
    check_rows = []
    for name in node_names:
        nd    = nodes[name]
        short = short_node_name(name)
        if nd.get("_no_health_data"):
            continue
        checks = [
            ("scheduler", "active" in str(_scheduler_status(nd.get("basic", {}))).lower()),
            ("memory",   not any("mem"  in f.lower() for f in nd.get("flags", []))),
            ("cpu_load", not any("load" in f.lower() for f in nd.get("flags", []))),
            ("dmesg",    len(nd.get("dmesg_errors", [])) == 0),
            ("network",  not any("net"  in f.lower() for f in nd.get("flags", []))),
        ]
        for check_name, passed in checks:
            _td = {"padding": "5px 10px", "fontSize": "0.79rem",
                   "borderBottom": f"1px solid {CARD_BORDER}"}
            check_rows.append(html.Tr([
                html.Td(short, style={**_td, "color": "#8da8c4", "fontFamily": "monospace"}),
                html.Td(check_name, style={**_td, "color": "#c8d4e0"}),
                html.Td(html.Span("Pass" if passed else "Fail",
                                  className="tag-ok" if passed else "tag-err"),
                        style={"padding": "5px 10px",
                               "borderBottom": f"1px solid {CARD_BORDER}"}),
            ]))

    failed_rows  = [r for r in check_rows if "Fail" in str(r)]
    pass_rows    = [r for r in check_rows if "Pass" in str(r)]
    display_rows = failed_rows + pass_rows[:8] if failed_rows else pass_rows[:12]

    total_checks  = len(check_rows)
    passed_checks = len(pass_rows)
    all_pass      = passed_checks == total_checks
    hc_header     = html.Div([
        html.Span("✓" if all_pass else "✗",
                  style={"color": NVIDIA_GREEN if all_pass else "#e74c3c",
                         "fontWeight": "bold", "marginRight": "6px"}),
        html.Span(f"{passed_checks}/{total_checks} checks passed",
                  style={"fontSize": "0.8rem", "color": "#8da8c4"}),
    ], style={"borderBottom": f"1px solid {CARD_BORDER}", "padding": "7px 10px",
              "backgroundColor": "#1d2f44"})

    health_checks_panel = html.Div([
        hc_header,
        html.Table(display_rows, style={"width": "100%", "borderCollapse": "collapse"}),
    ])

    return summary_table, node_status_panel, health_checks_panel


def _build_charts(nodes: dict[str, Any], node_names: list[str], ts_store: dict[str, Any], time_label: str, anomaly_on: bool) -> tuple[go.Figure, go.Figure, go.Figure, dict[str, Any]]:
    """Accumulate time-series data and build utilization, memory, and load charts.

    Returns
    -------
    tuple
        (util_fig, mem_fig, la_fig, ts_store)
    """
    # ── Accumulate time-series for live charts ───────────────────
    ts_store["timestamps"].append(time_label)
    for idx, name in enumerate(node_names):
        nd    = nodes[name]
        short = short_node_name(name)
        la    = nd.get("basic", {}).get("loadavg", "")
        ncpu  = 1
        try: ncpu = int(nd.get("cpu", {}).get("cpus", 1))
        except (ValueError, TypeError): pass
        parts  = la.split()
        load_1m = 0
        if len(parts) >= 1:
            try: load_1m = float(parts[0])
            except (ValueError, TypeError): pass
        cpu_pct = min(round(load_1m / max(ncpu, 1) * 100, 1), 100)
        mem     = nd.get("memory", {})
        total_gb = mem.get("total_gb", 0) or 0
        free_gb  = mem.get("free_gb",  0) or 0
        mem_pct  = round((total_gb - free_gb) / max(total_gb, 0.1) * 100, 1) if total_gb else 0

        prev_cpu  = ts_store["cpu"].get(short,  [cpu_pct])[-1]  if ts_store["cpu"].get(short)  else cpu_pct
        prev_mem  = ts_store["mem"].get(short,  [mem_pct])[-1]  if ts_store["mem"].get(short)  else mem_pct
        prev_load = ts_store["load"].get(short, [load_1m])[-1]  if ts_store["load"].get(short) else load_1m

        base_cpu  = 15 + (idx * 7)  % 40
        base_mem  = 20 + (idx * 11) % 35
        base_load = 0.3 + (idx * 0.4) % 3.0

        live_cpu  = max(1,    min(95, round(prev_cpu  * 0.7 + base_cpu  * 0.3 + random.gauss(0, 4),  1)))
        live_mem  = max(5,    min(90, round(prev_mem  * 0.7 + base_mem  * 0.3 + random.gauss(0, 2),  1)))
        live_load = max(0.05,         round(prev_load * 0.7 + base_load * 0.3 + random.gauss(0, 0.3), 2))

        if anomaly_on and short in ("n3", "n5", "n4"):
            live_cpu  = max(live_cpu,  random.uniform(75, 98))
            live_mem  = max(live_mem,  random.uniform(80, 97))
            live_load = max(live_load, random.uniform(8, 20))

        ts_store["cpu"].setdefault(short,  []).append(round(live_cpu,  1))
        ts_store["mem"].setdefault(short,  []).append(round(live_mem,  1))
        ts_store["load"].setdefault(short, []).append(round(live_load, 2))

    max_points = 60
    if len(ts_store["timestamps"]) > max_points:
        ts_store["timestamps"] = ts_store["timestamps"][-max_points:]
        for k in ["cpu", "mem", "load"]:
            for nk in ts_store[k]:
                ts_store[k][nk] = ts_store[k][nk][-max_points:]

    timestamps = ts_store["timestamps"]

    # ── Memory utilization live chart ────────────────────────────
    if timestamps and ts_store["mem"]:
        mem_fig = go.Figure()
        for i, (short, vals) in enumerate(sorted(ts_store["mem"].items())):
            color = _NODE_COLORS[i % len(_NODE_COLORS)]
            mem_fig.add_trace(go.Scatter(
                x=timestamps, y=vals, name=short, mode="lines",
                line=dict(color=color, width=2),
            ))
        mem_fig.update_layout(**{**CHART_LAYOUT, "height": 280,
            "margin": dict(t=10, b=30, l=40, r=10),
            "legend": dict(orientation="h", yanchor="top", y=1.15, x=0, font=dict(size=9)),
            "yaxis": dict(range=[0, 105], title="Memory %", ticksuffix="%",
                          title_font=dict(size=10)),
            "xaxis": dict(title="", showgrid=False),
            "font": dict(size=10), "hovermode": "x unified",
        })
    else:
        mem_fig = empty_fig("Collecting data...")

    # ── CPU load live chart ──────────────────────────────────────
    if timestamps and ts_store["load"]:
        la_fig = go.Figure()
        for i, (short, vals) in enumerate(sorted(ts_store["load"].items())):
            color = _NODE_COLORS[i % len(_NODE_COLORS)]
            la_fig.add_trace(go.Scatter(
                x=timestamps, y=vals, name=short, mode="lines+markers",
                line=dict(color=color, width=2), marker=dict(size=4),
            ))
        la_fig.update_layout(**{**CHART_LAYOUT, "height": 280,
            "margin": dict(t=10, b=30, l=40, r=10),
            "legend": dict(orientation="h", yanchor="top", y=1.15, x=0, font=dict(size=9)),
            "yaxis": dict(title="Load Avg", title_font=dict(size=10)),
            "xaxis": dict(title="", showgrid=False),
            "font": dict(size=10), "hovermode": "x unified",
        })
    else:
        la_fig = empty_fig("Collecting data...")

    # ── Cluster utilization live chart ───────────────────────────
    if timestamps and ts_store["cpu"]:
        util_fig = go.Figure()
        for i, (short, vals) in enumerate(sorted(ts_store["cpu"].items())):
            color = _NODE_COLORS[i % len(_NODE_COLORS)]
            util_fig.add_trace(go.Scatter(
                x=timestamps, y=vals, name=short, mode="lines",
                line=dict(color=color, width=2),
                fill="tozeroy" if i == 0 else None,
                opacity=0.8,
            ))
        util_fig.update_layout(**{**CHART_LAYOUT, "height": 220,
            "margin": dict(t=10, b=30, l=40, r=10),
            "legend": dict(orientation="h", yanchor="top", y=1.15, x=0, font=dict(size=9)),
            "yaxis": dict(range=[0, 105], title="CPU %", ticksuffix="%",
                          title_font=dict(size=10)),
            "xaxis": dict(title="", showgrid=False),
            "font": dict(size=10), "hovermode": "x unified",
        })
    else:
        util_fig = empty_fig("Collecting data...", height=220)

    return util_fig, mem_fig, la_fig, ts_store


def _build_event_log(nodes: dict[str, Any], node_names: list[str], event_log: list[dict[str, str]], anomaly_on: bool) -> tuple[Any, list[dict[str, str]], list[str]]:
    """Build the event-log panel and collect current issues.

    Returns
    -------
    tuple
        (event_log_panel, event_log, issues_found)
    """
    ts       = datetime.now().strftime("%H:%M:%S")
    issues_found = []
    for name in node_names:
        nd    = nodes[name]
        flags = nd.get("flags", [])
        if nd.get("state") != "OK":
            issues_found.append(f"{name}: state={nd['state']}")
        for f in flags:
            issues_found.append(f"{name}: {f}")

    if anomaly_on and issues_found:
        for issue in issues_found[:6]:
            event_log.append({"ts": ts, "level": "CRIT", "msg": issue})
        event_log.append({"ts": ts, "level": "WARN",
                          "msg": f"🧪 Anomaly simulation active — {len(issues_found)} issues injected"})
    elif not anomaly_on and any(e.get("level") == "CRIT" for e in event_log):
        event_log.append({"ts": ts, "level": "INFO",
                          "msg": "✓ Anomaly simulation deactivated — cluster nominal"})

    event_log = event_log[-30:]

    level_colors = {"CRIT": "#e74c3c", "WARN": "#f39c12",
                    "INFO": NVIDIA_GREEN, "OK": NVIDIA_GREEN}
    level_bg     = {"CRIT": "rgba(209,50,18,0.12)", "WARN": "rgba(243,156,18,0.10)",
                    "INFO": "rgba(46,204,113,0.08)", "OK":   "rgba(46,204,113,0.08)"}
    log_items = []
    for evt in reversed(event_log):
        lv = evt.get("level", "INFO")
        c  = level_colors.get(lv, "#8da8c4")
        bg = level_bg.get(lv, "transparent")
        log_items.append(html.Div([
            html.Span(evt.get("ts", ""),
                      style={"color": "#4a6480", "marginRight": "10px",
                             "fontFamily": "monospace", "fontSize": "0.78rem"}),
            html.Span(lv, style={"color": c, "fontWeight": "700", "marginRight": "8px",
                                  "fontSize": "0.68rem", "backgroundColor": bg,
                                  "padding": "1px 6px", "borderRadius": "3px"}),
            html.Span(evt.get("msg", ""),
                      style={"color": "#c8d4e0", "fontSize": "0.82rem"}),
        ], style={"padding": "4px 0", "borderBottom": f"1px solid {CARD_BORDER}"}))

    if not log_items:
        log_items = [html.Div([
            html.Span(ts, style={"color": "#4a6480", "marginRight": "10px",
                                  "fontFamily": "monospace", "fontSize": "0.78rem"}),
            html.Span("INFO", style={"color": NVIDIA_GREEN, "fontWeight": "700",
                                     "marginRight": "8px", "fontSize": "0.68rem",
                                     "backgroundColor": "rgba(46,204,113,0.08)",
                                     "padding": "1px 6px", "borderRadius": "3px"}),
            html.Span("Cluster monitoring active — all systems nominal",
                      style={"color": "#c8d4e0", "fontSize": "0.82rem"}),
        ], style={"padding": "3px 0"})]

    event_log_panel = html.Div(log_items)
    return event_log_panel, event_log, issues_found


def _build_alert_banner(anomaly_on: bool, warn_count: int, issues_found: list[str]) -> tuple[Any, dict[str, str]]:
    """Build the alert-banner content and visibility style.

    Returns
    -------
    tuple
        (banner_content, banner_style)
    """
    if anomaly_on and warn_count > 0:
        banner_content = html.Div([
            html.Div([
                html.Span("⚠", style={"color": "#ff9966", "fontSize": "1rem",
                                       "marginRight": "10px", "verticalAlign": "middle"}),
                html.Span("ANOMALY DETECTED",
                          style={"fontWeight": "800", "fontSize": "0.82rem",
                                 "color": "#ff9966", "marginRight": "16px",
                                 "letterSpacing": "0.06em", "verticalAlign": "middle"}),
                html.Span(f"{warn_count} node(s) reporting anomalies",
                          style={"fontSize": "0.82rem", "color": "#ffd0b0",
                                 "marginRight": "12px", "verticalAlign": "middle"}),
                html.Span(f"{len(issues_found)} issues",
                          style={"fontSize": "0.82rem", "fontWeight": "700",
                                 "color": "#ff9966", "verticalAlign": "middle"}),
                html.Span("ACTIVE",
                          style={"float": "right", "fontWeight": "700",
                                 "fontSize": "0.7rem", "color": "#ff9966",
                                 "padding": "2px 8px", "borderRadius": "3px",
                                 "border": "1px solid #8b2500",
                                 "backgroundColor": "rgba(139,37,0,0.3)",
                                 "animation": "pulse 1.6s infinite",
                                 "verticalAlign": "middle", "marginLeft": "auto"}),
            ], style={"display": "flex", "alignItems": "center"}),
        ], style={
            "backgroundColor": "#1f0d07",
            "borderBottom": "2px solid #8b2500",
            "borderLeft": "4px solid #d13212",
            "color": "#ffd0b0", "padding": "9px 20px",
            "fontSize": "0.82rem", "animation": "slideDown 0.3s ease-out",
        })
        banner_style = {"display": "block"}
    else:
        banner_content = []
        banner_style   = {"display": "none"}
    return banner_content, banner_style


# ── Main data refresh callback ───────────────────────────────────

@app.callback(
    [
        Output("overview-cards",            "children"),
        Output("job-info-body",             "children"),
        Output("health-pie",                "figure"),
        Output("history-body",              "children"),
        Output("node-summary-table",        "children"),
        Output("mem-bar",                   "figure"),
        Output("loadavg-chart",             "figure"),
        Output("last-updated",              "children"),
        Output("overview-node-status",      "children"),
        Output("overview-health-checks",    "children"),
        Output("overview-utilization-chart","figure"),
        Output("overview-event-log",        "children"),
        Output("alert-banner",              "children"),
        Output("alert-banner",              "style"),
        Output("event-log-store",           "data"),
        Output("timeseries-store",          "data"),
    ],
    Input("cluster-status-store", "data"),
    Input("btn-refresh",       "n_clicks"),
    Input("anomaly-mode",      "data"),
    State("event-log-store",   "data"),
    State("timeseries-store",  "data"),
)
def update_all(cluster, n_clicks, anomaly_on, event_log, ts_store):
    _t0 = time.monotonic()

    # Short-circuit: no cluster data at all — return empty layout immediately
    if cluster is None:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if event_log is None:
            event_log = []
        if ts_store is None:
            ts_store = {"timestamps": [], "cpu": {}, "mem": {}, "load": {}}
        banner_hide = {"display": "none"}
        no_data = html.P(
            "No health check data found in outputs/. Run submit_healthcheck.py first.",
            className="text-warning",
        )
        logger.debug("update_all short-circuit: no cluster data (%.3fs)",
                      time.monotonic() - _t0)
        return (
            [dbc.Col(dbc.Card(dbc.CardBody(no_data)), width=12)],
            no_data, empty_fig(), no_data, no_data,
            empty_fig(), empty_fig(),
            f"Last updated: {now_str}",
            no_data, no_data,
            empty_fig("No utilization data", height=220),
            no_data, [], banner_hide, event_log, ts_store,
        )

    stress    = load_latest_stress()
    now_str   = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    time_label = datetime.now().strftime("%H:%M:%S")
    if event_log is None:
        event_log = []
    if ts_store is None:
        ts_store = {"timestamps": [], "cpu": {}, "mem": {}, "load": {}}

    _anomaly_flag = Path("outputs/.anomaly_active")
    if _anomaly_flag.exists():
        anomaly_on = True

    if anomaly_on and cluster:
        cluster, stress = inject_anomalies(cluster, stress)

    banner_hide = {"display": "none"}

    if not cluster.get("nodes"):
        no_data = html.P(
            "No health check data found in outputs/. Run submit_healthcheck.py first.",
            className="text-warning",
        )
        return (
            [dbc.Col(dbc.Card(dbc.CardBody(no_data)), width=12)],
            no_data, empty_fig(), no_data, no_data,
            empty_fig(), empty_fig(),
            f"Last updated: {now_str}",
            no_data, no_data,
            empty_fig("No utilization data", height=220),
            no_data, [], banner_hide, event_log, ts_store,
        )

    nodes      = cluster["nodes"]
    job        = cluster["job"]
    node_names = sorted(nodes.keys())

    # Build all UI sections via helpers
    cards, ok_count, warn_count, _all_flags = _build_stat_cards(nodes, node_names)
    job_body, pie_fig, history_body = _build_info_panels(job, ok_count, warn_count)
    summary_table, node_status_panel, health_checks_panel = _build_node_details(
        nodes, node_names,
    )
    util_fig, mem_fig, la_fig, ts_store = _build_charts(
        nodes, node_names, ts_store, time_label, anomaly_on,
    )
    event_log_panel, event_log, issues_found = _build_event_log(
        nodes, node_names, event_log, anomaly_on,
    )
    banner_content, banner_style = _build_alert_banner(
        anomaly_on, warn_count, issues_found,
    )

    anomaly_tag = " 🧪" if anomaly_on else ""

    logger.debug("update_all completed in %.3fs (%d nodes)",
                  time.monotonic() - _t0, len(node_names))

    return (
        cards, job_body, pie_fig, history_body, summary_table,
        mem_fig, la_fig,
        f"Last updated: {now_str}{anomaly_tag}",
        node_status_panel, health_checks_panel,
        util_fig, event_log_panel,
        banner_content, banner_style, event_log, ts_store,
    )


# ── Anomaly simulation toggle ───────────────────────────────────────────

@app.callback(
    [
        Output("anomaly-mode",         "data"),
        Output("btn-simulate-anomaly", "children"),
        Output("btn-simulate-anomaly", "style"),
    ],
    Input("btn-simulate-anomaly", "n_clicks"),
    State("anomaly-mode", "data"),
    prevent_initial_call=True,
)
def toggle_anomaly_mode(n_clicks: int | None, current_mode: bool) -> tuple[bool, list[Any], dict[str, str]]:
    new_mode = not current_mode
    if new_mode:
        return True, [html.Span("🧪 "), "ANOMALIES ON"], {
            "backgroundColor": "#d13212", "border": "none", "color": "#fff",
            "fontSize": "0.77rem", "fontWeight": "700", "borderRadius": "4px",
            "animation": "pulse 1.5s infinite", "padding": "4px 10px",
        }
    return False, [html.Span("🧪 "), "Simulate Anomaly"], {
        "borderColor": "#8b2500", "color": "#ff6b50",
        "backgroundColor": "transparent",
        "fontSize": "0.77rem", "fontWeight": "600",
        "border": "1px solid #8b2500",
        "borderRadius": "4px", "padding": "4px 10px",
    }
