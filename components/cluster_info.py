"""Dynamic cluster information display component.

Shows the current cluster type, connection status, and key metrics
in the header area. Adapts based on the configured provider.
"""
from __future__ import annotations

import logging
from typing import Any

from dash import html

logger = logging.getLogger(__name__)


def build_cluster_badge() -> html.Div:
    """Build a cluster type badge for the header."""
    cluster_type, cluster_name = _get_cluster_info()

    color_map = {
        "slurm": "#2ecc71",
        "kubernetes": "#3498db",
        "standalone": "#95a5a6",
    }
    color = color_map.get(cluster_type, "#95a5a6")

    return html.Div(
        children=[
            html.Span(
                cluster_name,
                style={
                    "backgroundColor": color,
                    "color": "white",
                    "padding": "4px 12px",
                    "borderRadius": "12px",
                    "fontSize": "12px",
                    "fontWeight": "bold",
                    "textTransform": "uppercase",
                    "letterSpacing": "0.5px",
                },
            ),
        ],
        id="cluster-badge",
        style={"display": "inline-block", "marginLeft": "12px"},
    )


def build_cluster_info_panel() -> html.Div:
    """Build a detailed cluster info panel."""
    cluster_type, cluster_name = _get_cluster_info()

    items = [
        _info_row("Type", cluster_name),
        _info_row("Status", "Checking...", id="cluster-status-value"),
    ]

    if cluster_type == "slurm":
        items.extend([
            _info_row("Controller", _get_setting("SLURM_CONTROLLER", "Not configured")),
            _info_row("Remote Dir", _get_setting("SLURM_REMOTE_DIR", "/root/slurm_jobs")),
        ])
    elif cluster_type in ("kubernetes", "k8s"):
        items.extend([
            _info_row("Namespace", _get_setting("K8S_NAMESPACE", "default")),
            _info_row("Context", _get_setting("K8S_CONTEXT", "current")),
        ])

    return html.Div(
        children=[
            html.H4(
                "Cluster Configuration",
                style={"margin": "0 0 12px 0", "color": "#e0e0e0"},
            ),
            html.Div(items),
        ],
        id="cluster-info-panel",
        style={
            "backgroundColor": "#1a1a2e",
            "padding": "16px",
            "borderRadius": "8px",
            "marginBottom": "16px",
        },
    )


def _info_row(label: str, value: str, id: str = "") -> html.Div:
    """Build a label: value row."""
    value_props: dict[str, Any] = {
        "style": {"color": "#a0a0a0", "fontSize": "13px"},
    }
    if id:
        value_props["id"] = id

    return html.Div(
        children=[
            html.Span(
                f"{label}: ",
                style={
                    "color": "#808080",
                    "fontSize": "13px",
                    "fontWeight": "bold",
                },
            ),
            html.Span(value, **value_props),
        ],
        style={"marginBottom": "4px"},
    )


def _get_cluster_info() -> tuple[str, str]:
    """Get cluster type and display name."""
    try:
        from providers.factory import get_provider

        provider = get_provider()
        return provider.cluster_type.value, provider.name
    except Exception:
        import os

        ct = os.environ.get("HPC_CLUSTER_TYPE", "slurm")
        names = {
            "slurm": "SLURM",
            "kubernetes": "Kubernetes",
            "k8s": "Kubernetes",
            "standalone": "Standalone",
        }
        return ct, names.get(ct, ct.title())


def _get_setting(name: str, default: str = "") -> str:
    """Safely get a setting value."""
    try:
        import settings

        return str(getattr(settings, name, default))
    except Exception:
        return default
