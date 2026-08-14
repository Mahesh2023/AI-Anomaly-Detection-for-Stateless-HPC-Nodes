"""
callbacks/node_compare.py — Node comparison callbacks.

Populates node dropdowns from cluster status, performs side-by-side
comparison of two nodes with info cards, radar chart, diff table,
and status badges.
"""
from __future__ import annotations

import logging
from typing import Any

import dash
import dash_bootstrap_components as dbc
import plotly.graph_objs as go
from dash import Input, Output, State, html

from app import app
from config import ACCENT, CARD_BG, CARD_BORDER, CHART_LAYOUT, NV_CARD_STYLE, NV_HEADER_STYLE
from data.cluster import get_full_cluster_status
from settings import short_node_name

logger = logging.getLogger(__name__)


# ── Helpers ──────────────────────────────────────────────────────


def _safe_float(val: Any, default: float = 0.0) -> float:
    """Convert to float, returning *default* on failure."""
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


def _extract_flat_fields(node_data: dict[str, Any]) -> dict[str, str]:
    """Flatten a node's nested data dict into a {label: value} ordered dict."""
    fields = {}

    # Basic info
    basic = node_data.get("basic", {})
    for k in ("node", "kernel", "os", "uptime", "loadavg", "slurmd_active", "scheduler_active"):
        fields[f"basic.{k}"] = str(basic.get(k, ""))

    # CPU
    cpu = node_data.get("cpu", {})
    for k in ("cpu_count", "model_name", "sockets", "cores_per_socket",
              "threads_per_core", "max_mhz", "l3_cache", "numa_nodes"):
        fields[f"cpu.{k}"] = str(cpu.get(k, ""))

    # Memory
    mem = node_data.get("memory", {})
    for k in ("total_gb", "free_gb", "available_gb", "used_pct"):
        fields[f"memory.{k}"] = str(mem.get(k, ""))

    # Network
    net = node_data.get("network", {})
    for k in ("ib_detected", "ib_state", "ib_fw_ver", "interfaces"):
        val = net.get(k, "")
        if isinstance(val, list):
            val = ", ".join(str(i) for i in val)
        fields[f"network.{k}"] = str(val)

    # Storage
    stor = node_data.get("storage", {})
    for k in ("total_disks", "filesystems", "total_capacity"):
        val = stor.get(k, "")
        if isinstance(val, list):
            val = "; ".join(str(i) for i in val)
        fields[f"storage.{k}"] = str(val)

    # Time sync
    ts = node_data.get("time_sync", {})
    for k in ("stratum", "system_time", "last_offset", "rms_offset", "leap_status"):
        fields[f"time_sync.{k}"] = str(ts.get(k, ""))

    return fields


def _extract_radar_metrics(node_data: dict[str, Any]) -> dict[str, float]:
    """Return dict of numeric metrics for the radar chart."""
    cpu = node_data.get("cpu", {})
    mem = node_data.get("memory", {})
    basic = node_data.get("basic", {})
    stor = node_data.get("storage", {})
    net = node_data.get("network", {})

    # Parse load average (first value)
    loadavg_str = basic.get("loadavg", "0")
    loadavg = _safe_float(loadavg_str.split()[0] if loadavg_str else "0")

    # IB status: 1 if active, 0 otherwise
    ib_state = net.get("ib_state", "")
    ib_score = 1.0 if "ACTIVE" in str(ib_state).upper() else 0.0

    return {
        "CPU Count":      _safe_float(cpu.get("cpu_count", 0)),
        "Memory (GB)":    _safe_float(mem.get("total_gb", 0)),
        "Load Avg":       loadavg,
        "Storage Used %": _safe_float(stor.get("used_pct", 0)),
        "IB Active":      ib_score,
    }


def _info_card(title: str, items: list[tuple[str, Any]], accent_color: str = ACCENT) -> Any:
    """Build a small info card with key-value pairs."""
    rows = []
    for label, value in items:
        rows.append(
            html.Div([
                html.Span(f"{label}: ",
                          style={"color": "#8da8c4", "fontWeight": "600",
                                 "fontSize": "0.8rem"}),
                html.Span(str(value),
                          style={"color": "#d1d9e2", "fontSize": "0.8rem"}),
            ], style={"marginBottom": "4px"})
        )
    return dbc.Card([
        dbc.CardHeader(title, style=NV_HEADER_STYLE),
        dbc.CardBody(rows, style={"padding": "10px"}),
    ], style={**NV_CARD_STYLE, "borderLeft": f"3px solid {accent_color}"})


