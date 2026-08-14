"""
Callbacks for the BMC / Firmware Inventory tab.
"""
from __future__ import annotations

import logging
import threading
from typing import Any

logger = logging.getLogger(__name__)

import dash
import dash_bootstrap_components as dbc
from dash import Input, Output, State, html

import state
from app import app
from components.ui_helpers import skeleton_loading
from config import CARD_BORDER, NVIDIA_GREEN
from data import load_latest_bmc_inventory
from settings import short_node_name


def _run_bmc_collect_in_background() -> None:
    """Collect BMC inventory via Redfish in a background thread."""
    with state.bmc_lock:
        state.bmc_state.update({"status": "running",
                                 "message": "Fetching node mapping from omnia_core..."})
    try:
        from collect_bmc_inventory import collect_all
        with state.bmc_lock:
            state.bmc_state["message"] = "Querying iDRAC Redfish on all nodes..."
        result = collect_all(slurm_only=False, max_workers=4)
        with state.bmc_lock:
            ok    = result.get("reachable_nodes", 0)
            total = result.get("total_nodes",     0)
            state.bmc_state.update({
                "status":  "done",
                "message": f"Inventory complete: {ok}/{total} nodes reachable",
            })
    except Exception as e:
        with state.bmc_lock:
            state.bmc_state.update({"status": "error", "message": f"Error: {e}"})


# ── Submit collection ────────────────────────────────────────────

@app.callback(
    [
        Output("bmc-collect-status", "children"),
        Output("bmc-poll-interval",  "disabled"),
    ],
    Input("btn-collect-bmc", "n_clicks"),
    prevent_initial_call=True,
)
def submit_bmc_collect(n_clicks: int | None) -> tuple[Any, bool]:
    with state.bmc_lock:
        if state.bmc_state["status"] == "running":
            return html.Span("Collection already in progress…",
                             className="loading-status"), False
        state.bmc_state.update({"status": "running", "message": "Starting..."})
    threading.Thread(target=_run_bmc_collect_in_background, daemon=True).start()
    return html.Span("Collecting BMC inventory via Redfish…",
                     className="loading-status"), False


@app.callback(
    Output("bmc-collect-status", "children", allow_duplicate=True),
    Output("bmc-poll-interval",  "disabled", allow_duplicate=True),
    Input("bmc-poll-interval",   "n_intervals"),
    prevent_initial_call=True,
)
def poll_bmc_status(n: int | None) -> tuple[Any, bool]:
    with state.bmc_lock:
        st = state.bmc_state.copy()
    if st["status"] == "running":
        return html.Span(st["message"], className="loading-status"), False
    elif st["status"] == "done":
        return html.Span(f"✓ {st['message']}", style={"color": NVIDIA_GREEN}), True
    elif st["status"] == "error":
        return html.Span(f"✗ {st['message']}", style={"color": "#e74c3c"}), True
    return "", True


# ── BMC panels display ───────────────────────────────────────────

