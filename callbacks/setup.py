"""Callbacks for the interactive setup / configuration page.

Handles:
- Loading current settings into form fields
- Showing/hiding SLURM vs Kubernetes fields
- Saving configuration to ``.env`` and reloading the settings module
- Running ``validate_settings()`` and displaying results
"""
from __future__ import annotations

import importlib
import os
import shutil
from datetime import datetime
from pathlib import Path

from dash import Input, Output, State, html

import settings
from app import app

# Path to the project root (same as settings._PROJECT_ROOT).
_PROJECT_ROOT = Path(settings._PROJECT_ROOT)

# ── Env-var mapping ──────────────────────────────────────────────────────
# Maps form field id → env-var name.
_FIELD_TO_ENV: dict[str, str] = {
    "setup-cluster-type": "HPC_CLUSTER_TYPE",
    "setup-omnia-core": "HPC_OMNIA_CORE",
    "setup-slurm-controller": "HPC_SLURM_CONTROLLER",
    "setup-ssh-timeout": "HPC_SSH_TIMEOUT",
    "setup-k8s-namespace": "HPC_K8S_NAMESPACE",
    "setup-k8s-context": "HPC_K8S_CONTEXT",
    "setup-k8s-image": "HPC_K8S_JOB_IMAGE",
    "setup-idrac-user": "IDRAC_USER",
    "setup-idrac-pass": "IDRAC_PASS",
    "setup-grafana-url": "HPC_GRAFANA_URL",
    "setup-prometheus-url": "HPC_PROMETHEUS_URL",
    "setup-exporter-url": "HPC_EXPORTER_URL",
    "setup-node-prefix": "HPC_NODE_PREFIX",
    "setup-outputs-dir": "HPC_OUTPUTS_DIR",
    "setup-bmc-inventory": "HPC_BMC_INVENTORY",
    "setup-log-level": "HPC_LOG_LEVEL",
}

# ── Settings attribute mapping ───────────────────────────────────────────
# Maps env-var name → settings module attribute name (for reading current values).
_ENV_TO_ATTR: dict[str, str] = {
    "HPC_CLUSTER_TYPE": "CLUSTER_TYPE",
    "HPC_OMNIA_CORE": "OMNIA_CORE",
    "HPC_SLURM_CONTROLLER": "SLURM_CONTROLLER",
    "HPC_SSH_TIMEOUT": "SSH_TIMEOUT",
    "HPC_K8S_NAMESPACE": "K8S_NAMESPACE",
    "HPC_K8S_CONTEXT": "K8S_CONTEXT",
    "HPC_K8S_JOB_IMAGE": "K8S_JOB_IMAGE",
    "IDRAC_USER": "IDRAC_USER",
    "IDRAC_PASS": "IDRAC_PASS",
    "HPC_GRAFANA_URL": "GRAFANA_URL",
    "HPC_PROMETHEUS_URL": "PROMETHEUS_URL",
    "HPC_EXPORTER_URL": "EXPORTER_URL",
    "HPC_NODE_PREFIX": "_NODE_PREFIX",
    "HPC_OUTPUTS_DIR": "OUTPUTS_DIR",
    "HPC_BMC_INVENTORY": "BMC_INVENTORY_FILE",
    "HPC_LOG_LEVEL": "LOG_LEVEL",
}


def _current_setting(env_var: str) -> str:
    """Read the current value of a setting from the settings module."""
    attr = _ENV_TO_ATTR.get(env_var, "")
    val = getattr(settings, attr, "")
    return str(val)


# ── Callback 1: Load current settings into form ─────────────────────────

