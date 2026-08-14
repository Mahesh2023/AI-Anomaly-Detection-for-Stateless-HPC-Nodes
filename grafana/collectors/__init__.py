"""
grafana/collectors/ — Prometheus metric collectors.

Each sub-module collects one category of metrics from JSON output files.
The parent metrics_exporter assembles them into a single /metrics response.
"""
from __future__ import annotations
