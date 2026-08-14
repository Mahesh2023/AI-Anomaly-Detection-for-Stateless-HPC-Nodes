"""Callbacks for the Hardware Health section on the Cluster Overview tab.

Provides a BCM-style integrated view of BMC/iDRAC hardware health
directly in the overview, so administrators see hardware status at a
glance without switching to the BMC Firmware tab.
"""
from __future__ import annotations

import logging
from typing import Any

import dash
from dash import Input, Output, State, html

from app import app
from config import CARD_BORDER, NVIDIA_GREEN
from data import load_latest_bmc_inventory
from settings import short_node_name

logger = logging.getLogger(__name__)


# ── Helpers ──────────────────────────────────────────────────────────────

def _health_color(health: str) -> str:
    """Map a Redfish health string to a display colour."""
    h = (health or "").lower()
    if h in ("ok", ""):
        return NVIDIA_GREEN
    if h == "critical":
        return "#e74c3c"
    return "#f39c12"


def build_hw_health_panel(inv: dict[str, Any]) -> html.Div:
    """Build the per-node hardware health table for the overview.

    Shows a compact row per node: hostname, BMC IP, power state,
    system health, iDRAC health — colour-coded like BCM.
    """
    nodes = inv.get("nodes", [])
    if not nodes:
        return html.Div(
            "No BMC inventory data available.",
            style={"color": "#4a6480", "padding": "20px", "textAlign": "center"},
        )

    _th = {
        "color": "#6a8aaa", "fontSize": "0.75rem",
        "textTransform": "uppercase", "letterSpacing": "0.04em",
        "padding": "7px 10px",
    }
    _td_base = {
        "padding": "6px 10px", "fontSize": "0.82rem",
        "borderBottom": f"1px solid {CARD_BORDER}",
    }

    header = html.Thead(html.Tr([
        html.Th("Node", style=_th),
        html.Th("BMC IP", style=_th),
        html.Th("Power", style=_th),
        html.Th("Health", style=_th),
        html.Th("iDRAC", style=_th),
        html.Th("Temp", style=_th),
    ], style={"borderBottom": f"1px solid {CARD_BORDER}"}))

    rows = []
    for n in nodes:
        hostname = n.get("hostname", "")
        bmc_ip = n.get("bmc_ip", "")
        status = n.get("status", "")

        if status != "ok":
            # Unreachable node — show red row
            rows.append(html.Tr([
                html.Td(short_node_name(hostname), style={**_td_base, "fontWeight": "600"}),
                html.Td(bmc_ip, style={**_td_base, "fontFamily": "monospace", "fontSize": "0.78rem"}),
                html.Td("—", colSpan=4, style={**_td_base, "color": "#e74c3c"}),
            ], style={"backgroundColor": "rgba(231,76,60,0.08)"}))
            continue

        sys_info = n.get("system", {})
        idrac = n.get("idrac", {})

        power = sys_info.get("power_state", "—")
        power_color = NVIDIA_GREEN if power == "On" else "#e74c3c"

        sys_health = sys_info.get("system_health_rollup", "OK")
        sys_hc = _health_color(sys_health)

        idrac_health = idrac.get("idrac_health", "OK")
        idrac_hc = _health_color(idrac_health)

        # Try to find inlet temperature from the inventory if available
        temp_str = "—"
        # Temperature is not stored in the standard BMC inventory JSON
        # (collect_bmc_inventory doesn't fetch /Chassis/.../Thermal),
        # so we show "—" for now.  Future: wire up thermal collection.

        has_issue = sys_health != "OK" or idrac_health != "OK" or power != "On"
        row_bg = "rgba(231,76,60,0.05)" if has_issue else "transparent"

        rows.append(html.Tr([
            html.Td(short_node_name(hostname), style={**_td_base, "fontWeight": "600"}),
            html.Td(bmc_ip, style={
                **_td_base, "fontFamily": "monospace", "fontSize": "0.78rem",
            }),
            html.Td(
                html.Span(f"● {power}", style={"color": power_color, "fontWeight": "600"}),
                style=_td_base,
            ),
            html.Td(
                html.Span(f"● {sys_health}", style={"color": sys_hc, "fontWeight": "600"}),
                style=_td_base,
            ),
            html.Td(
                html.Span(f"● {idrac_health}", style={"color": idrac_hc}),
                style=_td_base,
            ),
            html.Td(temp_str, style={**_td_base, "color": "#4a6480"}),
        ], style={"backgroundColor": row_bg}))

    tbl_style = {
        "width": "100%", "borderCollapse": "collapse",
        "color": "#c8d4e0", "backgroundColor": "transparent",
    }
    return html.Table([header, html.Tbody(rows)], style=tbl_style)