_load_outputs = [
    Output("setup-omnia-core", "value"),
    Output("setup-slurm-controller", "value"),
    Output("setup-ssh-timeout", "value"),
    Output("setup-k8s-namespace", "value"),
    Output("setup-k8s-context", "value"),
    Output("setup-k8s-image", "value"),
    Output("setup-idrac-user", "value"),
    Output("setup-idrac-pass", "value"),
    Output("setup-grafana-url", "value"),
    Output("setup-prometheus-url", "value"),
    Output("setup-exporter-url", "value"),
    Output("setup-node-prefix", "value"),
    Output("setup-outputs-dir", "value"),
    Output("setup-bmc-inventory", "value"),
    Output("setup-log-level", "value"),
    Output("setup-current-config", "children"),
]

# Order must match _load_outputs (minus the last one which is the config display).
_LOAD_FIELDS = [
    "HPC_OMNIA_CORE",
    "HPC_SLURM_CONTROLLER",
    "HPC_SSH_TIMEOUT",
    "HPC_K8S_NAMESPACE",
    "HPC_K8S_CONTEXT",
    "HPC_K8S_JOB_IMAGE",
    "IDRAC_USER",
    "IDRAC_PASS",
    "HPC_GRAFANA_URL",
    "HPC_PROMETHEUS_URL",
    "HPC_EXPORTER_URL",
    "HPC_NODE_PREFIX",
    "HPC_OUTPUTS_DIR",
    "HPC_BMC_INVENTORY",
    "HPC_LOG_LEVEL",
]


def build_current_config_display() -> html.Div:
    """Build a read-only table showing all current setting values."""
    rows = []
    for env_var, attr in sorted(_ENV_TO_ATTR.items()):
        val = getattr(settings, attr, "")
        display_val = str(val)
        # Mask passwords
        if "PASS" in env_var and display_val:
            display_val = "••••••••"
        rows.append(
            html.Tr([
                html.Td(
                    html.Code(env_var),
                    style={
                        "padding": "6px 12px",
                        "color": "#4fc3f7",
                        "fontFamily": "monospace",
                    },
                ),
                html.Td(
                    display_val,
                    style={"padding": "6px 12px", "color": "#b0b0b0"},
                ),
            ])
        )
    return html.Table(
        [
            html.Thead(
                html.Tr([
                    html.Th("Variable", style={"padding": "6px 12px", "color": "#e0e0e0"}),
                    html.Th("Current Value", style={"padding": "6px 12px", "color": "#e0e0e0"}),
                ])
            ),
            html.Tbody(rows),
        ],
        style={
            "width": "100%",
            "borderCollapse": "collapse",
            "backgroundColor": "#0d1117",
            "borderRadius": "4px",
        },
    )


def load_current_config(style: dict | None) -> tuple:
    """Load current settings into form fields when the tab is shown."""
    values = []
    for env_var in _LOAD_FIELDS:
        val = _current_setting(env_var)
        values.append(val)
    values.append(build_current_config_display())
    return tuple(values)


app.callback(
    _load_outputs,
    Input("tab-setup", "style"),
)(load_current_config)


# ── Callback 2: Toggle SLURM vs K8s fields ──────────────────────────────

def toggle_cluster_fields(cluster_type: str) -> tuple[dict, dict]:
    """Show/hide SLURM and Kubernetes field sections based on cluster type."""
    show = {"display": "block"}
    hide = {"display": "none"}

    if cluster_type == "slurm":
        return show, hide
    if cluster_type == "kubernetes":
        return hide, show
    # standalone — hide both
    return hide, hide


app.callback(
    [Output("setup-slurm-section", "style"), Output("setup-k8s-section", "style")],
    Input("setup-cluster-type", "value"),
)(toggle_cluster_fields)


# ── Callback 3: Save configuration ──────────────────────────────────────

_save_states = [
    State("setup-cluster-type", "value"),
    State("setup-omnia-core", "value"),
    State("setup-slurm-controller", "value"),
    State("setup-ssh-timeout", "value"),
    State("setup-k8s-namespace", "value"),
    State("setup-k8s-context", "value"),
    State("setup-k8s-image", "value"),
    State("setup-idrac-user", "value"),
    State("setup-idrac-pass", "value"),
    State("setup-grafana-url", "value"),
    State("setup-prometheus-url", "value"),
    State("setup-exporter-url", "value"),
    State("setup-node-prefix", "value"),
    State("setup-outputs-dir", "value"),
    State("setup-bmc-inventory", "value"),
    State("setup-log-level", "value"),
]

