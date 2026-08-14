"""
callbacks/history.py — Job History Timeline callbacks.

Builds the timeline figure, summary table, and detail panel from
historical health-check job data.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import dash
import dash_bootstrap_components as dbc
import plotly.graph_objs as go
from dash import Input, Output, State, html, no_update

from app import app
from config import CARD_BORDER, CHART_LAYOUT
from data.cluster import get_historical_jobs
from data.health import consolidate_nodes, load_health_json
from settings import OUTPUTS_DIR

logger = logging.getLogger(__name__)

# ── Colour constants for job status ──────────────────────────────────────

_GREEN = "#2ecc71"   # all OK
_YELLOW = "#f1c40f"  # some warnings
_RED = "#e74c3c"     # had critical issues


# ── Helper: classify job colour ──────────────────────────────────────────

def _job_color(totals: dict[str, Any]) -> str:
    """Return a colour string based on job totals."""
    warn = totals.get("warn", 0) or 0
    ok = totals.get("ok", 0) or 0
    total = totals.get("total_nodes", 0) or 0
    critical = max(0, total - ok - warn)
    if critical > 0:
        return _RED
    if warn > 0:
        return _YELLOW
    return _GREEN


def _job_status_label(totals: dict[str, Any]) -> str:
    """Return a human-readable status label."""
    warn = totals.get("warn", 0) or 0
    ok = totals.get("ok", 0) or 0
    total = totals.get("total_nodes", 0) or 0
    critical = max(0, total - ok - warn)
    if critical > 0:
        return "Critical"
    if warn > 0:
        return "Warnings"
    return "All OK"


# ── Helper: build timeline figure ────────────────────────────────────────

def build_timeline_figure(jobs: list[dict[str, Any]]) -> go.Figure:
    """Build a horizontal bar chart (Gantt-like) timeline from job list."""
    fig = go.Figure()

    if not jobs:
        fig.update_layout(
            **CHART_LAYOUT,
            height=300,
            annotations=[{
                "text": "No historical jobs found",
                "xref": "paper", "yref": "paper",
                "x": 0.5, "y": 0.5, "showarrow": False,
                "font": {"size": 14, "color": "#3d5a78"},
            }],
        )
        return fig

    # Sort by timestamp ascending
    sorted_jobs = sorted(jobs, key=lambda j: j.get("timestamp", ""))

    y_labels = []
    x_widths = []
    x_bases = []
    colours = []
    hover_texts = []
    custom_ids = []

    for job in sorted_jobs:
        jid = job.get("job_id", "?")
        ts = job.get("timestamp", "")
        totals = job.get("totals", {})
        total_nodes = totals.get("total_nodes", 0) or 0
        ok = totals.get("ok", 0) or 0
        warn = totals.get("warn", 0) or 0
        color = _job_color(totals)
        status = _job_status_label(totals)

        y_labels.append(f"Job {jid}")
        # Bar width represents node count (visual indicator)
        x_widths.append(max(total_nodes, 1))
        x_bases.append(0)
        colours.append(color)
        hover_texts.append(
            f"<b>Job {jid}</b><br>"
            f"Time: {ts}<br>"
            f"Host: {job.get('batch_host', 'N/A')}<br>"
            f"Nodes: {total_nodes} (OK: {ok}, Warn: {warn})<br>"
            f"Status: {status}"
        )
        custom_ids.append(jid)

    fig.add_trace(go.Bar(
        y=y_labels,
        x=x_widths,
        base=x_bases,
        orientation="h",
        marker=dict(
            color=colours,
            line=dict(color="#0f1b2d", width=1),
        ),
        hovertext=hover_texts,
        hoverinfo="text",
        customdata=custom_ids,
        text=[f"{w} nodes" for w in x_widths],
        textposition="inside",
        textfont=dict(size=10, color="#0f1b2d"),
    ))

    _xaxis = {**CHART_LAYOUT.get("xaxis", {}),
              "title": "Node Count",
              "title_font": dict(size=11, color="#8da8c4")}
    _yaxis = {**CHART_LAYOUT.get("yaxis", {}),
              "autorange": "reversed",
              "tickfont": dict(size=10, color="#c8d4e0")}
    _base = {k: v for k, v in CHART_LAYOUT.items() if k not in ("xaxis", "yaxis")}

    fig.update_layout(
        **_base,
        height=max(200, len(sorted_jobs) * 38 + 80),
        margin=dict(l=100, r=20, t=30, b=40),
        xaxis=_xaxis,
        yaxis=_yaxis,
        showlegend=False,
        bargap=0.25,
    )
    return fig


# ── Helper: build summary table ─────────────────────────────────────────

def build_summary_table(jobs: list[dict[str, Any]]) -> Any:
    """Build an HTML summary table from job list."""
    if not jobs:
        return html.P("No jobs to display.", className="text-muted text-center py-3")

    sorted_jobs = sorted(jobs, key=lambda j: j.get("timestamp", ""), reverse=True)

    rows = []
    for job in sorted_jobs:
        totals = job.get("totals", {})
        total_nodes = totals.get("total_nodes", 0) or 0
        ok = totals.get("ok", 0) or 0
        warn = totals.get("warn", 0) or 0
        status = _job_status_label(totals)

        # Node count sparkline (simple inline bar)
        ok_pct = (ok / total_nodes * 100) if total_nodes else 0
        warn_pct = (warn / total_nodes * 100) if total_nodes else 0
        sparkline = html.Div([
            html.Div(style={
                "display": "inline-block", "height": "10px",
                "width": f"{ok_pct}%", "backgroundColor": _GREEN,
                "borderRadius": "2px 0 0 2px",
            }),
            html.Div(style={
                "display": "inline-block", "height": "10px",
                "width": f"{warn_pct}%", "backgroundColor": _YELLOW,
            }),
            html.Div(style={
                "display": "inline-block", "height": "10px",
                "width": f"{max(0, 100 - ok_pct - warn_pct)}%",
                "backgroundColor": _RED,
                "borderRadius": "0 2px 2px 0",
            }),
        ], style={
            "width": "80px", "display": "inline-flex",
            "backgroundColor": "#0f1b2d", "borderRadius": "2px",
            "overflow": "hidden",
        })

        rows.append(html.Tr([
            html.Td(job.get("job_id", "?")),
            html.Td(job.get("timestamp", "N/A")),
            html.Td(job.get("batch_host", "N/A")),
            html.Td(str(total_nodes)),
            html.Td(str(ok), style={"color": _GREEN}),
            html.Td(str(warn), style={"color": _YELLOW if warn else "#8da8c4"}),
            html.Td(sparkline),
            html.Td(
                dbc.Badge(status, color={
                    "All OK": "success", "Warnings": "warning", "Critical": "danger",
                }.get(status, "secondary")),
            ),
        ]))

    return dbc.Table([
        html.Thead(html.Tr([
            html.Th("Job ID"), html.Th("Timestamp"), html.Th("Batch Host"),
            html.Th("Total Nodes"), html.Th("OK"), html.Th("Warn"),
            html.Th("Distribution"), html.Th("Status"),
        ])),
        html.Tbody(rows),
    ], bordered=True, color="dark", hover=True, responsive=True, size="sm")


# ── Helper: filter jobs by date range ────────────────────────────────────

def filter_jobs_by_date(jobs: list[dict[str, Any]], start_date: str | None, end_date: str | None) -> list[dict[str, Any]]:
    """Filter jobs list by optional start/end date strings."""
    if not start_date and not end_date:
        return jobs

    filtered = []
    for job in jobs:
        ts = job.get("timestamp", "")
        if not ts:
            continue
        try:
            job_dt = datetime.strptime(ts[:10], "%Y-%m-%d").date()
        except (ValueError, TypeError):
            continue
        if start_date:
            try:
                if job_dt < datetime.strptime(start_date[:10], "%Y-%m-%d").date():
                    continue
            except (ValueError, TypeError):
                pass
        if end_date:
            try:
                if job_dt > datetime.strptime(end_date[:10], "%Y-%m-%d").date():
                    continue
            except (ValueError, TypeError):
                pass
        filtered.append(job)
    return filtered


# ── Callbacks ────────────────────────────────────────────────────────────

@app.callback(
    [Output("history-timeline-chart", "figure"),
     Output("history-summary-table", "children")],
    [Input("btn-history-refresh", "n_clicks"),
     Input("btn-history-clear", "n_clicks")],
    [State("history-date-range", "start_date"),
     State("history-date-range", "end_date")],
    prevent_initial_call=False,
)
def update_history_timeline(n_refresh, n_clear, start_date, end_date):
    """Rebuild the timeline chart and summary table."""
    ctx = dash.callback_context
    triggered = ctx.triggered[0]["prop_id"].split(".")[0] if ctx.triggered else ""

    # If "Clear Filter" was clicked, ignore date range
    if triggered == "btn-history-clear":
        start_date = None
        end_date = None

    jobs = get_historical_jobs()
    filtered = filter_jobs_by_date(jobs, start_date, end_date)

    fig = build_timeline_figure(filtered)
    table = build_summary_table(filtered)

    return fig, table


@app.callback(
    Output("history-detail-panel", "children"),
    Input("history-timeline-chart", "clickData"),
    prevent_initial_call=True,
)
def show_job_details(click_data):
    """Display detailed per-node status when a timeline bar is clicked."""
    if not click_data or not click_data.get("points"):
        return no_update

    point = click_data["points"][0]
    job_id = point.get("customdata")
    if not job_id:
        return html.P("Could not determine job ID.", className="text-warning")

    # Find the matching file
    jobs = get_historical_jobs()
    match = None
    for j in jobs:
        if str(j.get("job_id")) == str(job_id):
            match = j
            break

    if not match:
        return html.P(f"Job {job_id} not found.", className="text-danger")

    # Load full health data
    filepath = OUTPUTS_DIR / match["file"]
    health_data = load_health_json(filepath)
    if not health_data:
        return html.P(f"Failed to load data for job {job_id}.", className="text-danger")

    # Consolidate nodes
    consolidated = consolidate_nodes(health_data)
    totals = match.get("totals", {})

    # Build detail header
    header = dbc.Row([
        dbc.Col([
            html.H5(f"Job {job_id}", style={"color": "#e8eaed", "marginBottom": "4px"}),
            html.Small(f"Timestamp: {match.get('timestamp', 'N/A')}", className="text-muted"),
        ], md=4),
        dbc.Col([
            html.Div([
                html.Span("Batch Host: ", style={"color": "#4a6480"}),
                html.Span(match.get("batch_host", "N/A"),
                          style={"color": "#c8d4e0", "fontWeight": "600"}),
            ]),
            html.Div([
                html.Span("Total Nodes: ", style={"color": "#4a6480"}),
                html.Span(str(totals.get("total_nodes", 0)),
                          style={"color": "#c8d4e0", "fontWeight": "600"}),
            ]),
        ], md=4),
        dbc.Col([
            dbc.Badge(f"OK: {totals.get('ok', 0)}", color="success", className="me-1"),
            dbc.Badge(f"Warn: {totals.get('warn', 0)}", color="warning", className="me-1"),
            dbc.Badge(
                f"Critical: {max(0, (totals.get('total_nodes', 0) or 0) - (totals.get('ok', 0) or 0) - (totals.get('warn', 0) or 0))}",
                color="danger",
            ),
        ], md=4, className="text-end"),
    ], className="mb-3")

    # Build per-node breakdown table
    node_rows = []
    for name in sorted(consolidated.keys()):
        node_data = consolidated[name]
        flags = node_data.get("flags", [])
        state = "WARN" if flags else "OK"

        flag_badges = []
        for f in flags:
            flag_badges.append(
                dbc.Badge(f, color="danger" if "gpu" in f or "slurmd" in f else "warning",
                          className="me-1")
            )
        if not flag_badges:
            flag_badges = [dbc.Badge("None", color="success")]

        node_rows.append(html.Tr([
            html.Td(name, style={"color": "#c8d4e0", "fontWeight": "600"}),
            html.Td(
                dbc.Badge(state, color="success" if state == "OK" else "warning"),
            ),
            html.Td(flag_badges),
        ]))

    node_table = dbc.Table([
        html.Thead(html.Tr([
            html.Th("Node"), html.Th("Status"), html.Th("Flags"),
        ])),
        html.Tbody(node_rows),
    ], bordered=True, color="dark", hover=True, responsive=True, size="sm")

    return html.Div([
        header,
        html.Hr(style={"borderColor": CARD_BORDER}),
        html.H6("Per-Node Status Breakdown",
                 style={"color": "#c8d4e0", "marginBottom": "10px"}),
        html.Div(node_table, style={"maxHeight": "350px", "overflowY": "auto"}),
    ])
