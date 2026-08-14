"""BMC/iDRAC configuration form component.

Provides a table-style form for adding, editing, and removing BMC entries.
Used within the Setup page.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

_INPUT_STYLE = {
    "backgroundColor": "#0d1117",
    "color": "#e0e0e0",
    "border": "1px solid #2a3a4a",
    "borderRadius": "4px",
    "width": "100%",
    "padding": "4px 8px",
    "fontSize": "0.85rem",
}

_CELL_STYLE = {"padding": "4px 6px", "verticalAlign": "middle"}


def _bmc_row(
    idx: int,
    ip: str = "",
    hostname: str = "",
    profile: str = "slurm_node_x86_64",
    group: str = "",
) -> html.Tr:
    """Build one editable row for the BMC table."""
    return html.Tr(
        [
            html.Td(
                dcc.Input(
                    id={"type": "bmc-ip", "index": idx},
                    type="text",
                    value=ip,
                    placeholder="e.g. 10.0.0.1",
                    style=_INPUT_STYLE,
                ),
                style=_CELL_STYLE,
            ),
            html.Td(
                dcc.Input(
                    id={"type": "bmc-hostname", "index": idx},
                    type="text",
                    value=hostname,
                    placeholder="e.g. node01",
                    style=_INPUT_STYLE,
                ),
                style=_CELL_STYLE,
            ),
            html.Td(
                dcc.Dropdown(
                    id={"type": "bmc-profile", "index": idx},
                    options=[
                        {"label": "SLURM Node", "value": "slurm_node_x86_64"},
                        {"label": "SLURM Controller", "value": "slurm_control_node_x86_64"},
                        {"label": "K8s Node", "value": "service_kube_node_x86_64"},
                        {"label": "K8s Control Plane", "value": "service_kube_control_plane_x86_64"},
                        {"label": "Login Node", "value": "login_node_x86_64"},
                        {"label": "Compiler Node", "value": "login_compiler_node_x86_64"},
                    ],
                    value=profile,
                    clearable=False,
                    style={
                        "backgroundColor": "#0d1117",
                        "color": "#e0e0e0",
                        "fontSize": "0.85rem",
                    },
                ),
                style={**_CELL_STYLE, "minWidth": "160px"},
            ),
            html.Td(
                dcc.Input(
                    id={"type": "bmc-group", "index": idx},
                    type="text",
                    value=group,
                    placeholder="e.g. group1",
                    style=_INPUT_STYLE,
                ),
                style=_CELL_STYLE,
            ),
            html.Td(
                dbc.Button(
                    "\u00d7",
                    id={"type": "bmc-remove", "index": idx},
                    color="danger",
                    size="sm",
                    outline=True,
                    style={"padding": "2px 8px"},
                ),
                style={**_CELL_STYLE, "width": "40px"},
            ),
        ],
        id={"type": "bmc-row", "index": idx},
    )


def _build_quick_add_section() -> html.Div:
    """Build the Quick Add subsection for bulk iDRAC IP entry."""
    return html.Div(
        [
            html.H5(
                "Quick Add iDRAC IPs",
                style={"color": "#e0e0e0", "marginBottom": "8px"},
            ),
            # ── Method 1: Paste multiple IPs ──
            html.Div(
                [
                    html.Label(
                        "Paste IPs (one per line, comma-separated, or space-separated):",
                        style={"color": "#b0b0b0", "fontSize": "13px", "marginBottom": "4px"},
                    ),
                    dcc.Textarea(
                        id="bmc-bulk-ips",
                        placeholder=(
                            "10.0.0.1\n10.0.0.2\n10.0.0.3\n\n"
                            "or: 10.0.0.1, 10.0.0.2, 10.0.0.3"
                        ),
                        style={
                            "width": "100%",
                            "height": "100px",
                            "backgroundColor": "#0d1117",
                            "color": "#e0e0e0",
                            "border": "1px solid #2a3a4a",
                            "borderRadius": "4px",
                            "fontFamily": "monospace",
                            "fontSize": "0.85rem",
                            "padding": "8px",
                        },
                    ),
                    dbc.Button(
                        "Add Pasted IPs",
                        id="btn-bulk-add-ips",
                        color="primary",
                        size="sm",
                        style={"marginTop": "6px"},
                    ),
                ],
                style={"marginBottom": "16px"},
            ),
            # ── Method 2: IP range generator ──
            html.Div(
                [
                    html.Label(
                        "Generate IP range:",
                        style={"color": "#b0b0b0", "fontSize": "13px", "marginBottom": "4px"},
                    ),
                    html.Div(
                        [
                            dcc.Input(
                                id="bmc-range-base",
                                type="text",
                                placeholder="Base: 10.44.7",
                                style={**_INPUT_STYLE, "width": "140px", "display": "inline-block"},
                            ),
                            html.Span(
                                " . ",
                                style={"color": "#e0e0e0", "margin": "0 4px", "fontSize": "1.1rem"},
                            ),
                            dcc.Input(
                                id="bmc-range-start",
                                type="number",
                                placeholder="Start",
                                min=0,
                                max=255,
                                style={**_INPUT_STYLE, "width": "80px", "display": "inline-block"},
                            ),
                            html.Span(
                                "  -  ",
                                style={"color": "#e0e0e0", "margin": "0 6px"},
                            ),
                            dcc.Input(
                                id="bmc-range-end",
                                type="number",
                                placeholder="End",
                                min=0,
                                max=255,
                                style={**_INPUT_STYLE, "width": "80px", "display": "inline-block"},
                            ),
                            dbc.Button(
                                "Generate Range",
                                id="btn-range-add-ips",
                                color="primary",
                                size="sm",
                                style={"marginLeft": "12px"},
                            ),
                        ],
                        style={"display": "flex", "alignItems": "center", "flexWrap": "wrap", "gap": "4px"},
                    ),
                ],
                style={"marginBottom": "12px"},
            ),
            # Status display for quick-add operations
            html.Div(id="bmc-quick-add-status"),
        ],
        style={
            "backgroundColor": "#1a1a2e",
            "borderRadius": "8px",
            "padding": "16px",
            "marginBottom": "16px",
        },
    )


def build_bmc_config_section() -> html.Div:
    """Build the BMC configuration section for the setup page."""
    header_style = {
        "padding": "8px",
        "color": "#e0e0e0",
        "textAlign": "left",
        "fontSize": "0.85rem",
    }

    return html.Div(
        [
            html.H3(
                "3. BMC / iDRAC Inventory",
                style={"color": "#4fc3f7", "marginTop": "32px"},
            ),
            html.P(
                "Add the BMC (iDRAC) IP addresses for your compute nodes. "
                "These are used for firmware checks, BIOS validation, and PXE boot configuration.",
                style={"color": "#b0b0b0", "fontSize": "13px"},
            ),
            # Quick Add section for bulk entry
            _build_quick_add_section(),
            # BMC table
            html.Div(
                [
                    html.Table(
                        [
                            html.Thead(
                                html.Tr(
                                    [
                                        html.Th("BMC IP Address", style=header_style),
                                        html.Th("Hostname", style=header_style),
                                        html.Th("Profile", style=header_style),
                                        html.Th("Group", style=header_style),
                                        html.Th("", style={**header_style, "width": "40px"}),
                                    ]
                                )
                            ),
                            html.Tbody(id="bmc-table-body", children=[]),
                        ],
                        style={"width": "100%", "borderCollapse": "collapse"},
                    ),
                ],
                style={
                    "backgroundColor": "#1a1a2e",
                    "borderRadius": "8px",
                    "padding": "12px",
                    "marginBottom": "16px",
                },
            ),
            # Buttons row
            html.Div(
                [
                    dbc.Button(
                        "+ Add Node",
                        id="btn-add-bmc-row",
                        color="primary",
                        size="sm",
                        outline=True,
                        style={"marginRight": "8px"},
                    ),
                    dbc.Button(
                        "Load from CSV",
                        id="btn-load-bmc-csv",
                        color="secondary",
                        size="sm",
                        outline=True,
                        style={"marginRight": "8px"},
                    ),
                    dbc.Button(
                        "Validate BMCs",
                        id="btn-validate-bmcs",
                        color="info",
                        size="sm",
                        outline=True,
                        style={"marginRight": "8px"},
                    ),
                    dbc.Button(
                        "Save to CSV",
                        id="btn-save-bmc-csv",
                        color="success",
                        size="sm",
                        style={"marginRight": "8px"},
                    ),
                ],
                style={"marginBottom": "12px"},
            ),
            # Status display
            html.Div(id="bmc-config-status", style={"marginBottom": "16px"}),
            # Validation results
            html.Div(id="bmc-validation-results"),
            # Hidden stores for BMC data
            dcc.Store(id="bmc-data-store", data=[]),
            dcc.Store(id="bmc-row-counter", data=0),
        ],
        id="bmc-config-section",
    )