def _build_node_cards(node_data: dict[str, Any], label: str, color: str) -> Any:
    """Build a column of info cards for one node."""
    cpu = node_data.get("cpu", {})
    mem = node_data.get("memory", {})
    net = node_data.get("network", {})
    stor = node_data.get("storage", {})
    tsync = node_data.get("time_sync", {})

    cards = [
        html.H6(label, style={"color": color, "fontWeight": "700",
                               "marginBottom": "10px"}),
        _info_card("CPU", [
            ("Model", cpu.get("model_name", "N/A")),
            ("CPUs", cpu.get("cpu_count", "N/A")),
            ("Sockets", cpu.get("sockets", "N/A")),
            ("Cores/Socket", cpu.get("cores_per_socket", "N/A")),
        ], accent_color=color),
        html.Br(),
        _info_card("Memory", [
            ("Total", f"{mem.get('total_gb', 'N/A')} GB"),
            ("Free", f"{mem.get('free_gb', 'N/A')} GB"),
            ("Available", f"{mem.get('available_gb', 'N/A')} GB"),
        ], accent_color=color),
        html.Br(),
        _info_card("Network", [
            ("IB Detected", net.get("ib_detected", "N/A")),
            ("IB State", net.get("ib_state", "N/A")),
            ("IB FW Ver", net.get("ib_fw_ver", "N/A")),
        ], accent_color=color),
        html.Br(),
        _info_card("Storage", [
            ("Total Disks", stor.get("total_disks", "N/A")),
            ("Capacity", stor.get("total_capacity", "N/A")),
        ], accent_color=color),
        html.Br(),
        _info_card("Time Sync", [
            ("Stratum", tsync.get("stratum", "N/A")),
            ("Last Offset", tsync.get("last_offset", "N/A")),
            ("Leap Status", tsync.get("leap_status", "N/A")),
        ], accent_color=color),
    ]
    return dbc.Col(cards, md=6)


def build_radar_figure(metrics_a: dict[str, float], metrics_b: dict[str, float], name_a: str, name_b: str) -> go.Figure:
    """Build a Scatterpolar radar chart comparing two nodes."""
    categories = list(metrics_a.keys())
    values_a = [metrics_a[k] for k in categories]
    values_b = [metrics_b[k] for k in categories]

    # Normalize to 0-100 scale for radar
    max_vals = [max(abs(a), abs(b), 1) for a, b in zip(values_a, values_b)]
    norm_a = [v / m * 100 for v, m in zip(values_a, max_vals)]
    norm_b = [v / m * 100 for v, m in zip(values_b, max_vals)]

    fig = go.Figure()
    fig.add_trace(go.Scatterpolar(
        r=norm_a + [norm_a[0]],
        theta=categories + [categories[0]],
        fill="toself",
        name=name_a,
        line=dict(color="#3498db"),
        fillcolor="rgba(52, 152, 219, 0.15)",
    ))
    fig.add_trace(go.Scatterpolar(
        r=norm_b + [norm_b[0]],
        theta=categories + [categories[0]],
        fill="toself",
        name=name_b,
        line=dict(color="#FF9900"),
        fillcolor="rgba(255, 153, 0, 0.15)",
    ))
    layout_base = dict(CHART_LAYOUT)
    layout_base.pop("xaxis", None)
    layout_base.pop("yaxis", None)
    layout_base.pop("legend", None)
    fig.update_layout(
        **layout_base,
        polar=dict(
            bgcolor="rgba(0,0,0,0)",
            radialaxis=dict(visible=True, range=[0, 110],
                            gridcolor="#1a2f44", tickfont=dict(size=9, color="#4a6480")),
            angularaxis=dict(gridcolor="#1a2f44",
                             tickfont=dict(size=10, color="#8da8c4")),
        ),
        height=400,
        showlegend=True,
        legend=dict(orientation="h", y=-0.15,
                    font=dict(color="#8da8c4", size=10)),
        margin=dict(t=30, b=60, l=60, r=60),
    )
    return fig


def build_diff_table(fields_a: dict[str, str], fields_b: dict[str, str], name_a: str, name_b: str) -> Any:
    """Build an HTML diff table highlighting mismatches."""
    rows = []
    all_keys = list(dict.fromkeys(list(fields_a.keys()) + list(fields_b.keys())))
    for key in all_keys:
        val_a = fields_a.get(key, "")
        val_b = fields_b.get(key, "")
        match = val_a == val_b
        row_color = "rgba(46,204,113,0.08)" if match else "rgba(231,76,60,0.12)"
        indicator = "\u2714" if match else "\u2716"
        indicator_color = "#2ecc71" if match else "#e74c3c"

        rows.append(html.Tr([
            html.Td(key, style={"color": "#8da8c4", "fontSize": "0.8rem"}),
            html.Td(val_a or "\u2014", style={"color": "#d1d9e2", "fontSize": "0.8rem"}),
            html.Td(val_b or "\u2014", style={"color": "#d1d9e2", "fontSize": "0.8rem"}),
            html.Td(indicator, style={"color": indicator_color, "textAlign": "center",
                                       "fontSize": "0.9rem"}),
        ], style={"backgroundColor": row_color}))

    return html.Div([
        dbc.Table([
            html.Thead(html.Tr([
                html.Th("Field"),
                html.Th(name_a),
                html.Th(name_b),
                html.Th("Match", style={"textAlign": "center"}),
            ])),
            html.Tbody(rows),
        ], bordered=True, color="dark", hover=True, responsive=True, size="sm"),
    ], style={"maxHeight": "500px", "overflowY": "auto"})


