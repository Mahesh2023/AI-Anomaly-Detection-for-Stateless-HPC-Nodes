"""
callbacks/cluster_refresh.py — Single shared cluster status refresh.

Replaces the pattern where 3+ callbacks each called
``get_full_cluster_status()`` independently on every ``auto-refresh``
tick, piling up SSH calls on the Dash single-threaded callback queue.

Now: ONE callback refreshes ``cluster-status-store`` on every tick,
and all consumers read from that Store instead.
"""
from __future__ import annotations

import logging

from dash import Input, Output

from app import app
from data import get_full_cluster_status

logger = logging.getLogger(__name__)


@app.callback(
    Output("cluster-status-store", "data"),
    Input("auto-refresh", "n_intervals"),
)
def refresh_cluster_status(n_intervals: int | None) -> dict | None:
    """Single source of truth for cluster status.

    Runs once per ``auto-refresh`` tick (10 s).  The underlying
    ``get_full_cluster_status()`` has a 15 s TTL cache, so at most one
    real SSH/provider call is made every 15 s.
    """
    try:
        cluster = get_full_cluster_status()
        if cluster is None:
            return None
        # Serialise to plain dict for dcc.Store (JSON-safe)
        return cluster
    except Exception:
        logger.exception("Failed to refresh cluster status")
        return None
