#!/usr/bin/env python3
"""
HPC Anomaly Detection Dashboard — entry point.

Usage:
    python dashboard.py                  # default port 8050
    python dashboard.py --port 8055      # custom port
    python dashboard.py --debug          # enable Dash debug mode

Module layout:
    app.py            — Dash instance + CSS index_string
    config.py         — colour constants + chart theme
    state.py          — background-job state dicts & locks
    components/       — sidebar, header, ui_helpers
    layouts/          — one module per tab + main.py root layout
    callbacks/        — one module per feature area
"""
from __future__ import annotations

import argparse
import logging

from settings import OUTPUTS_DIR, configure_logging

configure_logging()

logger = logging.getLogger(__name__)

# Validate configuration at startup
from settings import validate_settings

startup_warnings = validate_settings()
if startup_warnings:
    for w in startup_warnings:
        logger.warning("CONFIG: %s", w)

import threading

from data.rotation import cleanup_old_results

threading.Thread(target=cleanup_old_results, daemon=True).start()

import api.middleware  # noqa: F401 — side-effect: registers API middleware hooks
import api.routes  # noqa: F401 — side-effect: registers REST API endpoints on app.server
import callbacks  # noqa: F401 — side-effect: registers all @app.callback decorators
from app import app
from layouts.main import tab_layout

app.layout = tab_layout

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="HPC Health Dashboard")
    parser.add_argument("--port",  type=int, default=8050)
    parser.add_argument("--host",  default="0.0.0.0")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    logger.info("=" * 60)
    logger.info("  HPC Node Health Dashboard")
    logger.info("=" * 60)
    logger.info("  URL: http://127.0.0.1:%d", args.port)
    logger.info("  URL: http://%s:%d", args.host, args.port)
    logger.info("  API: http://127.0.0.1:%d/api/v1/health", args.port)
    logger.info("  Data: %s", OUTPUTS_DIR)
    logger.info("=" * 60)
    logger.info("  Reading REAL data from outputs/ directory")
    logger.info("  Press Ctrl+C to stop")
    logger.info("=" * 60)

    app.run(host=args.host, port=args.port, debug=args.debug)
