"""
Reusable UI helper components and Plotly figure factories.
"""

from __future__ import annotations

import re
from typing import Any

import dash_bootstrap_components as dbc
import plotly.graph_objs as go
from dash import dcc, html

from config import (
    ACCENT,
    CARD_BORDER,
    NV_CARD_STYLE,
    NV_HEADER_STYLE,
)

# ── Skeleton loading placeholder ────────────────────────────────

def skeleton_loading(message: str = "Loading...", bar_color: str = "",
                     num_lines: int = 4, show_chart: bool = True) -> html.Div:
    """Return a shimmer skeleton loading placeholder."""
    items: list[Any] = [
        html.Div([
            html.Span("", className="live-dot"),
            html.Span(message, className="loading-status",
                      style={"color": "#8da8c4", "fontSize": "0.85rem"}),
        ], style={"marginBottom": "10px"}),
        html.Div(className=f"progress-bar-animated {bar_color}"),
    ]
    for i in range(num_lines):
        w: str = f"{65 + (i * 7) % 30}%"
        items.append(html.Div(className="skeleton-line", style={"width": w}))
    if show_chart:
        items.append(html.Div(className="skeleton-chart", style={"marginTop": "12px"}))
    return html.Div(items)


def skeleton_fig(height: int = 280) -> go.Figure:
    """Return an empty Plotly figure styled as a loading placeholder."""
    fig: go.Figure = go.Figure()
    fig.update_layout(
        template="plotly_dark", height=height,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        xaxis=dict(visible=False), yaxis=dict(visible=False),
        annotations=[{
            "text": "⏳ Waiting for data...",
            "xref": "paper", "yref": "paper",
            "x": 0.5, "y": 0.5, "showarrow": False,
            "font": {"size": 14, "color": "#3d5a78"},
        }],
    )
    return fig


# ── Empty figure factory ─────────────────────────────────────────

def empty_fig(title: str = "No Data Available", height: int = 250) -> go.Figure:
    """Return a styled empty Plotly figure."""
    fig: go.Figure = go.Figure()
    fig.update_layout(
        template="plotly_dark", height=height, title=title,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        annotations=[{
            "text": "No data available",
            "xref": "paper", "yref": "paper",
            "x": 0.5, "y": 0.5, "showarrow": False,
            "font": {"size": 15, "color": "#3d5a78"},
        }],
    )
    return fig


# ── Status / flag badge helpers ──────────────────────────────────

def status_badge(state: str) -> dbc.Badge:
    if state == "OK":
        return dbc.Badge("OK", color="success", className="ms-1")
    elif state == "WARN":
        return dbc.Badge("WARN", color="warning", className="ms-1")
    return dbc.Badge(state, color="danger", className="ms-1")


def flag_badges(flags: list[str]) -> list[dbc.Badge]:
    badges: list[dbc.Badge] = []
    color_map: dict[str, str] = {
        "slurmd!=active":    "danger",
        "scheduler!=active": "danger",
        "net_link_down":     "warning",
        "gpu_error":         "danger",
        "disk_smart":        "danger",
        "ntp_offset_high":   "warning",
    }
    for f in flags:
        badges.append(dbc.Badge(f, color=color_map.get(f, "secondary"), className="me-1"))
    return badges if badges else [dbc.Badge("None", color="success")]


# ── Page-level banner ────────────────────────────────────────────

def page_banner(title: str, description: str, icon: str = "❖",
                icon_color: str | None = None, meta: str | None = None) -> html.Div:
    """AWS-style per-tab page title banner with optional meta text."""
    ic: str = icon_color or ACCENT
    return html.Div([
        html.Div([
            html.Div([
                html.Span(icon, style={"color": ic, "fontSize": "1.15rem",
                                       "marginRight": "10px", "verticalAlign": "middle"}),
                html.Span(title, style={"fontSize": "1.15rem", "fontWeight": "700",
                                        "color": "#e8eaed", "verticalAlign": "middle"}),
            ], style={"marginBottom": "3px"}),
            html.Div(description,
                     style={"fontSize": "0.78rem", "color": "#4a6480",
                            "marginLeft": "25px"}),
        ]),
        html.Div(meta or "",
                 style={"fontSize": "0.75rem", "color": "#3d5a78",
                        "marginLeft": "auto", "alignSelf": "center"}),
    ], style={
        "display": "flex", "justifyContent": "space-between", "alignItems": "flex-start",
        "padding": "12px 16px", "marginBottom": "16px",
        "backgroundColor": "#162231",
        "border": f"1px solid {CARD_BORDER}",
        "borderLeft": f"3px solid {ic}",
        "borderRadius": "6px",
    })


