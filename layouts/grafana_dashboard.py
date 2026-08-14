"""
Dashboard layout for the Grafana Monitoring tab.
Embeds the Grafana dashboard in an iframe and provides direct links.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import html

from components.ui_helpers import page_banner
from config import ACCENT, CARD_BORDER, NV_CARD_STYLE, NV_HEADER_STYLE
from settings import _PROJECT_ROOT, EXPORTER_URL, GRAFANA_ADMIN_PASS, GRAFANA_URL, PROMETHEUS_URL

# Default Grafana URL — overridable via the input field
_DEFAULT_GRAFANA_URL = GRAFANA_URL
_DASHBOARD_PATH = "/d/hpc-cluster-overview/hpc-cluster-overview?orgId=1&kiosk"

tab_grafana = html.Div(
    id="tab-grafana",
    style={"display": "none"},
    children=[
        page_banner(
            title="Grafana Monitoring Dashboard",
            description=(
                "Live cluster telemetry via Prometheus + Grafana. "
                "Health metrics, node resources, and benchmark results "
                "are exported by the HPC metrics exporter and visualised below."
            ),
            icon="◉", icon_color="#FF6600",
        ),

        # URL config bar
        dbc.Card([
            dbc.CardBody([
                dbc.Row([
                    dbc.Col([
                        html.Label("Grafana URL:",
                                   style={"color": "#ccc", "marginRight": "8px",
                                          "fontSize": "0.82rem"}),
                        dbc.Input(
                            id="grafana-url-input",
                            type="text",
                            value=_DEFAULT_GRAFANA_URL,
                            placeholder="http://hostname:3000",
                            style={"backgroundColor": "#1b2f44", "color": "#e8eaed",
                                   "border": f"1px solid {CARD_BORDER}",
                                   "fontSize": "0.82rem", "maxWidth": "350px"},
                        ),
                    ], width="auto", className="d-flex align-items-center"),
                    dbc.Col([
                        dbc.Button(
                            "Reload", id="btn-grafana-reload", size="sm",
                            className="me-2",
                            style={"backgroundColor": ACCENT, "border": "none",
                                   "fontWeight": "600"},
                        ),
                        dbc.Button(
                            "Open in New Tab", id="btn-grafana-newtab", size="sm",
                            style={"backgroundColor": "#36A2EB", "border": "none",
                                   "fontWeight": "600"},
                        ),
                    ], width="auto"),
                    dbc.Col([
                        html.Div(id="grafana-status",
                                 style={"color": "#4a6480", "fontSize": "0.78rem"}),
                    ], width="auto", className="ms-auto d-flex align-items-center"),
                ], className="g-2 align-items-center"),
            ]),
        ], style={**NV_CARD_STYLE, "marginBottom": "12px"}),

        # Quick links
        dbc.Card([
            dbc.CardHeader(
                html.Div("Quick Links", style=NV_HEADER_STYLE),
                style={"padding": "0"},
            ),
            dbc.CardBody([
                dbc.Row([
                    dbc.Col(html.A(
                        "Cluster Overview Dashboard",
                        id="link-grafana-dashboard",
                        href=f"{_DEFAULT_GRAFANA_URL}/d/hpc-cluster-overview",
                        target="_blank",
                        style={"color": ACCENT, "fontSize": "0.82rem"},
                    ), width="auto"),
                    dbc.Col(html.A(
                        "Prometheus Targets",
                        id="link-prometheus",
                        href=f"{PROMETHEUS_URL}/targets",
                        target="_blank",
                        style={"color": "#36A2EB", "fontSize": "0.82rem"},
                    ), width="auto"),
                    dbc.Col(html.A(
                        "Metrics Exporter",
                        id="link-exporter",
                        href=f"{EXPORTER_URL}/metrics",
                        target="_blank",
                        style={"color": "#4BC0C0", "fontSize": "0.82rem"},
                    ), width="auto"),
                    dbc.Col(html.A(
                        "Grafana Admin",
                        id="link-grafana-admin",
                        href=f"{_DEFAULT_GRAFANA_URL}/admin",
                        target="_blank",
                        style={"color": "#9966FF", "fontSize": "0.82rem"},
                    ), width="auto"),
                ], className="g-3"),
            ]),
        ], style={**NV_CARD_STYLE, "marginBottom": "12px"}),

        # Embedded Grafana iframe
        dbc.Card([
            dbc.CardHeader(
                html.Div("Live Dashboard", style=NV_HEADER_STYLE),
                style={"padding": "0"},
            ),
            dbc.CardBody([
                html.Iframe(
                    id="grafana-iframe",
                    src=f"{_DEFAULT_GRAFANA_URL}{_DASHBOARD_PATH}",
                    style={
                        "width": "100%",
                        "height": "800px",
                        "border": f"1px solid {CARD_BORDER}",
                        "borderRadius": "4px",
                        "backgroundColor": "#0f1b2d",
                    },
                ),
            ], style={"padding": "8px"}),
        ], style=NV_CARD_STYLE),

        # Setup instructions (collapsed)
        dbc.Card([
            dbc.CardHeader(
                html.Details([
                    html.Summary("Setup Instructions",
                                 style={"cursor": "pointer", "color": "#ccc",
                                        "fontSize": "0.82rem", "fontWeight": "600"}),
                    html.Div([
                        html.Pre(
                            "# Install Grafana + Prometheus monitoring stack:\n"
                            f"cd {_PROJECT_ROOT}\n"
                            "sudo ./grafana/setup_grafana.sh\n"
                            "\n"
                            "# Services:\n"
                            "#   Metrics Exporter  :9101/metrics  (reads JSON outputs)\n"
                            "#   Prometheus         :9091          (scrapes exporter)\n"
                            "#   Grafana            :3000          (visualises data)\n"
                            "\n"
                            f"# Default Grafana login: admin / {GRAFANA_ADMIN_PASS or 'hpcadmin'}\n"
                            "\n"
                            "# Check status:\n"
                            "systemctl status hpc-metrics-exporter prometheus grafana-server\n",
                            style={"color": "#8da8c4", "fontSize": "0.78rem",
                                   "backgroundColor": "#0f1b2d",
                                   "padding": "12px", "borderRadius": "4px",
                                   "border": f"1px solid {CARD_BORDER}"},
                        ),
                    ], style={"marginTop": "8px"}),
                ]),
                style={**NV_HEADER_STYLE, "padding": "10px 14px"},
            ),
        ], style={**NV_CARD_STYLE, "marginTop": "12px"}),
    ],
)
