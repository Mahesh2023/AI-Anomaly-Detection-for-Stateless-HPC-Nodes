"""
api/routes.py — REST API endpoints for the HPC Dashboard.

Registers Flask routes on the Dash app's underlying server to expose
cluster status, node details, jobs, benchmarks, alerts, and health
information as JSON.

All endpoints live under ``/api/v1/`` and return ``flask.jsonify`` responses
with CORS headers attached via an ``@after_request`` hook.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time as _time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flask import jsonify, request

from app import app
from settings import OUTPUTS_DIR
from utils.metrics import registry as metrics_registry

logger = logging.getLogger(__name__)

server = app.server

# ── Module-level constants for health endpoint ───────────────────────────

_START_TIME = _time.monotonic()
_START_DATETIME = datetime.now(timezone.utc)
_VERSION = "6.0.0"


# ── CORS headers ─────────────────────────────────────────────────────────

@server.after_request
def _add_cors_headers(response):
    """Attach CORS headers to every API response."""
    if request.path.startswith("/api/"):
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = (
            "Content-Type, Authorization, X-API-Key"
        )
    return response


# ── Helper: safe import of data modules ──────────────────────────────────

def _get_cluster_status():
    """Return cluster status dict or None, handling import errors."""
    try:
        from data.cluster import get_full_cluster_status
        return get_full_cluster_status()
    except ImportError as exc:
        logger.error("Failed to import cluster module: %s", exc)
        return None
    except (RuntimeError, OSError) as exc:
        logger.error("Failed to get cluster status: %s", exc)
        return None


def _get_historical_jobs():
    """Return historical jobs list, handling import errors."""
    try:
        from data.cluster import get_historical_jobs
        return get_historical_jobs()
    except ImportError as exc:
        logger.error("Failed to import historical jobs module: %s", exc)
        return []
    except (RuntimeError, OSError) as exc:
        logger.error("Failed to get historical jobs: %s", exc)
        return []


def _get_alerts():
    """Return current alerts list; empty list if alerts module unavailable."""
    try:
        from data.alerts import get_alerts
        return get_alerts()
    except ImportError:
        return []
    except (RuntimeError, OSError) as exc:
        logger.error("Failed to get alerts: %s", exc)
        return []


# ── Input validation helpers ──────────────────────────────────────────────

# Allowed characters for node names: alphanumeric, hyphens, underscores, dots
_VALID_NODE_NAME = re.compile(r'^[a-zA-Z0-9._-]{1,253}$')
# Allowed characters for run IDs and benchmark types: alphanumeric, underscores, hyphens
_VALID_RUN_ID = re.compile(r'^[a-zA-Z0-9_-]{1,128}$')


def _validate_node_name(name):
    """Validate a node name. Returns error message or None if valid."""
    if not name:
        return "Node name is required"
    if not _VALID_NODE_NAME.match(name):
        return "Invalid node name: must be 1-253 alphanumeric characters, hyphens, underscores, or dots"
    return None


def _validate_param(value, label, pattern=_VALID_RUN_ID):
    """Validate a query parameter. Returns error message or None if valid."""
    if not value:
        return f"{label} is required"
    if not pattern.match(value):
        return f"Invalid {label}: contains disallowed characters or exceeds length limit"
    return None


# ── Health check ─────────────────────────────────────────────────────────

@server.route("/api/v1/health", methods=["GET"])
def api_health():
    """Health check endpoint with data-layer probe, uptime, and version info.

    Always returns ``"status": "ok"`` (or ``"degraded"``) for backward
    compatibility.  Additional fields: ``version``, ``uptime_seconds``,
    ``started_at``, and ``checks``.
    """
    logger.info("API request: GET /api/v1/health")

    uptime_seconds = round(_time.monotonic() - _START_TIME, 2)

    # Probe the data layer — can we import core data modules?
    checks = {}
    try:
        from data import cluster as _cluster_mod  # noqa: F401
        checks["data_layer"] = "ok"
    except Exception as exc:
        checks["data_layer"] = f"error: {exc}"

    try:
        outputs_ok = Path(OUTPUTS_DIR).is_dir()
        checks["outputs_dir"] = "ok" if outputs_ok else "missing"
    except Exception as exc:
        checks["outputs_dir"] = f"error: {exc}"

    # Determine overall status — only critical checks affect "ok" / "degraded"
    critical_ok = checks.get("data_layer") == "ok"
    overall = "ok" if critical_ok else "degraded"

    # Determine cluster type for informational purposes
    cluster_type = "unknown"
    try:
        from providers.factory import get_cluster_type_name
        cluster_type = get_cluster_type_name()
    except Exception:
        cluster_type = os.environ.get("HPC_CLUSTER_TYPE", "slurm")

    return jsonify({
        "status": overall,
        "version": _VERSION,
        "uptime_seconds": uptime_seconds,
        "started_at": _START_DATETIME.isoformat(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "checks": checks,
        "cluster_type": cluster_type,
    })


# ── Metrics endpoint ──────────────────────────────────────────────────────

@server.route("/api/v1/metrics", methods=["GET"])
def api_metrics():
    """Return current metrics registry snapshot as JSON.

    Exposes all counters, gauges, and histograms collected by the
    in-process metrics system.
    """
    logger.info("API request: GET /api/v1/metrics")
    try:
        return jsonify(metrics_registry.snapshot())
    except Exception:
        logger.exception("Error in /api/v1/metrics")
        return jsonify({"error": "Internal server error"}), 500


# ── Cluster status ───────────────────────────────────────────────────────

@server.route("/api/v1/cluster/status", methods=["GET"])
def api_cluster_status():
    """Return full cluster status (job info + all nodes)."""
    logger.info("API request: GET /api/v1/cluster/status")
    try:
        status = _get_cluster_status()
        if status is None:
            return jsonify({
                "error": "No cluster data available",
                "job": {},
                "nodes": {},
            }), 200
        return jsonify(status)
    except (KeyError, TypeError, ValueError) as exc:
        logger.warning("Data error in /api/v1/cluster/status: %s", exc)
        return jsonify({"error": f"Data processing error: {exc}"}), 500
    except Exception:
        logger.exception("Error in /api/v1/cluster/status")
        return jsonify({"error": "Internal server error"}), 500


# ── Cluster nodes list ───────────────────────────────────────────────────

@server.route("/api/v1/cluster/nodes", methods=["GET"])
def api_cluster_nodes():
    """Return list of node names with basic status."""
    logger.info("API request: GET /api/v1/cluster/nodes")
    try:
        status = _get_cluster_status()
        if status is None:
            return jsonify({"nodes": []})

        nodes = status.get("nodes", {})
        node_list = []
        for name, info in sorted(nodes.items()):
            basic = info.get("basic", {})
            slurmd_val = basic.get("slurmd_active", "unknown")
            scheduler_val = basic.get("scheduler_active", slurmd_val)
            node_list.append({
                "name": name,
                "state": info.get("state", "unknown"),
                "slurmd_active": slurmd_val,
                "scheduler_active": scheduler_val,
                "uptime": basic.get("uptime", ""),
                "loadavg": basic.get("loadavg", ""),
            })
        return jsonify({"nodes": node_list, "count": len(node_list)})
    except (KeyError, TypeError, ValueError) as exc:
        logger.warning("Data error in /api/v1/cluster/nodes: %s", exc)
        return jsonify({"error": f"Data processing error: {exc}"}), 500
    except Exception:
        logger.exception("Error in /api/v1/cluster/nodes")
        return jsonify({"error": "Internal server error"}), 500


# ── Single node detail ───────────────────────────────────────────────────

@server.route("/api/v1/cluster/nodes/<node_name>", methods=["GET"])
def api_cluster_node_detail(node_name):
    """Return detailed info for a specific node."""
    logger.info("API request: GET /api/v1/cluster/nodes/%s", node_name)

    # Validate node_name input
    err = _validate_node_name(node_name)
    if err:
        return jsonify({"error": err}), 400

    try:
        status = _get_cluster_status()
        if status is None:
            return jsonify({"error": "No cluster data available"}), 404

        nodes = status.get("nodes", {})
        if node_name not in nodes:
            return jsonify({
                "error": f"Node '{node_name}' not found",
                "available_nodes": sorted(nodes.keys()),
            }), 404

        node_info = nodes[node_name]
        return jsonify({"name": node_name, **node_info})
    except (KeyError, TypeError, ValueError) as exc:
        logger.warning("Data error in /api/v1/cluster/nodes/%s: %s", node_name, exc)
        return jsonify({"error": f"Data processing error: {exc}"}), 500
    except Exception:
        logger.exception("Error in /api/v1/cluster/nodes/<node_name>")
        return jsonify({"error": "Internal server error"}), 500


# ── Historical jobs ──────────────────────────────────────────────────────

@server.route("/api/v1/cluster/jobs", methods=["GET"])
def api_cluster_jobs():
    """Return historical job list."""
    logger.info("API request: GET /api/v1/cluster/jobs")
    try:
        jobs = _get_historical_jobs()
        return jsonify({"jobs": jobs, "count": len(jobs)})
    except (KeyError, TypeError, ValueError) as exc:
        logger.warning("Data error in /api/v1/cluster/jobs: %s", exc)
        return jsonify({"error": f"Data processing error: {exc}"}), 500
    except Exception:
        logger.exception("Error in /api/v1/cluster/jobs")
        return jsonify({"error": "Internal server error"}), 500


# ── Cluster provider info ────────────────────────────────────────────────

@server.route("/api/v1/cluster/provider", methods=["GET"])
def api_cluster_provider():
    """Return current cluster provider information."""
    logger.info("API request: GET /api/v1/cluster/provider")
    try:
        provider_info: dict[str, Any] = {
            "cluster_type": os.environ.get("HPC_CLUSTER_TYPE", "slurm"),
            "name": "Unknown",
            "healthy": False,
            "details": {},
        }
        try:
            from providers.factory import get_provider
            prov = get_provider()
            provider_info["name"] = prov.name
            provider_info["cluster_type"] = prov.cluster_type.value
            provider_info["healthy"] = prov.is_healthy()
            provider_info["details"] = prov.get_cluster_info()
        except Exception as exc:
            provider_info["error"] = str(exc)

        return jsonify(provider_info)
    except Exception:
        logger.exception("Error in /api/v1/cluster/provider")
        return jsonify({"error": "Internal server error"}), 500

# ── Benchmark history ────────────────────────────────────────────────────

# Mapping of benchmark type prefixes to their glob patterns.
_BENCH_PATTERNS = {
    "health": "health_*.json",
    "stress": "stress_*.json",
    "perftest": "perftest_*.json",
    "stream": "stream_*.json",
    "hpl": "hpl_*.json",
    "bmc_inventory": "bmc_inventory_*.json",
    "ib_validation": "ib_validation_*.json",
}


def _scan_benchmark_files():
    """Scan OUTPUTS_DIR for benchmark results grouped by type.

    Returns dict of {type: [{file, timestamp, size}, ...]}.
    """
    results = {}
    outputs = Path(OUTPUTS_DIR)
    if not outputs.is_dir():
        return results

    for bench_type, pattern in _BENCH_PATTERNS.items():
        files = sorted(outputs.glob(pattern), reverse=True)
        # Skip raw / intermediate files
        files = [f for f in files if "_raw_" not in f.name]
        entries = []
        for f in files:
            try:
                stat = f.stat()
                # Try to extract a run ID from filename
                m = re.search(r'_(\d+)\.json$', f.name)
                run_id = m.group(1) if m else f.stem
                entries.append({
                    "file": f.name,
                    "run_id": run_id,
                    "size_bytes": stat.st_size,
                    "modified": datetime.fromtimestamp(
                        stat.st_mtime
                    ).strftime("%Y-%m-%d %H:%M:%S"),
                })
            except OSError:
                continue
        if entries:
            results[bench_type] = entries

    return results


@server.route("/api/v1/benchmarks/history", methods=["GET"])
def api_benchmarks_history():
    """Return benchmark result history grouped by type."""
    logger.info("API request: GET /api/v1/benchmarks/history")
    try:
        history = _scan_benchmark_files()
        total = sum(len(v) for v in history.values())
        return jsonify({
            "benchmarks": history,
            "types": list(history.keys()),
            "total_files": total,
        })
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("File error in /api/v1/benchmarks/history: %s", exc)
        return jsonify({"error": f"Data processing error: {exc}"}), 500
    except Exception:
        logger.exception("Error in /api/v1/benchmarks/history")
        return jsonify({"error": "Internal server error"}), 500


# ── Benchmark comparison ─────────────────────────────────────────────────

def _load_benchmark_file(bench_type, run_id):
    """Attempt to load a benchmark JSON file by type and run ID.

    Returns (data_dict, filename) or (None, None).
    """
    outputs = Path(OUTPUTS_DIR)
    if not outputs.is_dir():
        return None, None

    pattern = _BENCH_PATTERNS.get(bench_type)
    if not pattern:
        return None, None

    # Try exact match first: <type>_<run_id>.json
    prefix = pattern.split("_")[0]
    candidate = outputs / f"{prefix}_{run_id}.json"
    if candidate.is_file():
        try:
            data = json.loads(candidate.read_text())
            return data, candidate.name
        except (OSError, json.JSONDecodeError):
            pass

    # Fallback: scan all files of that type for matching run_id
    for f in outputs.glob(pattern):
        if run_id in f.name:
            try:
                data = json.loads(f.read_text())
                return data, f.name
            except (OSError, json.JSONDecodeError):
                continue

    return None, None


@server.route("/api/v1/benchmarks/compare", methods=["GET"])
def api_benchmarks_compare():
    """Compare two benchmark runs of the same type.

    Query params: type, run_a, run_b
    """
    bench_type = request.args.get("type", "")
    run_a = request.args.get("run_a", "")
    run_b = request.args.get("run_b", "")

    logger.info(
        "API request: GET /api/v1/benchmarks/compare?type=%s&run_a=%s&run_b=%s",
        bench_type, run_a, run_b,
    )

    if not bench_type or not run_a or not run_b:
        return jsonify({
            "error": "Missing required query parameters: type, run_a, run_b",
        }), 400

    # Validate input parameters
    for val, label in [(bench_type, "type"), (run_a, "run_a"), (run_b, "run_b")]:
        err = _validate_param(val, label)
        if err:
            return jsonify({"error": err}), 400

    if bench_type not in _BENCH_PATTERNS:
        return jsonify({
            "error": f"Unknown benchmark type: {bench_type}",
            "valid_types": list(_BENCH_PATTERNS.keys()),
        }), 400

    try:
        data_a, file_a = _load_benchmark_file(bench_type, run_a)
        data_b, file_b = _load_benchmark_file(bench_type, run_b)

        if data_a is None:
            return jsonify({
                "error": f"Run '{run_a}' not found for type '{bench_type}'",
            }), 404
        if data_b is None:
            return jsonify({
                "error": f"Run '{run_b}' not found for type '{bench_type}'",
            }), 404

        return jsonify({
            "type": bench_type,
            "run_a": {"id": run_a, "file": file_a, "data": data_a},
            "run_b": {"id": run_b, "file": file_b, "data": data_b},
        })
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("File error in /api/v1/benchmarks/compare: %s", exc)
        return jsonify({"error": f"Data processing error: {exc}"}), 500
    except Exception:
        logger.exception("Error in /api/v1/benchmarks/compare")
        return jsonify({"error": "Internal server error"}), 500


# ── Alerts ───────────────────────────────────────────────────────────────

@server.route("/api/v1/alerts", methods=["GET"])
def api_alerts():
    """Return current alerts."""
    logger.info("API request: GET /api/v1/alerts")
    try:
        alerts = _get_alerts()
        return jsonify({"alerts": alerts, "count": len(alerts)})
    except (KeyError, TypeError, ValueError) as exc:
        logger.warning("Data error in /api/v1/alerts: %s", exc)
        return jsonify({"error": f"Data processing error: {exc}"}), 500
    except Exception:
        logger.exception("Error in /api/v1/alerts")
        return jsonify({"error": "Internal server error"}), 500


# ── Task management ──────────────────────────────────────────────────────

@server.route("/api/v1/tasks", methods=["GET"])
def list_tasks():
    """List all tasks, optionally filtered by status."""
    from utils.task_queue import TaskStatus, queue
    status_filter = request.args.get("status")
    status = TaskStatus(status_filter) if status_filter else None
    tasks = queue.list_tasks(status=status)
    return jsonify({"tasks": tasks, "count": len(tasks)})


@server.route("/api/v1/tasks/<task_id>", methods=["GET"])
def get_task(task_id):
    """Get task details by ID."""
    from utils.task_queue import queue
    task = queue.get_task(task_id)
    if not task:
        return jsonify({"error": "Task not found"}), 404
    return jsonify(task.to_dict())


@server.route("/api/v1/tasks/<task_id>/cancel", methods=["POST"])
def cancel_task(task_id):
    """Cancel a running or pending task."""
    from utils.task_queue import queue
    success = queue.cancel(task_id)
    if success:
        return jsonify({"status": "cancelled", "task_id": task_id})
    return jsonify({"error": "Task not found or already completed"}), 404


# ── Events ───────────────────────────────────────────────────────────────

@server.route("/api/v1/events", methods=["GET"])
def get_events():
    """Get recent events from the event bus."""
    from utils.event_bus import bus
    topic = request.args.get("topic")
    limit = min(int(request.args.get("limit", 50)), 200)
    events = bus.get_history(topic=topic, limit=limit)
    return jsonify({"events": events, "count": len(events)})


# ── OpenAPI spec ─────────────────────────────────────────────────────────

@server.route("/api/v1/openapi.json", methods=["GET"])
def openapi_spec():
    """Serve the OpenAPI specification."""
    from api.openapi import OPENAPI_SPEC
    return jsonify(OPENAPI_SPEC)


# ── Benchmark types ──────────────────────────────────────────────────────

@server.route("/api/v1/benchmarks", methods=["GET"])
def api_benchmarks():
    """List available benchmark types and recent results."""
    from benchmarks.runner import BenchmarkType
    types = [{"name": bt.value, "label": bt.value.replace("_", " ").title()} for bt in BenchmarkType]

    # Check for recent results
    results = []
    try:
        for bt in BenchmarkType:
            pattern = f"{bt.value}_*.json"
            files = sorted(OUTPUTS_DIR.glob(pattern), reverse=True)
            if files:
                results.append({
                    "type": bt.value,
                    "latest_file": files[0].name,
                    "count": len(files),
                })
    except Exception:
        pass

    return jsonify({"benchmark_types": types, "recent_results": results})


# ── Agent health ─────────────────────────────────────────────────────────

@server.route("/api/v1/agents/health", methods=["GET"])
def api_agents_health():
    """Collect health from cluster nodes via the configured collection method."""
    try:
        from agents.collector import HealthCollector
        collector = HealthCollector()

        # Get nodes from provider
        try:
            from providers.factory import get_provider
            provider = get_provider()
            nodes = [n.name for n in provider.get_nodes()]
        except Exception:
            nodes = []

        if not nodes:
            return jsonify({
                "method": collector.method.value,
                "nodes": {},
                "error": "No nodes discovered",
            })

        health_data = collector.collect_all(nodes)
        return jsonify({
            "method": collector.method.value,
            "node_count": len(health_data),
            "nodes": {k: v.to_dict() for k, v in health_data.items()},
        })
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@server.route("/api/v1/agents/method", methods=["GET"])
def api_agents_method():
    """Show the configured health collection method."""
    try:
        from agents.collector import HealthCollector
        collector = HealthCollector()
        return jsonify({
            "method": collector.method.value,
            "supported_methods": ["ssh", "http", "kubectl", "daemonset", "local"],
        })
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