# ── AI text renderer ─────────────────────────────────────────────

def render_ai_text(text: str | None) -> html.Div | html.P:
    """Render LLM text as styled bullet points with staggered fade-in animation."""
    if not text:
        return html.P("No prediction available.", className="text-muted")

    elements: list[html.Div] = []
    delay_idx: int = 0
    for line in text.split("\n"):
        stripped: str = line.strip()
        if not stripped:
            continue
        cleaned: str = re.sub(r'^[\d]+[\.\)]\s*', '', stripped)
        if cleaned.startswith("- ") or cleaned.startswith("* "):
            cleaned = cleaned[2:]
        if not cleaned:
            continue

        elements.append(html.Div([
            html.Span("▸ ", style={"color": ACCENT, "fontWeight": "bold",
                                    "marginRight": "4px"}),
            html.Span(cleaned, style={"color": "#c8d4e0"}),
        ], className="ai-stream-line",
           style={"marginBottom": "6px", "lineHeight": "1.5",
                  "fontSize": "0.83rem",
                  "animationDelay": f"{delay_idx * 0.15}s"})
        )
        delay_idx += 1

    return html.Div(elements, className="ai-stream") if elements else html.P(text, className="text-muted")


# ── Reusable layout component helpers ────────────────────────────

def chart_card(title: str, graph_id: str, height: int | None = None,
               config: dict[str, Any] | None = None,
               accent_color: str | None = None) -> dbc.Card:
    """Reusable Card with CardHeader + Graph."""
    style: dict[str, Any] = dict(NV_CARD_STYLE)
    if accent_color:
        style["borderLeft"] = f"3px solid {accent_color}"
    graph_config: dict[str, Any] = config or {"displayModeBar": False}
    graph_kwargs: dict[str, Any] = {"id": graph_id, "config": graph_config}
    if height:
        graph_kwargs["style"] = {"height": f"{height}px"}
    return dbc.Card([
        dbc.CardHeader(title, style=NV_HEADER_STYLE),
        dbc.CardBody([dcc.Graph(**graph_kwargs)], style={"padding": "4px"}),
    ], style=style)


def content_card(title: str, body_id: str, max_height: int | None = None,
                 accent_color: str | None = None, padding: str = "12px") -> dbc.Card:
    """Reusable Card with CardHeader + CardBody (no graph)."""
    style: dict[str, Any] = dict(NV_CARD_STYLE)
    if accent_color:
        style["borderLeft"] = f"3px solid {accent_color}"
    body_style: dict[str, str] = {"padding": padding}
    if max_height:
        body_style["maxHeight"] = f"{max_height}px"
        body_style["overflowY"] = "auto"
    return dbc.Card([
        dbc.CardHeader(title, style=NV_HEADER_STYLE),
        dbc.CardBody(id=body_id, style=body_style),
    ], style=style)


DROPDOWN_STYLE: dict[str, str] = {
    "backgroundColor": "#192537",
    "color": "#d1d9e2",
    "border": "1px solid #213a52",
}


def styled_dropdown(id: str, options: list[dict[str, str]] | None = None,
                    value: str | None = None, placeholder: str | None = None,
                    clearable: bool = True, multi: bool = False, **kwargs: Any) -> dcc.Dropdown:
    """Create a consistently styled Dropdown."""
    return dcc.Dropdown(
        id=id,
        options=options or [],
        value=value,
        placeholder=placeholder,
        clearable=clearable,
        multi=multi,
        style=DROPDOWN_STYLE,
        **kwargs,
    )


def action_bar(*buttons_and_controls: Any, className: str = "mb-3") -> dbc.Row:
    """Row of action buttons and controls, consistently styled."""
    cols: list[dbc.Col] = []
    for item in buttons_and_controls:
        cols.append(dbc.Col(item, width="auto", className="d-flex align-items-center"))
    return dbc.Row(cols, className=className, align="center")