# ── Callbacks ────────────────────────────────────────────────────


@app.callback(
    [Output("compare-node-a", "options"),
     Output("compare-node-b", "options")],
    Input("active-tab", "data"),
    prevent_initial_call=True,
)
def populate_node_dropdowns(active_tab):
    """Populate node dropdowns when the Node Compare tab is activated."""
    if active_tab != "compare":
        raise dash.exceptions.PreventUpdate

    result = get_full_cluster_status()
    if not result or "nodes" not in result:
        return [], []

    nodes = sorted(result["nodes"].keys())
    options = [{"label": short_node_name(n), "value": n} for n in nodes]
    return options, options


@app.callback(
    [Output("node-compare-results", "children"),
     Output("node-compare-radar", "figure"),
     Output("node-compare-radar-card", "style"),
     Output("node-compare-diff-table", "children"),
     Output("node-compare-diff-card", "style"),
     Output("node-compare-badges", "children"),
     Output("node-compare-badges", "style")],
    Input("btn-node-compare", "n_clicks"),
    [State("compare-node-a", "value"),
     State("compare-node-b", "value")],
    prevent_initial_call=True,
)
def run_node_comparison(n_clicks, node_a, node_b):
    """Compare two nodes and build side-by-side results."""
    empty_fig = go.Figure()
    empty_fig.update_layout(**CHART_LAYOUT, height=400)
    hidden = {**NV_CARD_STYLE, "display": "none"}

    if not n_clicks or not node_a or not node_b:
        return (
            html.P("Please select both nodes.", className="text-warning text-center py-3"),
            empty_fig, hidden, "", hidden, "", {"display": "none"},
        )

    if node_a == node_b:
        return (
            html.P("Please select two different nodes for comparison.",
                   className="text-warning text-center py-3"),
            empty_fig, hidden, "", hidden, "", {"display": "none"},
        )

    result = get_full_cluster_status()
    if not result or "nodes" not in result:
        return (
            html.P("Cluster data unavailable.", className="text-danger text-center py-3"),
            empty_fig, hidden, "", hidden, "", {"display": "none"},
        )

    nodes = result["nodes"]
    data_a = nodes.get(node_a)
    data_b = nodes.get(node_b)

    if not data_a or not data_b:
        missing = []
        if not data_a:
            missing.append(node_a)
        if not data_b:
            missing.append(node_b)
        return (
            html.P(f"Data unavailable for: {', '.join(missing)}",
                   className="text-danger text-center py-3"),
            empty_fig, hidden, "", hidden, "", {"display": "none"},
        )

    name_a = short_node_name(node_a)
    name_b = short_node_name(node_b)

    # ── Side-by-side info cards ──────────────────────────────────
    cards_row = dbc.Row([
        _build_node_cards(data_a, f"\u25C9 {name_a}", "#3498db"),
        _build_node_cards(data_b, f"\u25C9 {name_b}", "#FF9900"),
    ], className="mb-3")

    # ── Radar chart ──────────────────────────────────────────────
    metrics_a = _extract_radar_metrics(data_a)
    metrics_b = _extract_radar_metrics(data_b)
    radar_fig = build_radar_figure(metrics_a, metrics_b, name_a, name_b)

    # ── Diff table ───────────────────────────────────────────────
    fields_a = _extract_flat_fields(data_a)
    fields_b = _extract_flat_fields(data_b)
    diff_table = build_diff_table(fields_a, fields_b, name_a, name_b)

    # ── Status badges ────────────────────────────────────────────
    def _badge_row(name, node_data, color):
        state = node_data.get("state", "OK")
        flags = node_data.get("flags", [])
        state_color = "success" if state == "OK" else "warning" if state == "WARN" else "danger"
        badges = [dbc.Badge(state, color=state_color, className="me-1")]
        for f in flags:
            badges.append(dbc.Badge(f, color="secondary", className="me-1"))
        if not flags:
            badges.append(dbc.Badge("No flags", color="success", className="me-1"))
        return html.Div([
            html.Span(f"{name}: ", style={"color": color, "fontWeight": "600",
                                           "fontSize": "0.85rem", "marginRight": "8px"}),
            html.Span(badges),
        ], style={"marginBottom": "6px"})

    badges_content = html.Div([
        html.H6("Status & Flags", style={"color": "#d1d9e2", "fontWeight": "700",
                                          "marginBottom": "10px"}),
        _badge_row(name_a, data_a, "#3498db"),
        _badge_row(name_b, data_b, "#FF9900"),
    ], style={"padding": "12px", "backgroundColor": CARD_BG,
              "border": f"1px solid {CARD_BORDER}", "borderRadius": "6px"})

    show_card = {**NV_CARD_STYLE, "display": "block"}

    return (
        cards_row,
        radar_fig,
        show_card,
        diff_table,
        show_card,
        badges_content,
        {"display": "block", "marginTop": "16px"},
    )
