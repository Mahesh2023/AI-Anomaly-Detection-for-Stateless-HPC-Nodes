"""Provider-specific check adapters.

Provides alternative implementations for checks that cannot use
generic shell commands (e.g., SLURM-specific sinfo, K8s-specific kubectl).
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
from typing import Any

from .helpers import FAIL, PASS, SKIP, WARN, _item, run_check_command

logger = logging.getLogger(__name__)


def get_cluster_type() -> str:
    """Get current cluster type."""
    return os.environ.get("HPC_CLUSTER_TYPE", "slurm").lower()


def check_scheduler_health() -> tuple[str, list[dict[str, Any]]]:
    """Check scheduler health (adapts to cluster type)."""
    ct = get_cluster_type()
    if ct == "slurm":
        return _check_slurm_health()
    elif ct in ("kubernetes", "k8s"):
        return _check_k8s_health()
    else:
        return "Scheduler Health", [_item("Scheduler", SKIP, "Standalone mode — no scheduler")]


def _check_slurm_health() -> tuple[str, list[dict[str, Any]]]:
    """SLURM-specific health checks."""
    items: list[dict[str, Any]] = []

    # slurmctld running
    rc, out, _ = run_check_command("systemctl is-active slurmctld 2>/dev/null || scontrol ping 2>&1")
    if rc == 0 and ("is alive" in out.lower() or "active" in out.lower()):
        items.append(_item("slurmctld", PASS, "SLURM controller is running"))
    else:
        items.append(_item("slurmctld", FAIL, f"slurmctld check failed: {out.strip()[:100]}"))

    # slurmd on nodes
    rc, out, _ = run_check_command("sinfo -h -o '%T' | sort | uniq -c 2>/dev/null")
    if rc == 0 and out.strip():
        items.append(_item("Node states", PASS, out.strip().replace('\n', ', ')))
    else:
        items.append(_item("Node states", WARN, "Could not query node states"))

    # Partitions
    rc, out, _ = run_check_command("sinfo -h -o '%P' 2>/dev/null")
    if rc == 0 and out.strip():
        partitions = [p.strip() for p in out.strip().split('\n') if p.strip()]
        items.append(_item("Partitions", PASS, f"{len(partitions)} partition(s): {', '.join(partitions[:5])}"))
    else:
        items.append(_item("Partitions", WARN, "No partitions found"))

    return "SLURM Health", items


def _check_k8s_health() -> tuple[str, list[dict[str, Any]]]:
    """Kubernetes-specific health checks."""
    items: list[dict[str, Any]] = []

    # API server reachable
    try:
        result = subprocess.run(
            ["kubectl", "cluster-info"],
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode == 0:
            items.append(_item("API Server", PASS, "Kubernetes control plane is running"))
        else:
            items.append(_item("API Server", FAIL, f"kubectl error: {result.stderr.strip()[:100]}"))
    except FileNotFoundError:
        items.append(_item("kubectl", FAIL, "kubectl not found in PATH"))
        return "Kubernetes Health", items
    except subprocess.TimeoutExpired:
        items.append(_item("API Server", FAIL, "kubectl timed out"))
        return "Kubernetes Health", items

    # Nodes
    try:
        result = subprocess.run(
            ["kubectl", "get", "nodes", "-o", "json"],
            capture_output=True, text=True, timeout=15,
        )
        if result.returncode == 0:
            data = json.loads(result.stdout)
            nodes = data.get("items", [])
            ready = sum(
                1 for n in nodes
                if any(c["type"] == "Ready" and c["status"] == "True"
                       for c in n.get("status", {}).get("conditions", []))
            )
            items.append(_item("Nodes", PASS, f"{ready}/{len(nodes)} nodes ready"))
        else:
            items.append(_item("Nodes", WARN, "Could not list nodes"))
    except Exception as exc:
        items.append(_item("Nodes", WARN, str(exc)))

    # Namespaces
    try:
        ns = os.environ.get("HPC_K8S_NAMESPACE", "default")
        result = subprocess.run(
            ["kubectl", "get", "namespace", ns, "-o", "name"],
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode == 0:
            items.append(_item("Namespace", PASS, f"Namespace '{ns}' exists"))
        else:
            items.append(_item("Namespace", FAIL, f"Namespace '{ns}' not found"))
    except Exception as exc:
        items.append(_item("Namespace", WARN, str(exc)))

    # GPU plugin (nvidia device plugin)
    try:
        result = subprocess.run(
            ["kubectl", "get", "daemonset", "-n", "kube-system",
             "-l", "app=nvidia-device-plugin-daemonset", "-o", "name"],
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode == 0 and result.stdout.strip():
            items.append(_item("GPU Plugin", PASS, "NVIDIA device plugin found"))
        else:
            items.append(_item("GPU Plugin", WARN, "NVIDIA device plugin not detected"))
    except Exception:
        items.append(_item("GPU Plugin", SKIP, "Could not check GPU plugin"))

    return "Kubernetes Health", items


def check_network_connectivity() -> tuple[str, list[dict[str, Any]]]:
    """Check network connectivity (adapts to cluster type)."""
    ct = get_cluster_type()
    items: list[dict[str, Any]] = []

    if ct in ("kubernetes", "k8s"):
        # K8s-specific: check CoreDNS, pod networking
        try:
            result = subprocess.run(
                ["kubectl", "get", "pods", "-n", "kube-system",
                 "-l", "k8s-app=kube-dns", "-o", "json"],
                capture_output=True, text=True, timeout=10,
            )
            if result.returncode == 0:
                data = json.loads(result.stdout)
                pods = data.get("items", [])
                running = sum(1 for p in pods if p.get("status", {}).get("phase") == "Running")
                items.append(_item("CoreDNS", PASS if running > 0 else WARN,
                                  f"{running}/{len(pods)} CoreDNS pods running"))
            else:
                items.append(_item("CoreDNS", WARN, "Could not check CoreDNS"))
        except Exception:
            items.append(_item("CoreDNS", SKIP, "kubectl not available"))

        # Check CNI
        try:
            result = subprocess.run(
                ["kubectl", "get", "pods", "-n", "kube-system", "-o", "name"],
                capture_output=True, text=True, timeout=10,
            )
            if result.returncode == 0:
                cni_pods = [l for l in result.stdout.strip().split('\n')
                           if any(c in l for c in ["calico", "flannel", "weave", "cilium"])]
                if cni_pods:
                    items.append(_item("CNI", PASS, f"Found {len(cni_pods)} CNI pod(s)"))
                else:
                    items.append(_item("CNI", WARN, "No CNI pods detected"))
        except Exception:
            pass

    else:
        # Generic: just check DNS resolution
        rc, out, _ = run_check_command("host google.com 2>&1 || nslookup google.com 2>&1")
        if rc == 0:
            items.append(_item("DNS Resolution", PASS, "DNS working"))
        else:
            items.append(_item("DNS Resolution", WARN, "DNS resolution failed"))

    return "Network Connectivity", items
