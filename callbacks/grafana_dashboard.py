"""
Callbacks for the Grafana Monitoring tab.
Handles URL changes, iframe reload, and open-in-new-tab.
"""
from __future__ import annotations

import logging
from typing import Any

from dash import Input, Output, State, no_update
from dash.exceptions import PreventUpdate

logger = logging.getLogger(__name__)

from app import app

_DASHBOARD_PATH = "/d/hpc-cluster-overview/hpc-cluster-overview?orgId=1&kiosk"


@app.callback(
    Output("grafana-iframe", "src"),
    Output("grafana-status", "children"),
    Output("link-grafana-dashboard", "href"),
    Output("link-grafana-admin", "href"),
    Input("btn-grafana-reload", "n_clicks"),
    State("grafana-url-input", "value"),
    prevent_initial_call=True,
)
def _reload_grafana(n_clicks: int | None, url: str | None) -> tuple[Any, str, Any, Any]:
    """Reload the Grafana iframe with the current URL."""
    if not n_clicks:
        raise PreventUpdate
    url = (url or "").rstrip("/")
    if not url:
        return no_update, "Please enter a Grafana URL", no_update, no_update
    iframe_src = f"{url}{_DASHBOARD_PATH}"
    return (
        iframe_src,
        f"Loaded: {url}",
        f"{url}/d/hpc-cluster-overview",
        f"{url}/admin",
    )


# Client-side callback to open Grafana in a new browser tab
app.clientside_callback(
    """
    function(n_clicks, url) {
        if (n_clicks && url) {
            window.open(url.replace(/\\/$/, '') + '/d/hpc-cluster-overview/hpc-cluster-overview?orgId=1', '_blank');
        }
        return '';
    }
    """,
    Output("grafana-status", "children", allow_duplicate=True),
    Input("btn-grafana-newtab", "n_clicks"),
    State("grafana-url-input", "value"),
    prevent_initial_call=True,
)
