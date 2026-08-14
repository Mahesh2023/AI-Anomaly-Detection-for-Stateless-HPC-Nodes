"""
callbacks/alerts.py — Alert system callbacks.

Wires the alert panel into the auto-refresh interval, handles
acknowledge / clear actions, and controls panel visibility.
"""

from __future__ import annotations

import json
import logging

import dash
import dash_bootstrap_components as dbc
from dash import Input, Output, State, callback_context, html, no_update

from app import app
from data.alerts import alert_store, check_cluster_alerts

logger = logging.getLogger(__name__)

# ── Level → colour map ────────────────────────────────────────────
_LEVEL_COLORS = {
    "CRITICAL": "#e74c3c",
    "WARNING":  "#f39c12",
    "INFO":     "#3498db",
}

_LEVEL_ICON = {
    "CRITICAL": "\u26d4",
    "WARNING":  "\u26a0\ufe0f",
    "INFO":     "\u2139\ufe0f",
}


# ─────────────────────────────────────────────────────────────────────────
# 1) Periodic cluster health check  →  generate alerts
# ─────────────────────────────────────────────────────────────────────────

@app.callback(
    Output("alert-check-ts", "data"),
    Input("cluster-status-store", "data"),
)
def periodic_alert_check(cluster_data):
    """Run cluster health checks whenever cluster status updates."""
    try:
        if cluster_data:
            check_cluster_alerts(cluster_data)
    except Exception:
        logger.exception("Alert check failed")
    return 0


# ─────────────────────────────────────────────────────────────────────────
# 2) Update badge count
# ─────────────────────────────────────────────────────────────────────────

@app.callback(
    [Output("alert-badge-count", "children"),
     Output("alert-badge-count", "style")],
    Input("alert-check-ts", "data"),
    Input("alert-clear-trigger", "data"),
)
def update_badge(check_ts, clear_trigger):
    """Refresh the bell badge with current active alert count."""
    active = alert_store.get_active()
    count = len(active)

    base_style = {
        "position": "absolute", "top": "-4px", "right": "-6px",
        "backgroundColor": "#e74c3c", "color": "#fff",
        "borderRadius": "50%", "fontSize": "0.65rem",
        "fontWeight": "700", "minWidth": "16px", "height": "16px",
        "lineHeight": "16px", "textAlign": "center",
    }
    if count == 0:
        base_style["display"] = "none"
    else:
        base_style["display"] = "inline-block"

    return str(count), base_style


# ─────────────────────────────────────────────────────────────────────────
# 3) Toggle alert panel open / close
# ─────────────────────────────────────────────────────────────────────────

@app.callback(
    Output("alert-panel", "style"),
    Input("alert-bell-btn", "n_clicks"),
    Input("alert-panel-close-btn", "n_clicks"),
    State("alert-panel", "style"),
    prevent_initial_call=True,
)
def toggle_alert_panel(bell_clicks, close_clicks, current_style):
    """Slide the alert panel in/out from the right edge."""
    ctx = callback_context
    if not ctx.triggered:
        return no_update

    trigger_id = ctx.triggered[0]["prop_id"].split(".")[0]
    style = dict(current_style) if current_style else {}

    if trigger_id == "alert-bell-btn":
        style["right"] = "0px"
    else:
        style["right"] = "-380px"

    return style


# ─────────────────────────────────────────────────────────────────────────
# 4) Render alert list (filtered by level dropdown)
# ─────────────────────────────────────────────────────────────────────────

@app.callback(
    Output("alert-list", "children"),
    Input("alert-check-ts", "data"),
    Input("alert-filter-level", "value"),
    Input("alert-clear-trigger", "data"),
)
def render_alert_list(check_ts, level_filter, clear_trigger):
    """Build the visible alert rows inside the panel."""
    alerts = alert_store.get_all(limit=200)

    if level_filter and level_filter != "ALL":
        alerts = [a for a in alerts if a.level.value == level_filter]

    if not alerts:
        return html.Div(
            "No alerts",
            style={"color": "#4a6480", "textAlign": "center",
                   "padding": "30px 0", "fontSize": "0.85rem"},
        )

    rows = []
    for a in alerts:
        colour = _LEVEL_COLORS.get(a.level.value, "#888")
        icon = _LEVEL_ICON.get(a.level.value, "")
        opacity = "0.45" if a.acknowledged else "1"

        row = html.Div([
            html.Div([
                html.Span(icon, style={"marginRight": "6px"}),
                html.Span(
                    a.level.value,
                    style={"color": colour, "fontWeight": "700",
                           "fontSize": "0.72rem"},
                ),
                html.Span(
                    f"  {a.timestamp}",
                    style={"color": "#4a6480", "fontSize": "0.7rem",
                           "marginLeft": "auto"},
                ),
            ], style={"display": "flex", "alignItems": "center"}),
            html.Div(
                a.message,
                style={"color": "#c8d4e0", "fontSize": "0.78rem",
                       "marginTop": "3px"},
            ),
            html.Div([
                html.Span(
                    f"Node: {a.node}" if a.node else "",
                    style={"color": "#6a8aaa", "fontSize": "0.7rem"},
                ),
                dbc.Button(
                    "Ack" if not a.acknowledged else "Acked",
                    id={"type": "alert-ack-btn", "index": a.id},
                    size="sm", outline=True,
                    disabled=a.acknowledged,
                    style={"fontSize": "0.68rem", "padding": "1px 8px",
                           "marginLeft": "auto",
                           "borderColor": colour, "color": colour},
                ),
            ], style={"display": "flex", "alignItems": "center",
                       "marginTop": "4px"}),
        ], style={
            "padding": "8px 10px", "marginBottom": "6px",
            "borderLeft": f"3px solid {colour}",
            "backgroundColor": "#1d2f44",
            "borderRadius": "4px",
            "opacity": opacity,
        })
        rows.append(row)

    return rows


# ─────────────────────────────────────────────────────────────────────────
# 5) Handle acknowledge button (pattern-matching callback)
# ─────────────────────────────────────────────────────────────────────────

@app.callback(
    Output("alert-clear-trigger", "data"),
    Input({"type": "alert-ack-btn", "index": dash.ALL}, "n_clicks"),
    Input("alert-clear-all-btn", "n_clicks"),
    State("alert-clear-trigger", "data"),
    prevent_initial_call=True,
)
def handle_alert_actions(ack_clicks, clear_clicks, current_trigger):
    """Acknowledge individual alerts or clear all."""
    ctx = callback_context
    if not ctx.triggered:
        return no_update

    trigger = ctx.triggered[0]
    prop_id = trigger["prop_id"]

    # Clear all
    if "alert-clear-all-btn" in prop_id:
        alert_store.clear_all()
        return (current_trigger or 0) + 1

    # Single acknowledge (pattern-matching id)
    if "alert-ack-btn" in prop_id:
        try:
            id_dict = json.loads(prop_id.split(".")[0])
            alert_id = id_dict.get("index", "")
            if alert_id:
                alert_store.acknowledge(alert_id)
        except (json.JSONDecodeError, KeyError):
            pass
        return (current_trigger or 0) + 1

    return no_update
