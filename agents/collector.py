"""Generic health data collector.

Supports multiple collection strategies:
1. SSH-based (existing SLURM method)
2. HTTP agent (node runs a lightweight health endpoint)
3. kubectl exec (K8s — exec into pods on each node)
4. DaemonSet (K8s — collect from running DaemonSet pods)
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import time
from dataclasses import dataclass, field
from enum import Enum

logger = logging.getLogger(__name__)


class CollectionMethod(Enum):
    """How to collect health data from nodes."""
    SSH = "ssh"              # SSH to each node (SLURM default)
    HTTP_AGENT = "http"      # HTTP endpoint on each node
    KUBECTL_EXEC = "kubectl" # kubectl exec into pods
    DAEMONSET = "daemonset"  # Read from DaemonSet pods
    LOCAL = "local"          # Local execution (standalone)


@dataclass
class NodeHealth:
    """Normalized health data for a single node."""
    hostname: str
    timestamp: float = 0.0
    status: str = "unknown"  # ok, warning, critical, unreachable
    cpu_count: int = 0
    cpu_usage_percent: float = 0.0
    memory_total_mb: int = 0
    memory_used_mb: int = 0
    memory_usage_percent: float = 0.0
    disk_total_gb: float = 0.0
    disk_used_gb: float = 0.0
    disk_usage_percent: float = 0.0
    load_average: list = field(default_factory=list)
    uptime_seconds: float = 0.0
    os_version: str = ""
    kernel_version: str = ""
    gpu_count: int = 0
    gpu_info: list = field(default_factory=list)
    scheduler_active: bool = True
    network_interfaces: list = field(default_factory=list)
    services: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    raw: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "hostname": self.hostname,
            "timestamp": self.timestamp,
            "status": self.status,
            "cpu_count": self.cpu_count,
            "cpu_usage_percent": round(self.cpu_usage_percent, 1),
            "memory_total_mb": self.memory_total_mb,
            "memory_used_mb": self.memory_used_mb,
            "memory_usage_percent": round(self.memory_usage_percent, 1),
            "disk_total_gb": round(self.disk_total_gb, 1),
            "disk_used_gb": round(self.disk_used_gb, 1),
            "disk_usage_percent": round(self.disk_usage_percent, 1),
            "load_average": self.load_average,
            "uptime_seconds": self.uptime_seconds,
            "os_version": self.os_version,
            "kernel_version": self.kernel_version,
            "gpu_count": self.gpu_count,
            "gpu_info": self.gpu_info,
            "scheduler_active": self.scheduler_active,
            "network_interfaces": self.network_interfaces,
            "services": self.services,
            "warnings": self.warnings,
            "errors": self.errors,
        }


class HealthCollector:
    """Collects health data from cluster nodes using the configured method."""

    def __init__(self, method: CollectionMethod = None) -> None:
        self._method = method or self._detect_method()

    @property
    def method(self) -> CollectionMethod:
        return self._method

    def _detect_method(self) -> CollectionMethod:
        """Auto-detect collection method from environment."""
        method_str = os.environ.get("HPC_HEALTH_COLLECTION", "auto")

        if method_str != "auto":
            try:
                return CollectionMethod(method_str)
            except ValueError:
                logger.warning("Unknown collection method '%s', using auto-detect", method_str)

        # Auto-detect
        cluster_type = os.environ.get("HPC_CLUSTER_TYPE", "slurm")
        if cluster_type in ("kubernetes", "k8s"):
            return CollectionMethod.KUBECTL_EXEC
        if cluster_type == "standalone":
            return CollectionMethod.LOCAL
        return CollectionMethod.SSH

    def collect_node(self, hostname: str) -> NodeHealth:
        """Collect health data from a single node."""
        if self._method == CollectionMethod.SSH:
            return self._collect_ssh(hostname)
        elif self._method == CollectionMethod.HTTP_AGENT:
            return self._collect_http(hostname)
        elif self._method == CollectionMethod.KUBECTL_EXEC:
            return self._collect_kubectl(hostname)
        elif self._method == CollectionMethod.DAEMONSET:
            return self._collect_daemonset(hostname)
        elif self._method == CollectionMethod.LOCAL:
            return self._collect_local(hostname)
        else:
            return NodeHealth(hostname=hostname, status="unreachable",
                            errors=[f"Unknown collection method: {self._method}"])

    def collect_all(self, hostnames: list) -> dict:
        """Collect health from all nodes."""
        import threading
        results: dict = {}
        lock = threading.Lock()

        def _collect(host: str) -> None:
            health = self.collect_node(host)
            with lock:
                results[host] = health

        threads = [threading.Thread(target=_collect, args=(h,)) for h in hostnames]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)

        return results

    def _collect_ssh(self, hostname: str) -> NodeHealth:
        """Collect via SSH (existing method)."""
        try:
            from ssh_utils import ssh_run
            health = NodeHealth(hostname=hostname, timestamp=time.time())

            # CPU info
            rc, out, _ = ssh_run("nproc", host=hostname)
            if rc == 0:
                health.cpu_count = int(out.strip())

            # Memory
            rc, out, _ = ssh_run("free -m | awk '/^Mem:/{print $2,$3}'", host=hostname)
            if rc == 0:
                parts = out.strip().split()
                if len(parts) >= 2:
                    health.memory_total_mb = int(parts[0])
                    health.memory_used_mb = int(parts[1])
                    if health.memory_total_mb:
                        health.memory_usage_percent = health.memory_used_mb / health.memory_total_mb * 100

            # Load average
            rc, out, _ = ssh_run("cat /proc/loadavg", host=hostname)
            if rc == 0:
                parts = out.strip().split()
                health.load_average = [float(x) for x in parts[:3]]

            # Disk
            rc, out, _ = ssh_run("df -BG / | awk 'NR==2{print $2,$3,$5}'", host=hostname)
            if rc == 0:
                parts = out.strip().replace("G", "").split()
                if len(parts) >= 3:
                    health.disk_total_gb = float(parts[0])
                    health.disk_used_gb = float(parts[1])
                    health.disk_usage_percent = float(parts[2].replace("%", ""))

            # Uptime
            rc, out, _ = ssh_run("cat /proc/uptime", host=hostname)
            if rc == 0:
                health.uptime_seconds = float(out.strip().split()[0])

            # OS version
            rc, out, _ = ssh_run("cat /etc/os-release 2>/dev/null | grep PRETTY_NAME | cut -d= -f2 | tr -d '\"'", host=hostname)
            if rc == 0:
                health.os_version = out.strip()

            # Kernel
            rc, out, _ = ssh_run("uname -r", host=hostname)
            if rc == 0:
                health.kernel_version = out.strip()

            health.status = "ok"
            if health.memory_usage_percent > 90:
                health.warnings.append("High memory usage")
                health.status = "warning"
            if health.disk_usage_percent > 90:
                health.warnings.append("High disk usage")
                health.status = "warning"
            if health.load_average and health.load_average[0] > health.cpu_count * 2:
                health.warnings.append("High load average")
                health.status = "warning"

            return health

        except Exception as exc:
            return NodeHealth(
                hostname=hostname,
                timestamp=time.time(),
                status="unreachable",
                errors=[str(exc)],
            )

    def _collect_kubectl(self, hostname: str) -> NodeHealth:
        """Collect via kubectl (K8s nodes)."""
        health = NodeHealth(hostname=hostname, timestamp=time.time())

        try:
            # Get node info from K8s API
            result = subprocess.run(
                ["kubectl", "get", "node", hostname, "-o", "json"],
                capture_output=True, text=True, timeout=30,
            )

            if result.returncode != 0:
                health.status = "unreachable"
                health.errors.append(f"kubectl failed: {result.stderr}")
                return health

            node_data = json.loads(result.stdout)
            status = node_data.get("status", {})
            capacity = status.get("capacity", {})
            allocatable = status.get("allocatable", {})

            health.cpu_count = int(allocatable.get("cpu", capacity.get("cpu", "0")))

            # Memory
            mem_str = allocatable.get("memory", capacity.get("memory", "0"))
            health.memory_total_mb = _parse_k8s_memory_to_mb(mem_str)

            # GPUs
            health.gpu_count = int(allocatable.get("nvidia.com/gpu", "0"))

            # Node conditions
            conditions = {c["type"]: c["status"] for c in status.get("conditions", [])}
            node_info = status.get("nodeInfo", {})

            health.os_version = node_info.get("osImage", "")
            health.kernel_version = node_info.get("kernelVersion", "")

            # Check conditions for warnings
            if conditions.get("Ready") != "True":
                health.status = "critical"
                health.errors.append("Node not ready")
            elif conditions.get("MemoryPressure") == "True":
                health.status = "warning"
                health.warnings.append("Memory pressure detected")
            elif conditions.get("DiskPressure") == "True":
                health.status = "warning"
                health.warnings.append("Disk pressure detected")
            elif conditions.get("PIDPressure") == "True":
                health.status = "warning"
                health.warnings.append("PID pressure detected")
            else:
                health.status = "ok"

            # Check if node is cordoned
            if node_data.get("spec", {}).get("unschedulable"):
                health.scheduler_active = False
                health.warnings.append("Node cordoned (unschedulable)")

            return health

        except Exception as exc:
            health.status = "unreachable"
            health.errors.append(str(exc))
            return health

    def _collect_http(self, hostname: str) -> NodeHealth:
        """Collect via HTTP health agent."""
        import urllib.request

        health = NodeHealth(hostname=hostname, timestamp=time.time())
        port = os.environ.get("HPC_AGENT_PORT", "9100")
        url = f"http://{hostname}:{port}/health"

        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode())

            health.cpu_count = data.get("cpu_count", 0)
            health.memory_total_mb = data.get("memory_total_mb", 0)
            health.memory_used_mb = data.get("memory_used_mb", 0)
            health.memory_usage_percent = data.get("memory_usage_percent", 0.0)
            health.disk_total_gb = data.get("disk_total_gb", 0.0)
            health.disk_used_gb = data.get("disk_used_gb", 0.0)
            health.disk_usage_percent = data.get("disk_usage_percent", 0.0)
            health.load_average = data.get("load_average", [])
            health.uptime_seconds = data.get("uptime_seconds", 0.0)
            health.os_version = data.get("os_version", "")
            health.kernel_version = data.get("kernel_version", "")
            health.gpu_count = data.get("gpu_count", 0)
            health.status = data.get("status", "ok")
            health.warnings = data.get("warnings", [])

            return health

        except Exception as exc:
            health.status = "unreachable"
            health.errors.append(str(exc))
            return health

    def _collect_daemonset(self, hostname: str) -> NodeHealth:
        """Collect via K8s DaemonSet pods running on each node.

        Expects a DaemonSet whose pods are labelled with
        ``app=hpc-health-agent`` (configurable via
        ``HPC_DAEMONSET_LABEL``).  The pod on each node exposes
        health data as JSON on stdout when exec'd with
        ``/health-check``, or alternatively via a log-based JSON
        line protocol.
        """
        health = NodeHealth(hostname=hostname, timestamp=time.time())
        label = os.environ.get("HPC_DAEMONSET_LABEL", "app=hpc-health-agent")
        namespace = os.environ.get("HPC_K8S_NAMESPACE", "default")

        try:
            # Find the DaemonSet pod running on this node
            result = subprocess.run(
                [
                    "kubectl", "get", "pods",
                    "-n", namespace,
                    "-l", label,
                    "--field-selector", f"spec.nodeName={hostname}",
                    "-o", "jsonpath={.items[0].metadata.name}",
                ],
                capture_output=True, text=True, timeout=15,
            )

            if result.returncode != 0 or not result.stdout.strip():
                health.status = "unreachable"
                health.errors.append(
                    f"No DaemonSet pod found on {hostname} "
                    f"(label={label}): {result.stderr.strip()}"
                )
                return health

            pod_name = result.stdout.strip()

            # Exec into the pod to collect health data
            exec_result = subprocess.run(
                [
                    "kubectl", "exec", pod_name,
                    "-n", namespace,
                    "--", "/health-check",
                ],
                capture_output=True, text=True, timeout=30,
            )

            if exec_result.returncode != 0:
                # Fall back to reading pod logs for JSON health data
                log_result = subprocess.run(
                    [
                        "kubectl", "logs", pod_name,
                        "-n", namespace,
                        "--tail=1",
                    ],
                    capture_output=True, text=True, timeout=15,
                )
                if log_result.returncode != 0 or not log_result.stdout.strip():
                    health.status = "unreachable"
                    health.errors.append(
                        f"DaemonSet pod exec and log retrieval failed on {hostname}"
                    )
                    return health
                raw_json = log_result.stdout.strip()
            else:
                raw_json = exec_result.stdout.strip()

            # Parse the JSON health data
            data = json.loads(raw_json)
            health.cpu_count = data.get("cpu_count", 0)
            health.memory_total_mb = data.get("memory_total_mb", 0)
            health.memory_used_mb = data.get("memory_used_mb", 0)
            health.memory_usage_percent = data.get("memory_usage_percent", 0.0)
            health.disk_total_gb = data.get("disk_total_gb", 0.0)
            health.disk_used_gb = data.get("disk_used_gb", 0.0)
            health.disk_usage_percent = data.get("disk_usage_percent", 0.0)
            health.load_average = data.get("load_average", [])
            health.uptime_seconds = data.get("uptime_seconds", 0.0)
            health.os_version = data.get("os_version", "")
            health.kernel_version = data.get("kernel_version", "")
            health.gpu_count = data.get("gpu_count", 0)
            health.gpu_info = data.get("gpu_info", [])
            health.status = data.get("status", "ok")
            health.warnings = data.get("warnings", [])

            return health

        except json.JSONDecodeError as exc:
            health.status = "unreachable"
            health.errors.append(f"Invalid JSON from DaemonSet pod: {exc}")
            return health
        except Exception as exc:
            health.status = "unreachable"
            health.errors.append(str(exc))
            return health

    def _collect_local(self, hostname: str) -> NodeHealth:
        """Collect from local system (standalone mode)."""
        import platform

        health = NodeHealth(hostname=hostname or platform.node(), timestamp=time.time())

        try:
            health.cpu_count = os.cpu_count() or 0
            health.kernel_version = platform.release()
            health.os_version = platform.platform()

            # Try to read /proc for Linux
            try:
                with open("/proc/loadavg") as f:
                    parts = f.read().strip().split()
                    health.load_average = [float(x) for x in parts[:3]]
            except (FileNotFoundError, PermissionError):
                pass

            try:
                with open("/proc/uptime") as f:
                    health.uptime_seconds = float(f.read().strip().split()[0])
            except (FileNotFoundError, PermissionError):
                pass

            try:
                with open("/proc/meminfo") as f:
                    meminfo = {}
                    for line in f:
                        parts = line.split(":")
                        if len(parts) == 2:
                            key = parts[0].strip()
                            val = parts[1].strip().split()[0]
                            meminfo[key] = int(val)
                    health.memory_total_mb = meminfo.get("MemTotal", 0) // 1024
                    free = meminfo.get("MemAvailable", meminfo.get("MemFree", 0))
                    health.memory_used_mb = health.memory_total_mb - (free // 1024)
                    if health.memory_total_mb:
                        health.memory_usage_percent = health.memory_used_mb / health.memory_total_mb * 100
            except (FileNotFoundError, PermissionError):
                pass

            health.status = "ok"

        except Exception as exc:
            health.status = "unreachable"
            health.errors.append(str(exc))

        return health


def _parse_k8s_memory_to_mb(mem_str: str) -> int:
    """Parse K8s memory string (e.g., '16Gi', '16384Mi') to MB."""
    mem_str = str(mem_str).strip()
    if not mem_str or mem_str == "0":
        return 0

    suffixes = {"Ki": 1/1024, "Mi": 1, "Gi": 1024, "Ti": 1024*1024}
    for suffix, mult in sorted(suffixes.items(), key=lambda x: -len(x[0])):
        if mem_str.endswith(suffix):
            try:
                return int(float(mem_str[:-len(suffix)]) * mult)
            except ValueError:
                return 0

    try:
        return int(int(mem_str) / (1024 * 1024))
    except ValueError:
        return 0
