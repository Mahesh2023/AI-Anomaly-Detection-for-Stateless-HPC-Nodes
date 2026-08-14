#!/usr/bin/env python3
"""
Prometheus metrics exporter for HPC cluster telemetry.

Reads the JSON health-check / benchmark outputs produced by the
AI-Anomaly-Detection dashboard and exposes them as Prometheus metrics
on port 9101 (configurable via --port or METRICS_PORT env var).

Metrics exposed (hpc_slurm_* are legacy names kept for backward compat;
prefer the hpc_cluster_* equivalents in new dashboards):
    hpc_node_up                     - 1 if node passed health check
    hpc_node_load{node, slot}       - 1/5/15 min load average
    hpc_node_memory_total_gb{node}  - Total RAM in GiB
    hpc_node_memory_used_gb{node}   - Used RAM in GiB
    hpc_node_cpu_count{node}        - vCPU count
    hpc_node_uptime_seconds{node}   - Approx uptime in seconds
    hpc_node_flags{node, flag}      - 1 per active flag
    hpc_slurm_nodes_total           - (legacy) Cluster-wide total nodes
    hpc_slurm_nodes_ok              - (legacy) Cluster-wide OK nodes
    hpc_cluster_nodes_total         - (preferred) Cluster-wide total nodes
    hpc_cluster_nodes_ok            - (preferred) Cluster-wide OK nodes
    hpc_benchmark_*                 - Latest benchmark results
    hpc_ib_validation_status        - IB fabric overall (1=pass)
    hpc_exporter_scrape_errors      - Parse/IO errors

Usage:
    python metrics_exporter.py                # default port 9101
    python metrics_exporter.py --port 9101
    METRICS_PORT=9101 python metrics_exporter.py
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Ensure project root is on sys.path so we can import the data/ package
# ---------------------------------------------------------------------------

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from grafana.collectors.cluster import collect_cluster_metrics  # noqa: E402
from grafana.collectors.health import collect_health  # noqa: E402
from settings import OUTPUTS_DIR  # noqa: E402

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

REFRESH_SEC = 30          # re-read JSON every 30 s
DEFAULT_PORT = 9101

# ---------------------------------------------------------------------------
# Metric storage (plain dicts, guarded by a lock)
# ---------------------------------------------------------------------------

_lock = threading.Lock()
_metrics: list[str] = []   # rendered Prometheus text lines
_errors = 0

# Optional MARCE telemetry collection engine.
# Set via ``configure_telemetry_engine()`` before starting the exporter.
_telemetry_engine: Any | None = None


def configure_telemetry_engine(engine: Any) -> None:
    """Register a :class:`telemetry.collector.CollectionEngine` instance.

    Once set, its ``last_samples`` are rendered into the Prometheus output
    on every scrape.  The engine should be driven by an external refresh
    loop or hooked into ``_collector_loop`` by the caller.
    """
    global _telemetry_engine
    _telemetry_engine = engine


# ---------------------------------------------------------------------------
# Collector
# ---------------------------------------------------------------------------

def _collect() -> None:
    """Read JSON files and build Prometheus text lines."""
    global _errors
    lines = []
    errs = 0

    # ── Health data (delegated to grafana.collectors.health) ─────────
    health_lines, health_errs = collect_health(OUTPUTS_DIR)
    lines.extend(health_lines)
    errs += health_errs

    # ── Cluster-level metrics (delegated to grafana.collectors.cluster)
    cluster_lines, cluster_errs = collect_cluster_metrics()
    lines.extend(cluster_lines)
    errs += cluster_errs

    # ── NVIDIA benchmark results ─────────────────────────────────────
    for prefix in ("nvidia_hpl", "nvidia_stream_gpu", "nvidia_stream_cpu",
                   "nvidia_hpcg", "nvidia_hplmxp"):
        latest = OUTPUTS_DIR / f"latest_{prefix}.json"
        if latest.exists():
            try:
                data = json.loads(latest.read_text(errors="replace"))
                job = data.get("job_id", "")
                if prefix == "nvidia_hpl":
                    gf = data.get("gflops")
                    if gf is not None:
                        lines.append(f'hpc_benchmark_hpl_gflops{{job="{job}"}} {gf}')
                    ts = data.get("time_s")
                    if ts is not None:
                        lines.append(f'hpc_benchmark_hpl_time_seconds{{job="{job}"}} {ts}')
                elif prefix in ("nvidia_stream_gpu", "nvidia_stream_cpu"):
                    tag = "gpu" if "gpu" in prefix else "cpu"
                    for kernel in ("copy", "scale", "add", "triad"):
                        val = data.get(f"{kernel}_mbps")
                        if val is not None:
                            lines.append(
                                f'hpc_benchmark_stream_mbps{{type="{tag}",kernel="{kernel}",job="{job}"}} {val}'
                            )
                elif prefix == "nvidia_hpcg":
                    gf = data.get("gflops")
                    if gf is not None:
                        lines.append(f'hpc_benchmark_hpcg_gflops{{job="{job}"}} {gf}')
                elif prefix == "nvidia_hplmxp":
                    gf = data.get("gflops")
                    if gf is not None:
                        lines.append(f'hpc_benchmark_hplmxp_gflops{{job="{job}"}} {gf}')
            except Exception:
                errs += 1

    # ── OSU / NCCL latest results ────────────────────────────────────
    for f in OUTPUTS_DIR.glob("latest_nvidia_osu_*.json"):
        try:
            data = json.loads(f.read_text(errors="replace"))
            op = data.get("operation", "unknown")
            dp = data.get("data_points", [])
            if dp:
                last = dp[-1]
                lat = last.get("latency_us")
                bw = last.get("bandwidth_mbps")
                if lat is not None:
                    lines.append(f'hpc_benchmark_osu_latency_us{{op="{op}"}} {lat}')
                if bw is not None:
                    lines.append(f'hpc_benchmark_osu_bandwidth_mbps{{op="{op}"}} {bw}')
        except Exception:
            errs += 1

    for f in OUTPUTS_DIR.glob("latest_nvidia_nccl_*.json"):
        try:
            data = json.loads(f.read_text(errors="replace"))
            op = data.get("operation", "unknown")
            dp = data.get("data_points", [])
            if dp:
                last = dp[-1]
                busbw = last.get("busbw_gbps")
                if busbw is not None:
                    lines.append(f'hpc_benchmark_nccl_busbw_gbps{{op="{op}"}} {busbw}')
        except Exception:
            errs += 1

    # ── IB validation ────────────────────────────────────────────────
    ib_file = OUTPUTS_DIR / "latest_ib_validation.json"
    if ib_file.exists():
        try:
            ib = json.loads(ib_file.read_text(errors="replace"))
            overall = 1 if ib.get("overall") == "pass" else 0
            lines.append(f"hpc_ib_validation_overall {overall}")
        except Exception:
            errs += 1

    # ── Stress test results ──────────────────────────────────────────
    for f in sorted(OUTPUTS_DIR.glob("result_*.json"), reverse=True):
        try:
            data = json.loads(f.read_text(errors="replace"))
            jid = data.get("job_id", "")
            tot = data.get("totals", {})
            lines.append(f'hpc_stress_nodes_total{{job="{jid}"}} {tot.get("total_nodes", 0)}')
            lines.append(f'hpc_stress_nodes_ok{{job="{jid}"}} {tot.get("ok", 0)}')
            break  # only latest
        except Exception:
            errs += 1

    # ── MARCE telemetry metrics (if engine configured) ──────────────
    try:
        from telemetry.prometheus import render_samples as _render_telemetry
        if _telemetry_engine is not None:
            telemetry_lines = _render_telemetry(_telemetry_engine.last_samples)
            lines.extend(telemetry_lines)
    except Exception:
        errs += 1

    lines.append(f"hpc_exporter_scrape_errors_total {errs}")

    with _lock:
        global _metrics
        _metrics = lines
        _errors = errs


def _collector_loop() -> None:
    """Background thread that refreshes metrics periodically."""
    while True:
        try:
            _collect()
        except Exception as e:
            logger.error("Collect error: %s", e)
        time.sleep(REFRESH_SEC)


# ---------------------------------------------------------------------------
# HTTP handler
# ---------------------------------------------------------------------------

class _MetricsHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/metrics":
            with _lock:
                body = "\n".join(_metrics) + "\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode())
        elif self.path == "/health":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"ok\n")
        else:
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(
                b"<html><body><h1>HPC Metrics Exporter</h1>"
                b"<p><a href='/metrics'>/metrics</a></p></body></html>\n"
            )

    def log_message(self, fmt: str, *args: Any) -> None:
        pass  # suppress per-request logging


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="HPC Prometheus Metrics Exporter")
    parser.add_argument("--port", type=int,
                        default=int(os.environ.get("METRICS_PORT", DEFAULT_PORT)))
    args = parser.parse_args()

    # Wire up the MARCE telemetry engine so its samples appear on /metrics
    try:
        from telemetry.engine_setup import get_engine, start_background_loop
        engine = get_engine()
        configure_telemetry_engine(engine)
        start_background_loop(interval=REFRESH_SEC)
        logger.info("MARCE telemetry engine wired into exporter")
    except Exception:
        logger.warning("MARCE telemetry engine not available", exc_info=True)

    # Initial collection
    _collect()

    # Start background refresher
    t = threading.Thread(target=_collector_loop, daemon=True)
    t.start()

    server = HTTPServer(("0.0.0.0", args.port), _MetricsHandler)
    logger.info("Serving metrics on http://0.0.0.0:%d/metrics", args.port)
    logger.info("Reading from %s", OUTPUTS_DIR)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Shutting down.")
        server.server_close()


if __name__ == "__main__":
    main()
