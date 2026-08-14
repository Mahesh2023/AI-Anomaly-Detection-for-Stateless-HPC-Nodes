"""Lightweight node health agent HTTP server.

Run on each cluster node to expose health metrics at /health.
Zero dependencies — uses only Python stdlib.

Usage:
    python -m agents.health_server [--port 9100]
"""
from __future__ import annotations

import json
import os
import platform
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any


def collect_local_health() -> dict:
    """Collect health data from the local system."""
    health: dict = {
        "hostname": platform.node(),
        "timestamp": time.time(),
        "status": "ok",
        "cpu_count": os.cpu_count() or 0,
        "kernel_version": platform.release(),
        "os_version": platform.platform(),
        "warnings": [],
    }

    # Load average
    try:
        with open("/proc/loadavg") as f:
            parts = f.read().strip().split()
            health["load_average"] = [float(x) for x in parts[:3]]
    except (FileNotFoundError, PermissionError):
        health["load_average"] = []

    # Uptime
    try:
        with open("/proc/uptime") as f:
            health["uptime_seconds"] = float(f.read().strip().split()[0])
    except (FileNotFoundError, PermissionError):
        health["uptime_seconds"] = 0

    # Memory
    try:
        with open("/proc/meminfo") as f:
            meminfo = {}
            for line in f:
                parts = line.split(":")
                if len(parts) == 2:
                    key = parts[0].strip()
                    val = parts[1].strip().split()[0]
                    try:
                        meminfo[key] = int(val)
                    except ValueError:
                        pass
            total = meminfo.get("MemTotal", 0) // 1024  # MB
            free = meminfo.get("MemAvailable", meminfo.get("MemFree", 0)) // 1024
            used = total - free
            health["memory_total_mb"] = total
            health["memory_used_mb"] = used
            health["memory_usage_percent"] = round(used / total * 100, 1) if total else 0

            if health["memory_usage_percent"] > 90:
                health["warnings"].append("High memory usage")
                health["status"] = "warning"
    except (FileNotFoundError, PermissionError):
        health["memory_total_mb"] = 0
        health["memory_used_mb"] = 0
        health["memory_usage_percent"] = 0

    # Disk
    try:
        st = os.statvfs("/")
        total_gb = st.f_blocks * st.f_frsize / (1024**3)
        free_gb = st.f_bavail * st.f_frsize / (1024**3)
        used_gb = total_gb - free_gb
        health["disk_total_gb"] = round(total_gb, 1)
        health["disk_used_gb"] = round(used_gb, 1)
        health["disk_usage_percent"] = round(used_gb / total_gb * 100, 1) if total_gb else 0

        if health["disk_usage_percent"] > 90:
            health["warnings"].append("High disk usage")
            health["status"] = "warning"
    except OSError:
        health["disk_total_gb"] = 0
        health["disk_used_gb"] = 0
        health["disk_usage_percent"] = 0

    # GPU detection
    try:
        import subprocess
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=gpu_name,memory.total", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode == 0:
            gpus = []
            for line in result.stdout.strip().splitlines():
                parts = line.split(",")
                gpus.append({"name": parts[0].strip(), "memory": parts[1].strip() if len(parts) > 1 else ""})
            health["gpu_count"] = len(gpus)
            health["gpu_info"] = gpus
        else:
            health["gpu_count"] = 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        health["gpu_count"] = 0

    return health


class HealthHandler(BaseHTTPRequestHandler):
    """HTTP handler for /health endpoint."""

    def do_GET(self) -> None:
        if self.path == "/health" or self.path == "/":
            data = collect_local_health()
            body = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404)

    def log_message(self, format: str, *args: Any) -> None:
        """Suppress default logging."""
        pass


def run_server(port: int = 9100) -> None:
    """Start the health agent server."""
    server = HTTPServer(("0.0.0.0", port), HealthHandler)
    print(f"Health agent listening on port {port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    import sys
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9100
    run_server(port)