def build_fw_power_panel(inv: dict[str, Any]) -> html.Div:
    """Build the firmware & power summary panel for the overview.

    Shows summary stats: reachable/unreachable, health issues,
    BIOS/iDRAC version uniformity, and power state counts.
    """
    total = inv.get("total_nodes", 0)
    reachable = inv.get("reachable_nodes", 0)
    unreachable = inv.get("unreachable_nodes", 0)
    issues = inv.get("health_issues", [])
    bios_vers = inv.get("unique_bios_versions", [])
    idrac_vers = inv.get("unique_idrac_versions", [])
    nodes = inv.get("nodes", [])

    # Count power states
    power_on = sum(1 for n in nodes
                   if n.get("status") == "ok"
                   and n.get("system", {}).get("power_state") == "On")
    power_off = total - unreachable - power_on

    _kv = {"marginBottom": "10px"}
    _label = {"color": "#6a8aaa", "fontSize": "0.72rem",
              "textTransform": "uppercase", "letterSpacing": "0.04em"}
    _val = {"fontSize": "0.9rem", "fontWeight": "600"}

    items = [
        # Reachable / Unreachable
        html.Div([
            html.Div("BMC Reachable", style=_label),
            html.Span(str(reachable), style={**_val, "color": NVIDIA_GREEN}),
            html.Span(f" / {total}", style={**_val, "color": "#4a6480"}),
            html.Span(
                f"  ({unreachable} unreachable)" if unreachable else "",
                style={"color": "#e74c3c", "fontSize": "0.78rem"},
            ),
        ], style=_kv),
        # Power states
        html.Div([
            html.Div("Power State", style=_label),
            html.Span(f"{power_on} On", style={**_val, "color": NVIDIA_GREEN}),
            html.Span(
                f"  {power_off} Off" if power_off else "",
                style={**_val, "color": "#e74c3c", "marginLeft": "10px"},
            ),
        ], style=_kv),
        # Health issues
        html.Div([
            html.Div("Health Issues", style=_label),
            html.Span(
                str(len(issues)),
                style={**_val, "color": "#e74c3c" if issues else NVIDIA_GREEN},
            ),
            html.Span(
                "  — all clear" if not issues else "",
                style={"color": NVIDIA_GREEN, "fontSize": "0.78rem"},
            ),
        ], style=_kv),
        # BIOS uniformity
        html.Div([
            html.Div("BIOS Versions", style=_label),
            html.Span(
                ", ".join(bios_vers) if bios_vers else "—",
                style={
                    **_val, "fontSize": "0.82rem", "fontFamily": "monospace",
                    "color": NVIDIA_GREEN if len(bios_vers) <= 1 else "#f39c12",
                },
            ),
            html.Span(
                "  MISMATCH" if len(bios_vers) > 1 else "",
                style={"color": "#e74c3c", "fontWeight": "700", "fontSize": "0.7rem",
                       "marginLeft": "6px"},
            ),
        ], style=_kv),
        # iDRAC firmware uniformity
        html.Div([
            html.Div("iDRAC Firmware", style=_label),
            html.Span(
                ", ".join(idrac_vers) if idrac_vers else "—",
                style={
                    **_val, "fontSize": "0.82rem", "fontFamily": "monospace",
                    "color": NVIDIA_GREEN if len(idrac_vers) <= 1 else "#f39c12",
                },
            ),
            html.Span(
                "  MISMATCH" if len(idrac_vers) > 1 else "",
                style={"color": "#e74c3c", "fontWeight": "700", "fontSize": "0.7rem",
                       "marginLeft": "6px"},
            ),
        ], style=_kv),
    ]

    # Top health-issue list (max 3)
    if issues:
        issue_items = []
        for h in issues[:3]:
            issue_items.append(html.Div([
                html.Span("● ", style={"color": "#e74c3c"}),
                html.Span(h["node"], style={"fontWeight": "600", "marginRight": "6px",
                                            "fontSize": "0.78rem"}),
                html.Span(h["issue"], style={"color": "#ccc", "fontSize": "0.78rem"}),
            ], style={"padding": "2px 0"}))
        if len(issues) > 3:
            issue_items.append(html.Div(
                f"+ {len(issues) - 3} more — see BMC / Firmware tab",
                style={"color": "#4a6480", "fontSize": "0.75rem", "fontStyle": "italic",
                       "padding": "2px 0"},
            ))
        items.append(html.Div([
            html.Div("Issues", style={**_label, "marginBottom": "4px"}),
            html.Div(issue_items),
        ]))

    return html.Div(items)


_NO_DATA = html.Div([
    html.Span("⚙ ", style={"color": "#4a6480", "fontSize": "1.1rem"}),
    html.Span(
        "No BMC inventory data. ",
        style={"color": "#4a6480"},
    ),
    html.Span(
        "Collect inventory from the BMC / Firmware tab.",
        style={"color": "#4a6480", "fontStyle": "italic"},
    ),
], style={"padding": "20px", "textAlign": "center"})


# ── Callback ─────────────────────────────────────────────────────────────

@app.callback(
    [
        Output("overview-hw-health", "children"),
        Output("overview-fw-power", "children"),
    ],
    Input("auto-refresh", "n_intervals"),
    State("active-tab", "data"),
)
def update_overview_hw_health(
    n_intervals: int | None,
    active_tab: str | None,
) -> tuple[Any, Any]:
    """Refresh the hardware health panels on the overview tab."""
    if active_tab != "overview":
        raise dash.exceptions.PreventUpdate

    try:
        inv = load_latest_bmc_inventory()
    except Exception:
        logger.exception("Failed to load BMC inventory for overview")
        inv = None

    if not inv:
        return _NO_DATA, _NO_DATA

    hw_panel = build_hw_health_panel(inv)
    fw_panel = build_fw_power_panel(inv)
    return hw_panel, fw_panel
