"""Setup and configuration page layout.

Interactive configuration form that allows users to edit settings,
save to ``.env``, and reload configuration at runtime.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

import settings
from layouts.bmc_config import build_bmc_config_section

# ---------------------------------------------------------------------------
# Style constants — dark theme matching the rest of the dashboard
# ---------------------------------------------------------------------------
_INPUT_STYLE = {
    "backgroundColor": "#0d1117",
    "color": "#e0e0e0",
    "border": "1px solid #2a3a4a",
    "borderRadius": "4px",
}

_CARD_STYLE = {
    "backgroundColor": "#1a1a2e",
    "padding": "16px",
    "borderRadius": "8px",
    "marginBottom": "12px",
}

_SECTION_HEADER = {"color": "#4fc3f7", "marginBottom": "12px"}

_LABEL_STYLE = {"color": "#b0b0b0", "fontSize": "13px", "marginBottom": "2px"}

_ENV_HINT_STYLE = {
    "color": "#4a5568",
    "fontSize": "11px",
    "fontFamily": "monospace",
}

_TABLE_STYLE = {"width": "100%", "borderCollapse": "collapse", "marginBottom": "24px"}


# ---------------------------------------------------------------------------
# Backward-compatible helpers (used by tests and env-var reference section)
# ---------------------------------------------------------------------------

def _env_var_row(
    var: str, description: str, example: str, required: bool = False,
) -> html.Tr:
    """Build a table row for an environment variable."""
    return html.Tr([
        html.Td(
            html.Code(var),
            style={
                "fontFamily": "monospace",
                "padding": "8px",
                "color": "#4fc3f7",
            },
        ),
        html.Td(description, style={"padding": "8px", "color": "#b0b0b0"}),
        html.Td(
            html.Code(example),
            style={
                "fontFamily": "monospace",
                "padding": "8px",
                "color": "#a0a0a0",
            },
        ),
        html.Td(
            "Required" if required else "Optional",
            style={
                "padding": "8px",
                "color": "#ff6b6b" if required else "#a0a0a0",
                "fontWeight": "bold" if required else "normal",
            },
        ),
    ])


def _table_header() -> html.Thead:
    """Build a standard table header row."""
    return html.Thead(html.Tr([
        html.Th(
            "Variable",
            style={"padding": "8px", "color": "#e0e0e0", "textAlign": "left"},
        ),
        html.Th(
            "Description",
            style={"padding": "8px", "color": "#e0e0e0", "textAlign": "left"},
        ),
        html.Th(
            "Example",
            style={"padding": "8px", "color": "#e0e0e0", "textAlign": "left"},
        ),
        html.Th(
            "Status",
            style={"padding": "8px", "color": "#e0e0e0", "textAlign": "left"},
        ),
    ]))


# ---------------------------------------------------------------------------
# Helper — labelled input row
# ---------------------------------------------------------------------------

def _form_group(
    label: str, component: object, env_var: str | None = None,
) -> dbc.Row:
    """Return a row with a label, optional env-var hint, and an input component."""
    label_children: list = [dbc.Label(label, style=_LABEL_STYLE)]
    if env_var:
        label_children.append(
            html.Span(env_var, style=_ENV_HINT_STYLE),
        )
    return dbc.Row(
        [
            dbc.Col(html.Div(label_children), width=4),
            dbc.Col(component, width=8),
        ],
        className="mb-3",
    )


# ---------------------------------------------------------------------------
# Section 1: Cluster Type Selector  (radio buttons)
# ---------------------------------------------------------------------------

_cluster_selector = html.Div(
    [
        html.H3("1. Cluster Type", style=_SECTION_HEADER),
        html.Span("HPC_CLUSTER_TYPE", style=_ENV_HINT_STYLE),
        dbc.RadioItems(
            id="setup-cluster-type",
            options=[
                {"label": "SLURM", "value": "slurm"},
                {"label": "Kubernetes", "value": "kubernetes"},
                {"label": "Standalone", "value": "standalone"},
            ],
            value=settings.CLUSTER_TYPE,
            inline=True,
            style={"color": "#e0e0e0", "marginTop": "8px"},
            labelStyle={"marginRight": "24px"},
        ),
    ],
    style=_CARD_STYLE,
)


# ---------------------------------------------------------------------------
# Section 2: Core Settings Form — Accordion sections
# ---------------------------------------------------------------------------

_connection_settings = dbc.AccordionItem(
    title="Connection Settings",
    children=html.Div(
        [
            _form_group(
                "Head Node / Omnia Core IP",
                dcc.Input(
                    id="setup-omnia-core",
                    type="text",
                    placeholder="e.g. 10.0.0.1",
                    style=_INPUT_STYLE,
                    className="w-100",
                ),
                env_var="HPC_OMNIA_CORE",
            ),
            html.Div(
                id="setup-slurm-section",
                children=[
                    _form_group(
                        "SLURM Controller",
                        dcc.Input(
                            id="setup-slurm-controller",
                            type="text",
                            placeholder="root@10.0.0.1",
                            style=_INPUT_STYLE,
                            className="w-100",
                        ),
                        env_var="HPC_SLURM_CONTROLLER",
                    ),
                ],
            ),
            _form_group(
                "SSH Timeout (seconds)",
                dcc.Input(
                    id="setup-ssh-timeout",
                    type="number",
                    value=settings.SSH_TIMEOUT,
                    style=_INPUT_STYLE,
                    className="w-100",
                ),
                env_var="HPC_SSH_TIMEOUT",
            ),
        ],
    ),
)

_kubernetes_settings = dbc.AccordionItem(
    title="Kubernetes Settings",
    children=html.Div(
        id="setup-k8s-section",
        children=[
            _form_group(
                "Namespace",
                dcc.Input(
                    id="setup-k8s-namespace",
                    type="text",
                    placeholder="e.g. hpc-workloads",
                    style=_INPUT_STYLE,
                    className="w-100",
                ),
                env_var="HPC_K8S_NAMESPACE",
            ),
            _form_group(
                "Context",
                dcc.Input(
                    id="setup-k8s-context",
                    type="text",
                    placeholder="e.g. my-cluster",
                    style=_INPUT_STYLE,
                    className="w-100",
                ),
                env_var="HPC_K8S_CONTEXT",
            ),
            _form_group(
                "Job Image",
                dcc.Input(
                    id="setup-k8s-image",
                    type="text",
                    placeholder="e.g. ubuntu:22.04",
                    style=_INPUT_STYLE,
                    className="w-100",
                ),
                env_var="HPC_K8S_JOB_IMAGE",
            ),
        ],
    ),
)

_credentials_settings = dbc.AccordionItem(
    title="Credentials",
    children=html.Div(
        [
            _form_group(
                "iDRAC Username",
                dcc.Input(
                    id="setup-idrac-user",
                    type="text",
                    style=_INPUT_STYLE,
                    className="w-100",
                ),
                env_var="IDRAC_USER",
            ),
            _form_group(
                "iDRAC Password",
                dcc.Input(
                    id="setup-idrac-pass",
                    type="password",
                    style=_INPUT_STYLE,
                    className="w-100",
                ),
                env_var="IDRAC_PASS",
            ),
        ],
    ),
)

_monitoring_settings = dbc.AccordionItem(
    title="Monitoring URLs",
    children=html.Div(
        [
            _form_group(
                "Grafana URL",
                dcc.Input(
                    id="setup-grafana-url",
                    type="text",
                    placeholder="http://localhost:3000",
                    style=_INPUT_STYLE,
                    className="w-100",
                ),
                env_var="HPC_GRAFANA_URL",
            ),
            _form_group(
                "Prometheus URL",
                dcc.Input(
                    id="setup-prometheus-url",
                    type="text",
                    placeholder="http://localhost:9090",
                    style=_INPUT_STYLE,
                    className="w-100",
                ),
                env_var="HPC_PROMETHEUS_URL",
            ),
            _form_group(
                "Exporter URL",
                dcc.Input(
                    id="setup-exporter-url",
                    type="text",
                    placeholder="http://localhost:9101",
                    style=_INPUT_STYLE,
                    className="w-100",
                ),
                env_var="HPC_EXPORTER_URL",
            ),
        ],
    ),
)

_advanced_settings = dbc.AccordionItem(
    title="Advanced",
    children=html.Div(
        [
            _form_group(
                "Node Prefix",
                dcc.Input(
                    id="setup-node-prefix",
                    type="text",
                    placeholder="e.g. lmslurmnode",
                    style=_INPUT_STYLE,
                    className="w-100",
                ),
                env_var="HPC_NODE_PREFIX",
            ),
            _form_group(
                "Outputs Directory",
                dcc.Input(
                    id="setup-outputs-dir",
                    type="text",
                    placeholder="e.g. ./outputs",
                    style=_INPUT_STYLE,
                    className="w-100",
                ),
                env_var="HPC_OUTPUTS_DIR",
            ),
            _form_group(
                "BMC Inventory File",
                dcc.Input(
                    id="setup-bmc-inventory",
                    type="text",
                    placeholder="e.g. pxefile/bmc_inventory.csv",
                    style=_INPUT_STYLE,
                    className="w-100",
                ),
                env_var="HPC_BMC_INVENTORY",
            ),
            _form_group(
                "Log Level",
                dcc.Dropdown(
                    id="setup-log-level",
                    options=[
                        {"label": lvl, "value": lvl}
                        for lvl in ["DEBUG", "INFO", "WARNING", "ERROR"]
                    ],
                    value=settings.LOG_LEVEL,
                    style={
                        "backgroundColor": "#0d1117",
                        "color": "#e0e0e0",
                    },
                    className="w-100",
                ),
                env_var="HPC_LOG_LEVEL",
            ),
        ],
    ),
)

_settings_accordion = html.Div(
    [
        html.H3("2. Configure Settings", style=_SECTION_HEADER),
        dbc.Accordion(
            [
                _connection_settings,
                _kubernetes_settings,
                _credentials_settings,
                _monitoring_settings,
                _advanced_settings,
            ],
            start_collapsed=True,
            flush=True,
        ),
    ],
    style={**_CARD_STYLE, "marginTop": "16px"},
)


# ---------------------------------------------------------------------------
# Section 3: Buttons
# ---------------------------------------------------------------------------

_action_buttons = html.Div(
    [
        html.H3("4. Apply", style=_SECTION_HEADER),
        dbc.ButtonGroup(
            [
                dbc.Button(
                    "Save Configuration",
                    id="btn-save-config",
                    color="primary",
                    className="me-2",
                ),
                dbc.Button(
                    "Validate Configuration",
                    id="btn-validate-config",
                    color="info",
                    outline=True,
                ),
            ],
        ),
        html.Div(id="setup-save-status", className="mt-3"),
        html.Div(id="setup-validation-results", className="mt-3"),
    ],
    style={**_CARD_STYLE, "marginTop": "16px"},
)


# ---------------------------------------------------------------------------
# Section 4: Current Configuration Display
# ---------------------------------------------------------------------------

_current_config = html.Div(
    [
        html.H3("5. Current Configuration", style=_SECTION_HEADER),
        html.Div(id="setup-current-config"),
    ],
    style={**_CARD_STYLE, "marginTop": "16px"},
)


# ---------------------------------------------------------------------------
# Root layout
# ---------------------------------------------------------------------------

setup_layout = html.Div(
    id="tab-setup",
    children=[
        html.H2(
            "Cluster Configuration",
            style={"color": "#e0e0e0", "marginBottom": "24px"},
        ),
        _cluster_selector,
        _settings_accordion,
        build_bmc_config_section(),
        _action_buttons,
        _current_config,
    ],
    style={"padding": "24px", "maxWidth": "900px", "display": "none"},
)
