"""
Callbacks for the InfiniBand Network tab (perftest submission and results display).
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime
from typing import Any

import dash
import plotly.graph_objs as go
from dash import Input, Output, State, html

import state
from app import app
from components.ui_helpers import empty_fig, skeleton_fig, skeleton_loading
from config import CARD_BORDER, CHART_LAYOUT, NVIDIA_GREEN
from data import load_latest_ib_validation, load_latest_perftest
from settings import short_node_name

_logger = logging.getLogger(__name__)

_VAL_COLORS = {"pass": "#2ecc71", "warn": "#f39c12", "fail": "#e74c3c", "skip": "#4a6480"}
_VAL_ICONS  = {"pass": "✓", "warn": "⚠", "fail": "✗", "skip": "–"}


def _badge(status: str, label: str) -> html.Span:
    """Compact inline badge for a single check."""
    color = _VAL_COLORS.get(status, "#4a6480")
    icon  = _VAL_ICONS.get(status, "–")
    return html.Span(
        f"{icon} {label}",
        title=label,
        style={
            "display": "inline-block",
            "backgroundColor": f"rgba({','.join(str(int(color.lstrip('#')[i:i+2], 16)) for i in (0,2,4))},0.15)",
            "border": f"1px solid {color}",
            "color": color,
            "borderRadius": "3px",
            "padding": "1px 7px",
            "fontSize": "0.73rem",
            "fontWeight": "600",
            "marginRight": "4px",
            "marginBottom": "3px",
            "whiteSpace": "nowrap",
        }
    )


def _node_block(nr: dict[str, Any]) -> html.Div:
    """Render one node row: header line + badge row + per-check messages."""
    overall       = nr.get("overall", "skip")
    overall_color = _VAL_COLORS.get(overall, "#4a6480")
    overall_icon  = _VAL_ICONS.get(overall, "–")
    node_name     = nr.get("node", "?")
    mgmt_addr     = nr.get("addr", "")
    ib_ip         = nr.get("ib_ip", "") or "—"
    checks        = nr.get("checks", [])

    badges = [_badge(c["status"], c["label"][:14]) for c in checks]

    detail_rows = []
    for c in checks:
        st    = c.get("status", "skip")
        color = _VAL_COLORS.get(st, "#4a6480")
        icon  = _VAL_ICONS.get(st, "–")
        if st in ("warn", "fail"):
            detail_rows.append(html.Div(
                f"  {icon} {c['label']}: {c['message']}",
                style={"fontSize": "0.75rem", "color": color,
                       "fontFamily": "monospace", "paddingLeft": "12px",
                       "marginTop": "2px", "whiteSpace": "pre-wrap"}
            ))

    return html.Div([
        html.Div([
            html.Span(f"{overall_icon} ",
                      style={"color": overall_color, "fontWeight": "bold",
                             "fontSize": "1rem", "marginRight": "6px"}),
            html.Span(node_name,
                      style={"fontWeight": "700", "color": "#c8d4e0",
                             "fontSize": "0.85rem", "marginRight": "12px"}),
            html.Span(f"mgmt: {mgmt_addr}",
                      style={"color": "#4a6480", "fontSize": "0.75rem",
                             "marginRight": "10px"}),
            html.Span("IB IP: ",
                      style={"color": "#4a6480", "fontSize": "0.75rem"}),
            html.Span(ib_ip,
                      style={"color": "#9b59b6", "fontSize": "0.78rem",
                             "fontWeight": "600", "fontFamily": "monospace"}),
        ], style={"display": "flex", "alignItems": "center",
                  "flexWrap": "wrap", "marginBottom": "5px"}),
        html.Div(badges, style={"marginBottom": "4px"}),
        html.Div(detail_rows),
    ], style={
        "padding": "10px 14px",
        "borderLeft": f"3px solid {overall_color}",
        "backgroundColor": "#111d2b",
        "borderRadius": "0 4px 4px 0",
        "marginBottom": "8px",
    })


def _render_validation_results(results: dict[str, Any]) -> html.Div:
    """Build the per-node validation results panel from run_all_nodes() output."""
    # Handle both new multi-node format and old single-host format
    if "nodes" in results:
        nodes     = results["nodes"]
        overall   = results.get("overall", "skip")
        ts        = results.get("timestamp", "")
        head      = results.get("head", "")
    else:
        # Legacy single-host format — wrap it
        nodes   = [{
            "node": results.get("host", "host"),
            "addr": results.get("host", ""),
            "ib_ip": "",
            "overall": results.get("overall", "skip"),
            "checks": results.get("checks", []),
        }]
        overall = results.get("overall", "skip")
        ts      = results.get("timestamp", "")
        head    = results.get("host", "")

    overall_color = _VAL_COLORS.get(overall, "#4a6480")
    overall_icon  = _VAL_ICONS.get(overall, "–")
    summary_label = {"pass": "All checks passed", "warn": "Passed with warnings",
                     "fail": "One or more checks FAILED", "skip": "Checks skipped"}
    n_pass = sum(1 for n in nodes if n.get("overall") == "pass")
    n_warn = sum(1 for n in nodes if n.get("overall") == "warn")
    n_fail = sum(1 for n in nodes if n.get("overall") == "fail")
    stat_str = f"{len(nodes)} node(s)  ✓ {n_pass} pass  ⚠ {n_warn} warn  ✗ {n_fail} fail"

    return html.Div([
        html.Div([
            html.Span(f"{overall_icon} ",
                      style={"color": overall_color, "fontWeight": "bold",
                             "fontSize": "1.1rem"}),
            html.Span(summary_label.get(overall, overall),
                      style={"color": overall_color, "fontWeight": "700",
                             "fontSize": "0.88rem", "marginRight": "16px"}),
            html.Span(stat_str,
                      style={"color": "#6a8aaa", "fontSize": "0.78rem",
                             "marginRight": "12px"}),
            html.Span(f"{ts[:19].replace('T', ' ')} UTC  ·  via {head}",
                      style={"color": "#4a6480", "fontSize": "0.74rem"}),
        ], style={"marginBottom": "10px", "display": "flex",
                  "alignItems": "center", "flexWrap": "wrap"}),
        html.Div([_node_block(n) for n in nodes]),
    ])


# ── Submit perftest ──────────────────────────────────────────────

@app.callback(
    [
        Output("perftest-submit-status", "children"),
        Output("perftest-poll-interval", "disabled"),
    ],
    Input("btn-submit-perftest", "n_clicks"),
    prevent_initial_call=True,
)
def submit_perftest_job(n_clicks: int | None) -> tuple[Any, bool]:
    with state.perftest_lock:
        if state.perftest_state["status"] in ("submitting", "running"):
            jid = state.perftest_state.get("job_id") or ""
            return html.Span(f"Job {jid} already in progress…",
                             className="loading-status"), False

    def _run_perftest():
        with state.perftest_lock:
            state.perftest_state.update({"status": "running",
                                         "job_id": None, "error": None})
        try:
            from submit_perftest import submit_perftest as _submit
            result       = _submit(duration=5, msg_size=65536)
            result_status = result.get("status", "")
            if result_status in ("no_active_ib", "no_valid_ips"):
                with state.perftest_lock:
                    state.perftest_state.update({
                        "status":  "done",
                        "job_id":  result.get("job_id"),
                        "error":   None,
                        "warning": result.get("error", ""),
                    })
            else:
                with state.perftest_lock:
                    state.perftest_state.update({
                        "status": "done",
                        "job_id": result.get("job_id"),
                        "error":  None,
                    })
        except Exception as e:
            with state.perftest_lock:
                state.perftest_state.update({"status": "error",
                                             "job_id": None, "error": str(e)})

    threading.Thread(target=_run_perftest, daemon=True).start()
    return html.Span(
        "Running IB perftest via ClusterShell (direct SSH, no SLURM)…",
        className="loading-status",
    ), False


# ── Poll perftest status ─────────────────────────────────────────

@app.callback(
    Output("perftest-submit-status", "children", allow_duplicate=True),
    Output("perftest-poll-interval", "disabled", allow_duplicate=True),
    Input("perftest-poll-interval", "n_intervals"),
    prevent_initial_call=True,
)
def poll_perftest_status(n: int | None) -> tuple[Any, bool]:
    with state.perftest_lock:
        st = state.perftest_state.copy()
    if st["status"] == "submitting":
        return html.Span("Submitting job to SLURM…", className="loading-status"), False
    elif st["status"] == "running":
        return html.Span(f"Job {st['job_id']} running…", className="loading-status"), False
    elif st["status"] == "done":
        warning = st.get("warning", "")
        if warning:
            return html.Span(f"⚠ {warning}", style={"color": "#f39c12"}), True
        return html.Span(f"✓ Perftest complete (Job {st['job_id']})",
                         style={"color": NVIDIA_GREEN}), True
    elif st["status"] == "error":
        return html.Span(f"✗ Error: {st['error']}", style={"color": "#e74c3c"}), True
    return "", True


# ── Perftest results display ─────────────────────────────────────

@app.callback(
    [
        Output("perftest-node-discovery",  "children"),
        Output("perftest-write-bw-chart",  "figure"),
        Output("perftest-read-bw-chart",   "figure"),
        Output("perftest-heatmap",         "figure"),
        Output("perftest-results-body",    "children"),
        Output("network-last-updated",     "children"),
    ],
    Input("auto-refresh", "n_intervals"),
    State("active-tab", "data"),
)
def update_perftest_panels(n_intervals: int | None, active_tab: str | None) -> tuple[Any, go.Figure, go.Figure, go.Figure, Any, str]:
    with state.perftest_lock:
        st = state.perftest_state.copy()
    # Skip when tab is hidden (unless a job is running)
    if active_tab != "benchmarks" and st["status"] not in ("submitting", "running"):
        raise dash.exceptions.PreventUpdate
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    timestamp_str = f"Last updated: {now_str}"

    if st["status"] in ("submitting", "running"):
        msg  = st.get("error") or "Running IB perftest across nodes..."
        if st["status"] == "submitting":
            msg = "Submitting IB perftest job to SLURM..."
        skel = skeleton_loading(msg, bar_color="purple", num_lines=3)
        return skel, skeleton_fig(280), skeleton_fig(280), skeleton_fig(300), skel, timestamp_str

    try:
        perftest = load_latest_perftest()
    except Exception:
        _logger.exception("Failed to load perftest data")
        perftest = None
    no_data  = html.Div([
        html.Span("No perftest data available. ",
                  style={"color": "#c8d4e0", "fontSize": "0.85rem"}),
        html.Span("Click 'Run IB Perftest' to discover nodes and run bandwidth tests.",
                  style={"color": "#4a6480", "fontSize": "0.82rem"}),
    ], style={"padding": "16px 8px"})

    if not perftest or perftest.get("status") == "reset":
        return (no_data, empty_fig("No Data", 280), empty_fig("No Data", 280),
                empty_fig("No Data", 300), no_data, timestamp_str)

    # ── Node discovery panel ─────────────────────────────────────
    active_list     = perftest.get("active_list", [])
    discovery_items = []
    for disc in perftest.get("node_discovery", []):
        discovery_items.append(
            html.Div(disc, style={"fontFamily": "monospace", "fontSize": "0.8rem"}))
    if not discovery_items:
        for node in active_list:
            discovery_items.append(html.Span(
                short_node_name(node),
                style={"display": "inline-block", "padding": "4px 10px", "margin": "2px",
                       "backgroundColor": "rgba(107,63,160,0.15)", "borderRadius": "4px",
                       "border": "1px solid #6a3fa0",
                       "color": "#b07ee8", "fontWeight": "600", "fontSize": "0.85rem"},
            ))

    # ── Handle diagnostic results ────────────────────────────────
    perftest_status = perftest.get("status", "")
    if perftest_status in ("no_active_ib", "no_valid_ips"):
        error_msg   = perftest.get("error", "No IB-active nodes found.")
        node_details = perftest.get("node_details", [])
        detail_items = []
        for nd in node_details:
            ib_state = nd.get("ib_state", "Unknown")
            color    = NVIDIA_GREEN if ib_state == "Active" else "#e74c3c"
            icon     = "✓" if ib_state == "Active" else "✗"
            detail_items.append(html.Div([
                html.Span(f"{icon} ", style={"color": color, "fontWeight": "bold"}),
                html.Span(nd.get("node", ""),
                          style={"fontWeight": "600", "marginRight": "8px"}),
                html.Span(f"IB: {ib_state}", style={"color": color}),
            ], style={"fontFamily": "monospace", "fontSize": "0.8rem", "padding": "2px 0"}))

        warn_panel = html.Div([
            html.Div([
                html.Span("⚠ ", style={"color": "#f39c12", "fontSize": "1.1rem"}),
                html.Span(error_msg, style={"color": "#f39c12", "fontWeight": "600"}),
            ], style={"marginBottom": "8px"}),
            html.Div(discovery_items) if discovery_items else html.Div(detail_items),
            html.P(f"Timestamp: {perftest.get('timestamp', 'N/A')}",
                   style={"color": "#4a6480", "fontSize": "0.75rem", "marginTop": "8px"}),
        ])
        return (warn_panel, empty_fig("IB Down", 280), empty_fig("IB Down", 280),
                empty_fig("IB Down", 300), warn_panel, timestamp_str)

    discovery_panel = html.Div([
        html.Div([
            html.Span(f"Active IB Nodes: {perftest.get('active_ib_nodes', 0)}",
                      style={"color": NVIDIA_GREEN, "fontWeight": "600"}),
            html.Span(f"  |  Device: {perftest.get('ib_dev', 'N/A')}"
                      f"  |  Msg Size: {perftest.get('msg_size', 'N/A')} B",
                      style={"color": "#4a6480", "marginLeft": "12px"}),
        ], style={"marginBottom": "8px"}),
        html.Div(discovery_items),
    ])

    pairs = perftest.get("pairs", [])
    if not pairs:
        return (discovery_panel,
                empty_fig("No pair data", 280), empty_fig("No pair data", 280),
                empty_fig("No pair data", 300), no_data, timestamp_str)

    # ── Bandwidth bar charts ─────────────────────────────────────
    pair_labels, write_bws, read_bws = [], [], []
    write_statuses, read_statuses    = [], []
    for p in pairs:
        srv   = short_node_name(p["server"])
        cli   = short_node_name(p["client"])
        pair_labels.append(f"{srv}↔{cli}")
        wb = p.get("ib_write_bw", {})
        rb = p.get("ib_read_bw",  {})
        write_bws.append(wb.get("bandwidth_gbps") or 0)
        read_bws.append( rb.get("bandwidth_gbps") or 0)
        write_statuses.append(wb.get("status", "ok"))
        read_statuses.append( rb.get("status", "ok"))

    write_colors = [NVIDIA_GREEN if s == "ok" else "#e74c3c" for s in write_statuses]
    write_fig = go.Figure(go.Bar(
        x=pair_labels, y=write_bws, marker_color=write_colors,
        text=[f"{b:.1f}" for b in write_bws], textposition="outside",
    ))
    write_fig.update_layout(**{**CHART_LAYOUT, "height": 280,
        "margin": dict(t=10, b=40, l=40, r=10),
        "yaxis": dict(title="Gb/s"), "font": dict(size=10),
    })

    read_colors = ["#3498db" if s == "ok" else "#e74c3c" for s in read_statuses]
    read_fig = go.Figure(go.Bar(
        x=pair_labels, y=read_bws, marker_color=read_colors,
        text=[f"{b:.1f}" for b in read_bws], textposition="outside",
    ))
    read_fig.update_layout(**{**CHART_LAYOUT, "height": 280,
        "margin": dict(t=10, b=40, l=40, r=10),
        "yaxis": dict(title="Gb/s"), "font": dict(size=10),
    })

    # ── Heatmap ──────────────────────────────────────────────────
    all_nodes = sorted(set(
        [short_node_name(p["server"]) for p in pairs] +
        [short_node_name(p["client"]) for p in pairs]
    ))
    n        = len(all_nodes)
    bw_matrix = [[0.0] * n for _ in range(n)]
    node_idx  = {name: i for i, name in enumerate(all_nodes)}
    for p in pairs:
        srv = short_node_name(p["server"])
        cli = short_node_name(p["client"])
        wb  = p.get("ib_write_bw", {}).get("bandwidth_gbps") or 0
        i, j = node_idx[srv], node_idx[cli]
        bw_matrix[i][j] = wb
        bw_matrix[j][i] = wb

    heatmap_fig = go.Figure(go.Heatmap(
        z=bw_matrix, x=all_nodes, y=all_nodes,
        colorscale=[[0, "#0f1b2d"], [0.5, "#6a3fa0"], [1, NVIDIA_GREEN]],
        text=[[f"{v:.1f}" for v in row] for row in bw_matrix],
        texttemplate="%{text}",
        colorbar=dict(title="Gb/s"),
    ))
    heatmap_fig.update_layout(**{**CHART_LAYOUT, "height": 300,
        "margin": dict(t=10, b=40, l=60, r=10),
    })

    # ── Results summary table ────────────────────────────────────
    table_rows = []
    for p in pairs:
        srv      = short_node_name(p["server"])
        cli      = short_node_name(p["client"])
        wb       = p.get("ib_write_bw", {})
        rb       = p.get("ib_read_bw",  {})
        w_bw     = wb.get("bandwidth_gbps")
        r_bw     = rb.get("bandwidth_gbps")
        w_status = wb.get("status", "ok")
        r_status = rb.get("status", "ok")
        _th = {"color": "#6a8aaa", "padding": "8px 12px",
               "borderBottom": f"2px solid {CARD_BORDER}",
               "fontSize": "0.77rem", "textTransform": "uppercase",
               "letterSpacing": "0.05em", "backgroundColor": "#1d2f44"}
        table_rows.append(html.Tr([
            html.Td(f"{srv} ↔ {cli}",
                    style={"color": "#c8d4e0", "padding": "7px 12px",
                           "fontFamily": "monospace", "fontSize": "0.82rem"}),
            html.Td(f"{w_bw:.1f} Gb/s" if w_bw else "N/A",
                    style={"color": NVIDIA_GREEN if w_status == "ok" else "#e74c3c",
                           "padding": "6px 10px"}),
            html.Td(f"{r_bw:.1f} Gb/s" if r_bw else "N/A",
                    style={"color": "#3498db" if r_status == "ok" else "#e74c3c",
                           "padding": "6px 10px"}),
            html.Td("✓" if w_status == "ok" and r_status == "ok" else "✗",
                    style={"color": NVIDIA_GREEN if (w_status == "ok" and r_status == "ok")
                           else "#e74c3c", "fontWeight": "bold", "padding": "6px 10px"}),
        ]))

    _th = {"color": "#6a8aaa", "padding": "8px 12px",
           "borderBottom": f"2px solid {CARD_BORDER}",
           "fontSize": "0.77rem", "textTransform": "uppercase",
           "letterSpacing": "0.05em", "backgroundColor": "#1d2f44"}
    summary_table = html.Table([
        html.Thead(html.Tr([
            html.Th("Pair",     style=_th),
            html.Th("Write BW", style=_th),
            html.Th("Read BW",  style=_th),
            html.Th("Status",   style=_th),
        ])),
        html.Tbody(table_rows),
    ], style={"width": "100%", "borderCollapse": "collapse"})

    ts     = perftest.get("timestamp", "")
    job_id = perftest.get("job_id",    "")
    summary_panel = html.Div([
        html.Div(f"Job #{job_id} — {ts}",
                 style={"color": "#4a6480", "fontSize": "0.8rem", "marginBottom": "8px"}),
        summary_table,
    ])

    return discovery_panel, write_fig, read_fig, heatmap_fig, summary_panel, timestamp_str


# ── IB Fabric Validation — trigger ───────────────────────────────

@app.callback(
    Output("ib-validation-status",       "children"),
    Output("ib-validation-poll-interval","disabled"),
    Input("btn-run-ib-validation",       "n_clicks"),
    prevent_initial_call=True,
)
def start_ib_validation(n_clicks: int | None) -> tuple[Any, bool]:
    with state.ib_validation_lock:
        if state.ib_validation_state["status"] == "running":
            return html.Span("Validation already in progress…",
                             className="loading-status"), False

        state.ib_validation_state.update(
            {"status": "running", "results": None, "error": None}
        )

    def _run():
        try:
            import json
            from pathlib import Path

            from validate_ib_fabric import run_all_nodes
            results = run_all_nodes()
            try:
                out = Path("outputs/latest_ib_validation.json")
                out.parent.mkdir(exist_ok=True)
                out.write_text(json.dumps(results, indent=2))
            except Exception:
                _logger.warning("Failed to save IB validation results to %s",
                                "outputs/latest_ib_validation.json", exc_info=True)
            with state.ib_validation_lock:
                state.ib_validation_state.update(
                    {"status": "done", "results": results, "error": None}
                )
        except Exception as exc:
            with state.ib_validation_lock:
                state.ib_validation_state.update(
                    {"status": "error", "results": None, "error": str(exc)}
                )

    threading.Thread(target=_run, daemon=True).start()
    return html.Span("Running IB fabric validation on all nodes…",
                     className="loading-status"), False


# ── IB Fabric Validation — poll status text ──────────────────────

@app.callback(
    Output("ib-validation-status",        "children", allow_duplicate=True),
    Output("ib-validation-poll-interval", "disabled", allow_duplicate=True),
    Input("ib-validation-poll-interval",  "n_intervals"),
    prevent_initial_call=True,
)
def poll_ib_validation_status(n: int | None) -> tuple[Any, bool]:
    with state.ib_validation_lock:
        st = state.ib_validation_state.copy()

    if st["status"] == "running":
        return html.Span("Running IB fabric validation checks…",
                         className="loading-status"), False
    if st["status"] == "done":
        overall = (st.get("results") or {}).get("overall", "skip")
        color   = _VAL_COLORS.get(overall, "#4a6480")
        label   = {"pass": "All checks passed ✓",
                   "warn": "Completed with warnings ⚠",
                   "fail": "One or more checks FAILED ✗"}.get(overall, "Complete")
        return html.Span(label, style={"color": color, "fontWeight": "600"}), True
    if st["status"] == "error":
        return html.Span(f"✗ Error: {st['error']}",
                         style={"color": "#e74c3c"}), True
    return "", True


# ── IB Fabric Validation — render results panel ──────────────────

@app.callback(
    Output("ib-validation-results", "children"),
    Input("auto-refresh",            "n_intervals"),
    Input("ib-validation-poll-interval", "n_intervals"),
    State("active-tab", "data"),
)
def update_ib_validation_panel(_r: int | None, _p: int | None, active_tab: str | None) -> Any:
    with state.ib_validation_lock:
        st = state.ib_validation_state.copy()
    # Skip when tab is hidden (unless a validation is running)
    if active_tab != "benchmarks" and st["status"] not in ("running",):
        raise dash.exceptions.PreventUpdate

    if st["status"] == "idle":
        # Auto-load last saved results from disk
        try:
            saved = load_latest_ib_validation()
        except Exception:
            _logger.exception("Failed to load IB validation data from disk")
            saved = None
        if saved:
            with state.ib_validation_lock:
                state.ib_validation_state.update(
                    {"status": "done", "results": saved, "error": None}
                )
            return _render_validation_results(saved)
        return html.Div(
            "Click '🔍 Validate IB Fabric (All Nodes)' to run pre-flight checks on every cluster node.",
            style={"color": "#4a6480", "fontSize": "0.82rem", "padding": "4px 0"},
        )

    if st["status"] == "running":
        return skeleton_loading(
            "Running validation checks (ibstat · rdma link · sminfo · IPoIB mode/MTU)…",
            bar_color="", num_lines=3, show_chart=False,
        )

    if st["status"] == "error":
        return html.Div([
            html.Span("✗ ", style={"color": "#e74c3c", "fontWeight": "bold"}),
            html.Span(f"Validation failed: {st['error']}",
                      style={"color": "#e74c3c", "fontSize": "0.82rem"}),
        ])

    results = st.get("results")
    if not results:
        return html.Div("No results available.",
                        style={"color": "#4a6480", "fontSize": "0.82rem"})

    return _render_validation_results(results)
