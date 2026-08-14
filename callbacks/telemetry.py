"""
callbacks/telemetry.py — Dash callbacks for the MARCE Telemetry tab.

Handles auto-refresh, manual collection, category filtering, search,
and chart rendering for the telemetry dashboard.
"""
from __future__ import annotations

import logging
import time
from typing import Any

import dash
import dash_bootstrap_components as dbc
import plotly.graph_objs as go
from dash import Input, Output, State, html

from app import app
from config import ACCENT, CHART_LAYOUT, NV_CARD_STYLE

logger = logging.getLogger(__name__)

# ── Colours ───────────────────────────────────────────────────────────────

_OK = "#2ecc71"
_WARN = "#f39c12"
_ERR = "#e74c3c"
_MUTED = "#4a6480"

_CATEGORY_COLORS: dict[str, str] = {
    "cpu": "#3498db", "memory": "#9b59b6", "gpu": "#2ecc71",
    "gpu_oob": "#1abc9c", "power_node": "#f39c12", "power_rack": "#e67e22",
    "thermal": "#e74c3c", "cooling": "#00bcd4", "ethernet": "#607d8b",
    "infiniband": "#ff5722", "nic_rdma": "#795548", "storage_pss": "#8bc34a",
    "storage_qss": "#cddc39", "disk_health": "#ff9800", "hw_health": "#f44336",
    "slurm_workload": "#2196f3", "job_level": "#673ab7", "availability": "#4caf50",
    "k8s": "#00acc1", "os_node": "#78909c",
}


# ── Helpers ───────────────────────────────────────────────────────────────

def _get_telemetry_data() -> dict[str, Any]:
    """Build a snapshot dict from the telemetry engine for callbacks."""
    try:
        from telemetry import METRICS, MetricCategory, get_metrics_by_category
        from telemetry.engine_setup import (
            get_collector_status,
            get_engine,
            get_last_collection_info,
        )

        engine = get_engine()
        samples = engine.last_samples
        col_status = get_collector_status()
        coll_info = get_last_collection_info()

        # Build category options
        categories = sorted(
            {s.metric.category.value for s in samples} if samples
            else [c.value for c in MetricCategory],
        )

        # Build table rows from samples
        rows: list[dict[str, str]] = []
        for s in samples:
            rows.append({
                "category": s.metric.category.value,
                "metric": s.metric.display,
                "value": f"{s.value:,.4g}" if isinstance(s.value, float) else str(s.value),
                "unit": s.metric.unit or "",
                "target": s.labels.get("node", s.labels.get("host", "")),
                "collector": s.metric.collector.value,
            })

        # Category counts for the chart
        cat_counts: dict[str, int] = {}
        for s in samples:
            cat = s.metric.category.value
            cat_counts[cat] = cat_counts.get(cat, 0) + 1

        # Registry coverage: per-category metric defs vs observed
        registry_coverage: dict[str, dict[str, int]] = {}
        for cat in MetricCategory:
            defs = get_metrics_by_category(cat)
            observed = {s.metric.name for s in samples if s.metric.category == cat}
            registry_coverage[cat.value] = {
                "defined": len(defs),
                "observed": len(observed),
            }

        return {
            "total_metrics": len(METRICS),
            "active_collectors": sum(
                1 for v in col_status.values() if v.get("registered")
            ),
            "total_collectors": len(col_status),
            "sample_count": len(samples),
            "last_time": coll_info["time"],
            "last_duration": coll_info["duration"],
            "last_error": coll_info["error"],
            "collector_status": col_status,
            "categories": categories,
            "rows": rows,
            "cat_counts": cat_counts,
            "registry_coverage": registry_coverage,
        }
    except Exception:
        logger.exception("Failed to build telemetry snapshot")
        return {}


