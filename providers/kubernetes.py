"""Kubernetes cluster provider.

Uses kubectl CLI for all operations — no kubernetes Python package dependency.
Supports standard K8s clusters for HPC workloads.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import time
from typing import Any

from providers.base import (
    ClusterProvider,
    ClusterType,
    CommandResult,
    JobInfo,
    JobState,
    NodeInfo,
    NodeState,
    ResourcePool,
)

logger = logging.getLogger(__name__)


class KubernetesProvider(ClusterProvider):
    """Kubernetes implementation of ClusterProvider."""

    def __init__(
        self,
        kubeconfig: str | None = None,
        namespace: str = "default",
        context: str | None = None,
    ) -> None:
        self._kubeconfig = kubeconfig or os.environ.get("KUBECONFIG", "")
        self._default_namespace = namespace or os.environ.get(
            "HPC_K8S_NAMESPACE", "default"
        )
        self._context = context or os.environ.get("HPC_K8S_CONTEXT", "")

    # ── Properties ────────────────────────────────────────────────────────

    @property
    def cluster_type(self) -> ClusterType:
        return ClusterType.KUBERNETES

    @property
    def name(self) -> str:
        return "Kubernetes"

    # ── Internal helpers ──────────────────────────────────────────────────

    def _kubectl(
        self, args: list[str], timeout: float = 30.0
    ) -> tuple[int, str, str]:
        """Run a kubectl command. Returns (exit_code, stdout, stderr)."""
        cmd = ["kubectl"]
        if self._kubeconfig:
            cmd.extend(["--kubeconfig", self._kubeconfig])
        if self._context:
            cmd.extend(["--context", self._context])
        cmd.extend(args)

        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return proc.returncode, proc.stdout, proc.stderr
        except subprocess.TimeoutExpired:
            return 1, "", f"kubectl timed out after {timeout}s"
        except FileNotFoundError:
            return 1, "", "kubectl not found in PATH"

    # ── Node Operations ───────────────────────────────────────────────────

    def get_nodes(self, partition: str | None = None) -> list[NodeInfo]:
        """Get K8s nodes. *partition* is ignored for node listing."""
        rc, out, err = self._kubectl(["get", "nodes", "-o", "json"])
        if rc != 0:
            logger.error("Failed to get nodes: %s", err)
            return []

        try:
            data = json.loads(out)
        except json.JSONDecodeError:
            logger.error("Invalid JSON from kubectl get nodes")
            return []

        nodes: list[NodeInfo] = []
        for item in data.get("items", []):
            nodes.append(_parse_k8s_node(item))
        return nodes

    def get_node(self, node_name: str) -> NodeInfo | None:
        rc, out, err = self._kubectl(["get", "node", node_name, "-o", "json"])
        if rc != 0:
            return None
        try:
            item = json.loads(out)
        except json.JSONDecodeError:
            return None
        return _parse_k8s_node(item)

    def get_idle_nodes(self, partition: str | None = None) -> list[NodeInfo]:
        return [
            n
            for n in self.get_nodes(partition)
            if n.state in (NodeState.READY, NodeState.IDLE)
        ]

    def get_node_count(
        self, partition: str | None = None, state: NodeState | None = None
    ) -> int:
        nodes = self.get_nodes(partition)
        if state is not None:
            return len([n for n in nodes if n.state == state])
        return len(nodes)

    # ── Resource Pool (Namespace) Operations ──────────────────────────────

    def get_resource_pools(self) -> list[ResourcePool]:
        rc, out, err = self._kubectl(["get", "namespaces", "-o", "json"])
        if rc != 0:
            return []
        try:
            data = json.loads(out)
        except json.JSONDecodeError:
            return []

        # Gather cluster-wide node totals so we can populate the pool
        all_nodes = self.get_nodes()
        total_nodes = len(all_nodes)
        available_nodes = len([
            n for n in all_nodes
            if n.state in (NodeState.READY, NodeState.IDLE)
        ])
        total_cpus = sum(n.cpus for n in all_nodes)
        total_gpus = sum(n.gpus for n in all_nodes)

        pools: list[ResourcePool] = []
        for item in data.get("items", []):
            name = item.get("metadata", {}).get("name", "")
            is_default = name == self._default_namespace
            # Every namespace can schedule on all nodes, so report
            # cluster-wide totals for the default namespace and zeros
            # for system namespaces.
            is_system = name.startswith("kube-") or name == "local-path-storage"
            pools.append(
                ResourcePool(
                    name=name,
                    total_nodes=total_nodes if not is_system else 0,
                    available_nodes=available_nodes if not is_system else 0,
                    total_cpus=total_cpus if not is_system else 0,
                    total_gpus=total_gpus if not is_system else 0,
                    is_default=is_default,
                    extra={
                        "phase": item.get("status", {}).get("phase", ""),
                    },
                )
            )
        return pools

    def get_default_pool(self) -> ResourcePool | None:
        pools = self.get_resource_pools()
        for p in pools:
            if p.is_default:
                return p
        return pools[0] if pools else None

    # ── Job Operations ────────────────────────────────────────────────────

    def submit_job(
        self,
        script: str,
        name: str = "",
        partition: str | None = None,
        nodes: int = 1,
        **kwargs: Any,
    ) -> str:
        """Submit a K8s Job from a YAML/JSON spec or inline script."""
        import tempfile

        ns = partition or self._default_namespace

        # If script is a YAML/JSON spec, apply it directly
        if script.strip().startswith("{") or script.strip().startswith("apiVersion"):
            suffix = ".yaml" if "apiVersion" in script else ".json"
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=suffix, delete=False
            ) as f:
                f.write(script)
                tmp_path = f.name

            rc, out, err = self._kubectl(
                ["apply", "-n", ns, "-f", tmp_path, "-o", "json"]
            )
            os.unlink(tmp_path)
        else:
            # Script is a shell command — create a K8s Job spec
            job_name = name or f"hpc-job-{int(time.time())}"
            image = kwargs.get(
                "image", os.environ.get("HPC_K8S_JOB_IMAGE", "ubuntu:22.04")
            )

            job_spec: dict[str, Any] = {
                "apiVersion": "batch/v1",
                "kind": "Job",
                "metadata": {"name": job_name, "namespace": ns},
                "spec": {
                    "parallelism": nodes,
                    "completions": nodes,
                    "backoffLimit": kwargs.get("backoff_limit", 0),
                    "template": {
                        "spec": {
                            "restartPolicy": "Never",
                            "containers": [
                                {
                                    "name": "hpc-workload",
                                    "image": image,
                                    "command": ["/bin/bash", "-c", script],
                                }
                            ],
                        },
                    },
                },
            }

            # Add GPU resources if requested
            gpu_count = kwargs.get("gpus_per_node", 0)
            if gpu_count:
                job_spec["spec"]["template"]["spec"]["containers"][0][
                    "resources"
                ] = {
                    "limits": {"nvidia.com/gpu": str(gpu_count)},
                }

            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".json", delete=False
            ) as f:
                json.dump(job_spec, f)
                tmp_path = f.name

            rc, out, err = self._kubectl(
                ["apply", "-n", ns, "-f", tmp_path, "-o", "json"]
            )
            os.unlink(tmp_path)

        if rc != 0:
            raise RuntimeError(f"Failed to submit K8s job: {err}")

        try:
            result = json.loads(out)
            return result.get("metadata", {}).get("name", "")
        except json.JSONDecodeError:
            # Try to parse job name from output
            for line in out.splitlines():
                if "created" in line or "configured" in line:
                    parts = line.split("/")
                    if len(parts) >= 2:
                        return parts[-1].split()[0]
            raise RuntimeError(f"Could not parse job ID from: {out}")

    def get_job(self, job_id: str) -> JobInfo | None:
        ns = self._default_namespace
        rc, out, err = self._kubectl(
            ["get", "job", job_id, "-n", ns, "-o", "json"]
        )
        if rc != 0:
            return None
        try:
            data = json.loads(out)
        except json.JSONDecodeError:
            return None
        return _parse_k8s_job(data)

    def cancel_job(self, job_id: str) -> bool:
        ns = self._default_namespace
        rc, _, _ = self._kubectl(
            ["delete", "job", job_id, "-n", ns, "--ignore-not-found"]
        )
        return rc == 0

    def wait_for_job(
        self,
        job_id: str,
        timeout: float = 1200.0,
        poll_interval: float = 5.0,
    ) -> JobInfo:
        ns = self._default_namespace
        start = time.monotonic()

        while time.monotonic() - start < timeout:
            job = self.get_job(job_id)
            if job and job.state in (
                JobState.COMPLETED,
                JobState.FAILED,
                JobState.CANCELLED,
            ):
                return job
            time.sleep(poll_interval)

        # Timeout — cancel and return
        self.cancel_job(job_id)
        return JobInfo(job_id=job_id, state=JobState.TIMEOUT)

    def get_job_output(self, job_id: str) -> tuple[str, str]:
        ns = self._default_namespace

        # Get pods for this job
        rc, out, err = self._kubectl(
            [
                "get",
                "pods",
                "-n",
                ns,
                "-l",
                f"job-name={job_id}",
                "-o",
                "jsonpath={.items[0].metadata.name}",
            ]
        )

        if rc != 0 or not out.strip():
            return "", f"No pods found for job {job_id}"

        pod_name = out.strip()

        # Get logs
        rc, stdout, stderr = self._kubectl(["logs", pod_name, "-n", ns])
        return stdout, stderr

    # ── Remote Execution ──────────────────────────────────────────────────

    def run_command(
        self,
        command: str,
        node: str | None = None,
        timeout: float = 30.0,
    ) -> CommandResult:
        if node:
            # kubectl debug node for running on a specific node
            rc, out, err = self._kubectl(
                [
                    "debug",
                    f"node/{node}",
                    "-it",
                    "--image=busybox",
                    "--",
                    "sh",
                    "-c",
                    command,
                ],
                timeout=timeout,
            )
        else:
            # Run on any node via a temporary pod
            rc, out, err = self._kubectl(
                [
                    "run",
                    f"hpc-cmd-{int(time.time())}",
                    "--image=busybox",
                    "--restart=Never",
                    "--rm",
                    "-i",
                    "--",
                    "sh",
                    "-c",
                    command,
                ],
                timeout=timeout,
            )

        return CommandResult(
            exit_code=rc,
            stdout=out,
            stderr=err,
            host=node or "cluster",
        )

    def run_command_on_nodes(
        self,
        command: str,
        nodes: list[str],
        timeout: float = 30.0,
    ) -> dict[str, CommandResult]:
        import threading

        results: dict[str, CommandResult] = {}
        lock = threading.Lock()

        def _run(node_name: str) -> None:
            result = self.run_command(command, node=node_name, timeout=timeout)
            with lock:
                results[node_name] = result

        threads = [threading.Thread(target=_run, args=(n,)) for n in nodes]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=timeout + 5)

        return results

    # ── File Operations ───────────────────────────────────────────────────

    def upload_file(
        self,
        local_path: str,
        remote_path: str,
        node: str | None = None,
    ) -> bool:
        if node:
            rc, _, err = self._kubectl(
                [
                    "cp",
                    local_path,
                    f"{self._default_namespace}/{node}:{remote_path}",
                ]
            )
        else:
            logger.warning(
                "K8s upload_file without node requires a running pod"
            )
            return False
        return rc == 0

    def download_file(
        self,
        remote_path: str,
        local_path: str,
        node: str | None = None,
    ) -> bool:
        if node:
            rc, _, err = self._kubectl(
                [
                    "cp",
                    f"{self._default_namespace}/{node}:{remote_path}",
                    local_path,
                ]
            )
        else:
            logger.warning(
                "K8s download_file without node requires a running pod"
            )
            return False
        return rc == 0

    # ── Health / Status ───────────────────────────────────────────────────

    def is_healthy(self) -> bool:
        rc, _, _ = self._kubectl(["cluster-info"], timeout=10.0)
        return rc == 0

    def get_cluster_info(self) -> dict[str, Any]:
        info: dict[str, Any] = {"type": "kubernetes"}

        rc, out, _ = self._kubectl(["version", "-o", "json"])
        if rc == 0:
            try:
                ver = json.loads(out)
                info["server_version"] = (
                    ver.get("serverVersion", {}).get("gitVersion", "")
                )
                info["client_version"] = (
                    ver.get("clientVersion", {}).get("gitVersion", "")
                )
            except json.JSONDecodeError:
                pass

        rc, out, _ = self._kubectl(["cluster-info"])
        if rc == 0:
            info["cluster_info"] = out.strip()

        info["default_namespace"] = self._default_namespace
        info["node_count"] = self.get_node_count()

        return info

    # ── Enriched Operations (BCM-inspired) ───────────────────────────────

    def drain_node(self, node_name: str, reason: str = "") -> bool:
        """Cordon a K8s node (``kubectl cordon``)."""
        rc, out, err = self._kubectl(["cordon", node_name])
        if rc != 0:
            logger.error("cordon %s failed: %s", node_name, err)
            return False
        logger.info("Cordoned node %s", node_name)
        return True

    def resume_node(self, node_name: str) -> bool:
        """Uncordon a K8s node (``kubectl uncordon``)."""
        rc, out, err = self._kubectl(["uncordon", node_name])
        if rc != 0:
            logger.error("uncordon %s failed: %s", node_name, err)
            return False
        logger.info("Uncordoned node %s", node_name)
        return True


# ── Module-level helper functions ─────────────────────────────────────────


def _parse_k8s_memory(mem_str: str) -> int:
    """Parse K8s memory string to MB."""
    mem_str = str(mem_str).strip()
    if not mem_str or mem_str == "0":
        return 0

    multipliers = {
        "Ki": 1 / 1024,
        "Mi": 1,
        "Gi": 1024,
        "Ti": 1024 * 1024,
        "K": 1 / 1000,
        "M": 1,
        "G": 1000,
        "T": 1000 * 1000,
    }

    for suffix, mult in sorted(multipliers.items(), key=lambda x: -len(x[0])):
        if mem_str.endswith(suffix):
            try:
                return int(float(mem_str[: -len(suffix)]) * mult)
            except ValueError:
                return 0

    # Plain bytes
    try:
        return int(int(mem_str) / (1024 * 1024))
    except ValueError:
        return 0


def _parse_k8s_node(item: dict[str, Any]) -> NodeInfo:
    """Parse a K8s Node JSON object into a NodeInfo."""
    metadata = item.get("metadata", {})
    status = item.get("status", {})
    spec = item.get("spec", {})

    # Determine node state
    conditions = {
        c["type"]: c["status"] for c in status.get("conditions", [])
    }
    if spec.get("unschedulable"):
        state = NodeState.CORDONED
    elif conditions.get("Ready") == "True":
        state = NodeState.READY
    else:
        state = NodeState.NOT_READY

    # Parse resources
    capacity = status.get("capacity", {})
    allocatable = status.get("allocatable", {})

    cpu_str = allocatable.get("cpu", capacity.get("cpu", "0"))
    # Handle millicore notation (e.g. "4000m")
    if str(cpu_str).endswith("m"):
        cpus = int(str(cpu_str).rstrip("m")) // 1000
    else:
        cpus = int(cpu_str or "0")

    memory_str = allocatable.get("memory", capacity.get("memory", "0"))
    memory_mb = _parse_k8s_memory(memory_str)
    gpus = int(allocatable.get("nvidia.com/gpu", "0"))

    addresses = [addr["address"] for addr in status.get("addresses", [])]

    node_info_labels = metadata.get("labels", {})

    return NodeInfo(
        name=metadata.get("name", ""),
        state=state,
        cpus=cpus,
        memory_mb=memory_mb,
        gpus=gpus,
        labels=node_info_labels,
        addresses=addresses,
        extra={
            "kubernetes.io/os": node_info_labels.get("kubernetes.io/os", ""),
            "kubernetes.io/arch": node_info_labels.get(
                "kubernetes.io/arch", ""
            ),
            "container_runtime": status.get("nodeInfo", {}).get(
                "containerRuntimeVersion", ""
            ),
            "kubelet_version": status.get("nodeInfo", {}).get(
                "kubeletVersion", ""
            ),
        },
    )


def _parse_k8s_job(data: dict[str, Any]) -> JobInfo:
    """Parse K8s Job JSON into JobInfo."""
    metadata = data.get("metadata", {})
    status = data.get("status", {})

    # Determine job state
    conditions = status.get("conditions", [])
    state = JobState.UNKNOWN

    if status.get("succeeded", 0) > 0:
        state = JobState.COMPLETED
    elif status.get("failed", 0) > 0:
        state = JobState.FAILED
    elif status.get("active", 0) > 0:
        state = JobState.RUNNING
    else:
        # Check conditions
        for cond in conditions:
            if (
                cond.get("type") == "Complete"
                and cond.get("status") == "True"
            ):
                state = JobState.COMPLETED
                break
            if (
                cond.get("type") == "Failed"
                and cond.get("status") == "True"
            ):
                state = JobState.FAILED
                break
        if state == JobState.UNKNOWN and not status:
            state = JobState.PENDING

    return JobInfo(
        job_id=metadata.get("name", ""),
        name=metadata.get("name", ""),
        state=state,
        partition=metadata.get("namespace", ""),
        submit_time=metadata.get("creationTimestamp", ""),
        start_time=status.get("startTime", ""),
        end_time=status.get("completionTime", ""),
        extra={
            "parallelism": data.get("spec", {}).get("parallelism", 1),
            "completions": data.get("spec", {}).get("completions", 1),
            "succeeded": status.get("succeeded", 0),
            "failed": status.get("failed", 0),
            "active": status.get("active", 0),
        },
    )