# Field IDs in the same order as _save_states.
_SAVE_FIELD_IDS = [
    "setup-cluster-type",
    "setup-omnia-core",
    "setup-slurm-controller",
    "setup-ssh-timeout",
    "setup-k8s-namespace",
    "setup-k8s-context",
    "setup-k8s-image",
    "setup-idrac-user",
    "setup-idrac-pass",
    "setup-grafana-url",
    "setup-prometheus-url",
    "setup-exporter-url",
    "setup-node-prefix",
    "setup-outputs-dir",
    "setup-bmc-inventory",
    "setup-log-level",
]


def build_env_content(values: dict[str, str]) -> str:
    """Build the text content for a ``.env`` file from field values."""
    lines = [
        "# HPC Dashboard Configuration",
        f"# Generated at {datetime.now().isoformat(timespec='seconds')}",
        "",
    ]
    for field_id, val in values.items():
        env_var = _FIELD_TO_ENV.get(field_id)
        if env_var and val not in (None, ""):
            lines.append(f"{env_var}={val}")
    lines.append("")  # trailing newline
    return "\n".join(lines)


def save_config(
    n_clicks: int,
    *form_values: str,
) -> html.Div:
    """Write settings to .env file and reload the settings module."""
    try:
        # Build mapping of field_id → value
        values: dict[str, str] = {}
        for field_id, val in zip(_SAVE_FIELD_IDS, form_values):
            values[field_id] = val if val is not None else ""

        env_content = build_env_content(values)
        env_path = _PROJECT_ROOT / ".env"

        # Backup existing .env if it exists
        if env_path.exists():
            backup_path = env_path.parent / (
                ".env.backup." + datetime.now().strftime("%Y%m%d_%H%M%S")
            )
            shutil.copy2(str(env_path), str(backup_path))

        # Write .env
        env_path.write_text(env_content)

        # Update os.environ
        for field_id, val in values.items():
            env_var = _FIELD_TO_ENV.get(field_id)
            if env_var and val not in (None, ""):
                os.environ[env_var] = str(val)

        # Reload settings module
        importlib.reload(settings)

        return html.Div(
            "✓ Configuration saved successfully.",
            style={"color": "#2ecc71", "fontWeight": "bold"},
        )
    except Exception as exc:
        return html.Div(
            f"✗ Error saving configuration: {exc}",
            style={"color": "#ff6b6b", "fontWeight": "bold"},
        )


app.callback(
    Output("setup-save-status", "children"),
    Input("btn-save-config", "n_clicks"),
    _save_states,
    prevent_initial_call=True,
)(save_config)


# ── Callback 4: Validate configuration ──────────────────────────────────

def validate_config(n_clicks: int) -> html.Div:
    """Run ``validate_settings()`` and show results."""
    try:
        issues = settings.validate_settings()
        if not issues:
            return html.Div(
                "✓ All settings look good!",
                style={"color": "#2ecc71", "fontWeight": "bold"},
            )

        items = [
            html.Li(issue, style={"color": "#ff6b6b", "marginBottom": "4px"})
            for issue in issues
        ]
        return html.Div([
            html.Span(
                f"⚠ {len(issues)} issue(s) found:",
                style={"color": "#f39c12", "fontWeight": "bold"},
            ),
            html.Ul(items, style={"marginTop": "8px"}),
        ])
    except Exception as exc:
        return html.Div(
            f"✗ Validation error: {exc}",
            style={"color": "#ff6b6b", "fontWeight": "bold"},
        )


app.callback(
    Output("setup-validation-results", "children"),
    Input("btn-validate-config", "n_clicks"),
    prevent_initial_call=True,
)(validate_config)