def _build_collector_cards(col_status: dict[str, dict[str, Any]]) -> list[Any]:
    """Return a row of small status badges for each collector."""
    badges: list[Any] = []
    for name, info in sorted(col_status.items()):
        registered = info.get("registered", False)
        error = info.get("error")
        color = _OK if registered else (_WARN if error else _ERR)
        status_text = "Active" if registered else (error or "Inactive")

        badges.append(
            dbc.Col(
                dbc.Card([
                    dbc.CardBody([
                        html.Div(
                            name,
                            style={"fontWeight": "600", "fontSize": "0.82rem",
                                   "color": "#c8d4e0", "marginBottom": "4px"},
                        ),
                        html.Div([
                            html.Span(
                                "\u25CF ",
                                style={"color": color, "fontSize": "0.7rem"},
                            ),
                            html.Span(
                                status_text,
                                style={"color": _MUTED, "fontSize": "0.72rem"},
                            ),
                        ]),
                    ], style={"padding": "8px 12px"}),
                ], style={
                    **NV_CARD_STYLE,
                    "borderLeft": f"3px solid {color}",
                }),
                md=3, sm=6, xs=12, className="mb-2",
            )
        )
    return [dbc.Row(badges, className="g-2")] if badges else [
        html.P("No collectors configured.", className="text-muted text-center"),
    ]


def _build_category_chart(cat_counts: dict[str, int]) -> go.Figure:
    """Horizontal bar chart of sample counts per category."""
    fig = go.Figure()
    if not cat_counts:
        fig.add_annotation(text="No samples collected yet", showarrow=False,
                           font={"color": _MUTED, "size": 13})
        fig.update_layout(**CHART_LAYOUT, height=300)
        return fig

    cats = sorted(cat_counts.keys())
    vals = [cat_counts[c] for c in cats]
    colors = [_CATEGORY_COLORS.get(c, ACCENT) for c in cats]

    fig.add_trace(go.Bar(
        y=cats, x=vals, orientation="h",
        marker_color=colors,
        text=vals, textposition="auto",
        textfont={"size": 10, "color": "#c8d4e0"},
    ))
    fig.update_layout(**CHART_LAYOUT, height=300,
                      margin={"l": 120, "r": 20, "t": 10, "b": 30})
    fig.update_yaxes(categoryorder="total ascending")
    return fig


def _build_registry_chart(coverage: dict[str, dict[str, int]]) -> go.Figure:
    """Grouped bar chart: defined vs observed metrics per category."""
    fig = go.Figure()
    if not coverage:
        fig.add_annotation(text="No registry data", showarrow=False,
                           font={"color": _MUTED, "size": 13})
        fig.update_layout(**CHART_LAYOUT, height=300)
        return fig

    cats = sorted(coverage.keys())
    defined = [coverage[c]["defined"] for c in cats]
    observed = [coverage[c]["observed"] for c in cats]

    fig.add_trace(go.Bar(
        name="Defined", y=cats, x=defined, orientation="h",
        marker_color="#3498db", opacity=0.6,
    ))
    fig.add_trace(go.Bar(
        name="Observed", y=cats, x=observed, orientation="h",
        marker_color=_OK,
    ))
    fig.update_layout(**CHART_LAYOUT, height=300, barmode="overlay",
                      margin={"l": 120, "r": 20, "t": 10, "b": 30})
    fig.update_yaxes(categoryorder="total ascending")
    return fig


def _format_ago(ts: float) -> str:
    """Format a timestamp as 'Xs ago' or 'never'."""
    if not ts:
        return "never"
    delta = time.time() - ts
    if delta < 60:
        return f"{delta:.0f}s ago"
    if delta < 3600:
        return f"{delta / 60:.0f}m ago"
    return f"{delta / 3600:.1f}h ago"


# ── Callback: refresh telemetry snapshot (runs on interval) ───────────────

@app.callback(
    Output("telemetry-snapshot", "data"),
    Input("telemetry-refresh", "n_intervals"),
    State("active-tab", "data"),
    prevent_initial_call=True,
)
def refresh_telemetry(n_intervals: int | None, active_tab: str | None) -> Any:
    """Refresh the telemetry snapshot store (only when tab is visible)."""
    if active_tab != "telemetry":
        raise dash.exceptions.PreventUpdate
    return _get_telemetry_data()