@app.callback(
    [
        Output("bmc-summary-cards",    "children"),
        Output("bmc-inventory-table",  "children"),
        Output("bmc-firmware-table",   "children"),
        Output("bmc-health-issues",    "children"),
        Output("bmc-firmware-detail",  "children"),
        Output("bmc-last-updated",     "children"),
    ],
    Input("auto-refresh", "n_intervals"),
    State("active-tab", "data"),
)
def update_bmc_panels(n_intervals: int | None, active_tab: str | None) -> tuple[list[Any], Any, Any, Any, Any, str]:
    with state.bmc_lock:
        st = state.bmc_state.copy()
    # Skip when tab is hidden (unless a collection is running)
    if active_tab != "hardware" and st["status"] != "running":
        raise dash.exceptions.PreventUpdate

    if st["status"] == "running":
        msg  = st.get("message", "Collecting BMC inventory...")
        skel = skeleton_loading(msg, bar_color="", num_lines=4)
        return [], skel, skel, skel, skel, ""

    try:
        inv = load_latest_bmc_inventory()
    except Exception:
        logger.exception("Failed to load BMC inventory data")
        inv = None
    no_data = html.P("No BMC inventory data. Click 'Collect BMC Inventory' to start.",
                     className="text-muted")

    if not inv:
        return [], no_data, no_data, no_data, no_data, ""

    nodes = inv.get("nodes", [])
    ts    = inv.get("timestamp", "")[:19]

    # ── Summary cards ────────────────────────────────────────────
    total      = inv.get("total_nodes",          0)
    reachable  = inv.get("reachable_nodes",       0)
    unreachable= inv.get("unreachable_nodes",     0)
    issues_cnt = len(inv.get("health_issues",    []))
    bios_vers  = inv.get("unique_bios_versions",  [])
    idrac_vers = inv.get("unique_idrac_versions", [])

    def _stat_card(title: str, value: Any, color: str, subtitle: str = "") -> dbc.Col:
        return dbc.Col(html.Div([
            html.Div(title, className="stat-label"),
            html.Div(str(value), className="stat-value", style={"color": color}),
            html.Div(subtitle,
                     style={"fontSize": "0.68rem", "color": "#4a6480", "marginTop": "2px"})
            if subtitle else None,
        ], className="stat-card"), md=2)

    summary_cards = [
        _stat_card("Total Nodes",    total,          "#fff"),
        _stat_card("Reachable",      reachable,      NVIDIA_GREEN),
        _stat_card("Unreachable",    unreachable,    "#e74c3c" if unreachable else "#4a6480"),
        _stat_card("Health Issues",  issues_cnt,     "#e74c3c" if issues_cnt else NVIDIA_GREEN),
        _stat_card("BIOS Versions",  len(bios_vers),
                   "#f39c12" if len(bios_vers) > 1 else NVIDIA_GREEN, ", ".join(bios_vers)),
        _stat_card("iDRAC Versions", len(idrac_vers),
                   "#f39c12" if len(idrac_vers) > 1 else NVIDIA_GREEN, ", ".join(idrac_vers)),
    ]

    # ── System inventory table ────────────────────────────────────
    _th = {"color": "#6a8aaa", "fontSize": "0.77rem",
           "textTransform": "uppercase", "letterSpacing": "0.05em"}
    inv_header = html.Thead(html.Tr([
        html.Th("Node",     style=_th), html.Th("BMC IP",   style=_th),
        html.Th("Model",    style=_th), html.Th("Serial",   style=_th),
        html.Th("BIOS",     style=_th), html.Th("iDRAC FW", style=_th),
        html.Th("CPU",      style=_th), html.Th("RAM",      style=_th),
        html.Th("Power",    style=_th), html.Th("Health",   style=_th),
    ], style={"borderBottom": f"1px solid {CARD_BORDER}"}))

    inv_rows = []
    for n in nodes:
        sys_info = n.get("system", {})
        idrac    = n.get("idrac",  {})
        status   = n.get("status", "")
        if status != "ok":
            inv_rows.append(html.Tr([
                html.Td(n["hostname"], style={"fontWeight": "600"}),
                html.Td(n["bmc_ip"]),
                html.Td("—", colSpan=8, style={"color": "#e74c3c"}),
            ], style={"backgroundColor": "rgba(231,76,60,0.08)"}))
            continue
        health = sys_info.get("system_health_rollup", "OK")
        hc     = (NVIDIA_GREEN if health == "OK" else
                  "#e74c3c"    if health == "Critical" else "#f39c12")
        inv_rows.append(html.Tr([
            html.Td(n["hostname"], style={"fontWeight": "600"}),
            html.Td(n["bmc_ip"],  style={"fontFamily": "monospace", "fontSize": "0.8rem"}),
            html.Td(sys_info.get("model", "—")),
            html.Td(sys_info.get("serial_number", "—"),
                    style={"fontFamily": "monospace", "fontSize": "0.8rem"}),
            html.Td(sys_info.get("bios_version", "—"), style={"fontWeight": "600"}),
            html.Td(idrac.get("idrac_firmware", "—"),  style={"fontWeight": "600"}),
            html.Td(f"{sys_info.get('cpu_model','').split('Xeon')[-1][:25].strip()}"
                    f" ({sys_info.get('cpu_cores','?')}c)",
                    style={"fontSize": "0.8rem"}),
            html.Td(f"{sys_info.get('memory_gib','?')} GiB"),
            html.Td(sys_info.get("power_state", "—")),
            html.Td(html.Span(f"● {health}", style={"color": hc, "fontWeight": "600"})),
        ]))

    _tbl_style = {"color": "#c8d4e0", "fontSize": "0.82rem",
                   "borderColor": CARD_BORDER, "marginBottom": "0",
                   "backgroundColor": "transparent"}
    inv_table = dbc.Table([inv_header, html.Tbody(inv_rows)],
                          bordered=True, hover=True, size="sm",
                          style=_tbl_style, className="mb-0")

    # ── Firmware version matrix ───────────────────────────────────
    fw_categories = {}
    slurm_nodes   = [n["hostname"] for n in nodes
                     if n.get("status") == "ok"
                     and n.get("functional_group", "").startswith("slurm_")]
    for n in nodes:
        if n.get("status") != "ok":
            continue
        for fw in n.get("firmware", []):
            cat  = fw.get("category",  "Other")
            comp = fw.get("name", fw.get("component", ""))
            short = comp.split(" - ")[0][:40] if " - " in comp else comp[:40]
            key   = f"{cat}: {short}"
            fw_categories.setdefault(key, {})[n["hostname"]] = fw.get("version", "?")

    _fw_th = {"color": "#6a8aaa", "fontSize": "0.75rem",
               "textTransform": "uppercase", "letterSpacing": "0.04em"}
    display_nodes = slurm_nodes if slurm_nodes else [
        n["hostname"] for n in nodes if n.get("status") == "ok"]
    fw_header_cells = [html.Th("Component", style=_fw_th)]
    for hn in display_nodes:
        fw_header_cells.append(html.Th(
            short_node_name(hn),
            style={**_fw_th, "textAlign": "center"},
        ))
    fw_header_cells.append(html.Th("Uniform?", style={**_fw_th, "textAlign": "center"}))

    fw_rows = []
    for key in sorted(fw_categories.keys()):
        node_vers    = fw_categories[key]
        cells        = [html.Td(key, style={"fontSize": "0.78rem", "fontWeight": "500"})]
        versions_seen = set()
        for hn in display_nodes:
            v = node_vers.get(hn, "—")
            versions_seen.add(v)
            cells.append(html.Td(v, style={"fontSize": "0.78rem",
                                            "textAlign": "center",
                                            "fontFamily": "monospace"}))
        versions_seen.discard("—")
        is_uniform = len(versions_seen) <= 1
        badge = (html.Span("✓", style={"color": NVIDIA_GREEN}) if is_uniform else
                 html.Span("✗ MISMATCH",
                           style={"color": "#e74c3c", "fontWeight": "600",
                                  "fontSize": "0.75rem"}))
        cells.append(html.Td(badge, style={"textAlign": "center"}))
        fw_rows.append(html.Tr(cells, style={"backgroundColor":
                                "transparent" if is_uniform else "rgba(231,76,60,0.06)"}))

    fw_table = (dbc.Table([html.Thead(html.Tr(fw_header_cells)), html.Tbody(fw_rows)],
                           bordered=True, hover=True, size="sm",
                           style=_tbl_style, className="mb-0")
                if fw_rows else no_data)

    # ── Health issues panel ───────────────────────────────────────
    health_issues = inv.get("health_issues", [])
    if health_issues:
        issue_items = []
        for h in health_issues:
            issue_items.append(html.Div([
                html.Span("● ", style={"color": "#e74c3c"}),
                html.Span(h["node"],  style={"fontWeight": "600", "marginRight": "8px"}),
                html.Span(h["issue"], style={"color": "#ccc"}),
            ], style={"padding": "4px 0", "fontSize": "0.82rem",
                       "borderBottom": f"1px solid {CARD_BORDER}"}))
        health_panel = html.Div(issue_items)
    else:
        health_panel = html.Div([
            html.Span("✓ ", style={"color": NVIDIA_GREEN, "fontSize": "1.2rem"}),
            html.Span("No health issues detected",
                      style={"color": NVIDIA_GREEN, "fontWeight": "600"}),
        ], style={"padding": "20px", "textAlign": "center"})

    # ── Detailed per-node firmware ────────────────────────────────
    detail_sections = []
    for n in nodes:
        if n.get("status") != "ok":
            continue
        hostname = n["hostname"]
        fw_list  = n.get("firmware", [])
        if not fw_list:
            continue

        fw_detail_rows = []
        for fw in fw_list:
            health  = fw.get("health", "OK")
            h_color = NVIDIA_GREEN if health == "OK" else "#e74c3c"
            fw_detail_rows.append(html.Tr([
                html.Td(fw.get("category",     ""),      style={"fontSize": "0.75rem", "fontWeight": "600"}),
                html.Td(fw.get("name",         "")[:50], style={"fontSize": "0.75rem"}),
                html.Td(fw.get("version",      ""),      style={"fontFamily": "monospace", "fontSize": "0.78rem"}),
                html.Td(fw.get("release_date", "")[:10], style={"fontSize": "0.75rem"}),
                html.Td("Yes" if fw.get("updateable") else "No",
                        style={"fontSize": "0.75rem",
                               "color": NVIDIA_GREEN if fw.get("updateable") else "#3d5a78"}),
                html.Td(html.Span(f"● {health}",
                                  style={"color": h_color, "fontSize": "0.75rem"})),
            ]))

        detail_header = html.Thead(html.Tr([
            html.Th(c, style={"color": "#6a8aaa", "fontSize": "0.73rem",
                               "textTransform": "uppercase", "letterSpacing": "0.04em"})
            for c in ("Category", "Component", "Version", "Released", "Updateable", "Health")
        ]))

        detail_sections.append(html.Div([
            html.Div([
                html.Span("▸ ",    style={"color": "#1abc9c"}),
                html.Span(hostname, style={"fontWeight": "600", "fontSize": "0.85rem"}),
                html.Span(f"  ({len(fw_list)} components)",
                          style={"color": "#4a6480", "fontSize": "0.75rem"}),
            ], style={"padding": "8px 12px", "backgroundColor": "#1d2f44",
                       "borderBottom": f"1px solid {CARD_BORDER}"}),
            dbc.Table([detail_header, html.Tbody(fw_detail_rows)],
                      bordered=True, hover=True, size="sm",
                      style=_tbl_style, className="mb-0"),
        ]))

    detail_panel = html.Div(detail_sections) if detail_sections else no_data
    last_updated = f"Last collected: {ts}" if ts else ""

    return summary_cards, inv_table, fw_table, health_panel, detail_panel, last_updated