# ── Callback: manual collect button ──────────────────────────────────────

@app.callback(
    Output("telem-collect-status", "children"),
    Output("telemetry-snapshot", "data", allow_duplicate=True),
    Input("telem-collect-btn", "n_clicks"),
    State("active-tab", "data"),
    prevent_initial_call=True,
)
def manual_collect(n_clicks: int | None, active_tab: str | None) -> tuple[str, Any]:
    """Trigger an immediate collection when the user clicks Collect Now."""
    if not n_clicks:
        raise dash.exceptions.PreventUpdate
    try:
        from telemetry.engine_setup import run_collection
        count = run_collection()
        snap = _get_telemetry_data()
        return f"Collected {count} samples", snap
    except Exception as exc:
        return f"Error: {exc}", dash.no_update


# ── Callback: populate category filter options ───────────────────────────

@app.callback(
    Output("telem-category-filter", "options"),
    Input("telemetry-snapshot", "data"),
)
def update_category_options(snap: dict | None) -> list[dict[str, str]]:
    """Populate category dropdown from snapshot."""
    if not snap:
        try:
            from telemetry.registry import MetricCategory
            return [{"label": c.value, "value": c.value} for c in MetricCategory]
        except Exception:
            return []
    cats = snap.get("categories", [])
    return [{"label": c, "value": c} for c in cats]


# ── Callback: update all panels from snapshot ────────────────────────────

@app.callback(
    Output("telem-stat-metrics", "children"),
    Output("telem-stat-collectors", "children"),
    Output("telem-stat-samples", "children"),
    Output("telem-stat-timing", "children"),
    Output("telem-collector-cards", "children"),
    Output("telem-metrics-table", "data"),
    Output("telem-category-chart", "figure"),
    Output("telem-registry-chart", "figure"),
    Input("telemetry-snapshot", "data"),
    Input("telem-category-filter", "value"),
    Input("telem-search", "value"),
)
def update_telemetry_panels(
    snap: dict | None,
    selected_cats: list[str] | None,
    search: str | None,
) -> tuple:
    """Update all telemetry panels from the snapshot store."""
    empty_fig = go.Figure()
    empty_fig.update_layout(**CHART_LAYOUT, height=300)
    defaults = ("--", "--", "--", "--", [], [], empty_fig, empty_fig)

    if not snap:
        return defaults

    # KPI cards
    total_metrics = str(snap.get("total_metrics", "--"))
    active = snap.get("active_collectors", 0)
    total_coll = snap.get("total_collectors", 0)
    collectors_str = f"{active}/{total_coll}"
    samples_str = f"{snap.get('sample_count', 0):,}"
    timing_str = _format_ago(snap.get("last_time", 0))
    dur = snap.get("last_duration", 0)
    if dur:
        timing_str += f" ({dur:.1f}s)"

    # Collector cards
    col_status = snap.get("collector_status", {})
    collector_cards = _build_collector_cards(col_status)

    # Filter table rows
    rows = snap.get("rows", [])
    if selected_cats:
        rows = [r for r in rows if r["category"] in selected_cats]
    if search:
        q = search.lower()
        rows = [r for r in rows
                if q in r["metric"].lower() or q in r["category"].lower()]

    # Charts
    cat_counts = snap.get("cat_counts", {})
    if selected_cats:
        cat_counts = {k: v for k, v in cat_counts.items() if k in selected_cats}
    cat_chart = _build_category_chart(cat_counts)

    coverage = snap.get("registry_coverage", {})
    reg_chart = _build_registry_chart(coverage)

    return (
        total_metrics,
        collectors_str,
        samples_str,
        timing_str,
        collector_cards,
        rows,
        cat_chart,
        reg_chart,
    )
