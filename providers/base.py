"""Abstract base classes for cluster providers.

All providers must implement these interfaces to be compatible
with the HPC dashboard.
"""
from __future__ import annotations

import abc
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class ClusterType(Enum):
    """Supported cluster types."""
    SLURM = "slurm"
    KUBERNETES = "kubernetes"
    STANDALONE = "standalone"


class NodeState(Enum):
    """Normalized node states across all providers."""
    IDLE = "idle"
    ALLOCATED = "allocated"
    MIXED = "mixed"
    DOWN = "down"
    DRAINING = "draining"
    DRAINED = "drained"
    UNKNOWN = "unknown"
    # K8s-specific states that map to generic ones
    READY = "ready"        # maps to IDLE
    NOT_READY = "not_ready"  # maps to DOWN
    CORDONED = "cordoned"  # maps to DRAINING


class JobState(Enum):
    """Normalized job states across all providers."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMEOUT = "timeout"
    UNKNOWN = "unknown"


@dataclass
class NodeInfo:
    """Normalized node information."""
    name: str
    state: NodeState
    cpus: int = 0
    memory_mb: int = 0
    gpus: int = 0
    labels: dict[str, str] = field(default_factory=dict)
    addresses: list[str] = field(default_factory=list)
    partition: str = ""  # SLURM partition or K8s namespace
    # Enriched fields (inspired by BCM's per-node telemetry)
    bmc_ip: str = ""              # BMC/IPMI address for hardware management
    os_version: str = ""          # OS image or distribution version
    kernel_version: str = ""      # Kernel version
    uptime_seconds: float = 0.0   # Seconds since last boot
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "state": self.state.value,
            "cpus": self.cpus,
            "memory_mb": self.memory_mb,
            "gpus": self.gpus,
            "labels": self.labels,
            "addresses": self.addresses,
            "partition": self.partition,
            "bmc_ip": self.bmc_ip,
            "os_version": self.os_version,
            "kernel_version": self.kernel_version,
            "uptime_seconds": self.uptime_seconds,
            "extra": self.extra,
        }


@dataclass
class JobInfo:
    """Normalized job information."""
    job_id: str
    name: str = ""
    state: JobState = JobState.UNKNOWN
    node: str = ""
    partition: str = ""  # SLURM partition or K8s namespace
    submit_time: str = ""
    start_time: str = ""
    end_time: str = ""
    exit_code: int | None = None
    output: str = ""
    error: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "name": self.name,
            "state": self.state.value,
            "node": self.node,
            "partition": self.partition,
            "submit_time": self.submit_time,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "exit_code": self.exit_code,
            "extra": self.extra,
        }


@dataclass
class ResourcePool:
    """A partition (SLURM) or namespace (K8s)."""
    name: str
    total_nodes: int = 0
    available_nodes: int = 0
    total_cpus: int = 0
    total_gpus: int = 0
    is_default: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "total_nodes": self.total_nodes,
            "available_nodes": self.available_nodes,
            "total_cpus": self.total_cpus,
            "total_gpus": self.total_gpus,
            "is_default": self.is_default,
            "extra": self.extra,
        }


@dataclass
class CommandResult:
    """Result of a remote command execution."""
    exit_code: int
    stdout: str
    stderr: str
    host: str = ""
    duration: float = 0.0


@dataclass
class GPUInfo:
    """Per-GPU information (inspired by BCM/nvidia-smi telemetry)."""
    index: int = 0
    name: str = ""
    memory_total_mb: int = 0
    memory_used_mb: int = 0
    utilization_percent: float = 0.0
    temperature_c: float = 0.0
    power_draw_w: float = 0.0
    power_limit_w: float = 0.0
    driver_version: str = ""
    pci_bus_id: str = ""
    ecc_errors: int = 0
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "name": self.name,
            "memory_total_mb": self.memory_total_mb,
            "memory_used_mb": self.memory_used_mb,
            "utilization_percent": round(self.utilization_percent, 1),
            "temperature_c": round(self.temperature_c, 1),
            "power_draw_w": round(self.power_draw_w, 1),
            "power_limit_w": round(self.power_limit_w, 1),
            "driver_version": self.driver_version,
            "pci_bus_id": self.pci_bus_id,
            "ecc_errors": self.ecc_errors,
            "extra": self.extra,
        }


@dataclass
class NodeMetrics:
    """Point-in-time node metrics (inspired by BCM monitoring measurables)."""
    hostname: str
    timestamp: float = 0.0
    cpu_usage_percent: float = 0.0
    memory_usage_percent: float = 0.0
    disk_usage_percent: float = 0.0
    load_average: list[float] = field(default_factory=list)
    network_rx_bytes: int = 0
    network_tx_bytes: int = 0
    gpu_info: list[GPUInfo] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "hostname": self.hostname,
            "timestamp": self.timestamp,
            "cpu_usage_percent": round(self.cpu_usage_percent, 1),
            "memory_usage_percent": round(self.memory_usage_percent, 1),
            "disk_usage_percent": round(self.disk_usage_percent, 1),
            "load_average": self.load_average,
            "network_rx_bytes": self.network_rx_bytes,
            "network_tx_bytes": self.network_tx_bytes,
            "gpu_info": [g.to_dict() for g in self.gpu_info],
            "extra": self.extra,
        }


class ClusterProvider(abc.ABC):
    """Abstract interface for cluster operations.

    All HPC scheduler backends must implement this interface.
    """

    @property
    @abc.abstractmethod
    def cluster_type(self) -> ClusterType:
        """Return the cluster type."""

    @property
    @abc.abstractmethod
    def name(self) -> str:
        """Human-readable provider name."""

    # --- Node Operations ---

    @abc.abstractmethod
    def get_nodes(self, partition: str | None = None) -> list[NodeInfo]:
        """Get all nodes, optionally filtered by partition/namespace."""

    @abc.abstractmethod
    def get_node(self, node_name: str) -> NodeInfo | None:
        """Get info for a specific node."""

    @abc.abstractmethod
    def get_idle_nodes(self, partition: str | None = None) -> list[NodeInfo]:
        """Get nodes available for scheduling."""

    @abc.abstractmethod
    def get_node_count(self, partition: str | None = None, state: NodeState | None = None) -> int:
        """Count nodes, optionally by partition and state."""

    # --- Resource Pool Operations ---

    @abc.abstractmethod
    def get_resource_pools(self) -> list[ResourcePool]:
        """Get all partitions (SLURM) or namespaces (K8s)."""

    @abc.abstractmethod
    def get_default_pool(self) -> ResourcePool | None:
        """Get the default partition/namespace."""

    # --- Job Operations ---

    @abc.abstractmethod
    def submit_job(
        self,
        script: str,
        name: str = "",
        partition: str | None = None,
        nodes: int = 1,
        **kwargs: Any,
    ) -> str:
        """Submit a job. Returns job_id."""

    @abc.abstractmethod
    def get_job(self, job_id: str) -> JobInfo | None:
        """Get job info by ID."""

    @abc.abstractmethod
    def cancel_job(self, job_id: str) -> bool:
        """Cancel a running/pending job."""

    @abc.abstractmethod
    def wait_for_job(
        self,
        job_id: str,
        timeout: float = 1200.0,
        poll_interval: float = 5.0,
    ) -> JobInfo:
        """Wait for a job to complete. Returns final JobInfo."""

    @abc.abstractmethod
    def get_job_output(self, job_id: str) -> tuple[str, str]:
        """Get job stdout and stderr."""

    # --- Remote Execution ---

    @abc.abstractmethod
    def run_command(
        self,
        command: str,
        node: str | None = None,
        timeout: float = 30.0,
    ) -> CommandResult:
        """Run a command on the cluster head node or a specific node."""

    @abc.abstractmethod
    def run_command_on_nodes(
        self,
        command: str,
        nodes: list[str],
        timeout: float = 30.0,
    ) -> dict[str, CommandResult]:
        """Run a command on multiple nodes in parallel."""

    # --- File Operations ---

    @abc.abstractmethod
    def upload_file(
        self,
        local_path: str,
        remote_path: str,
        node: str | None = None,
    ) -> bool:
        """Upload a file to the cluster."""

    @abc.abstractmethod
    def download_file(
        self,
        remote_path: str,
        local_path: str,
        node: str | None = None,
    ) -> bool:
        """Download a file from the cluster."""

    # --- Health / Status ---

    @abc.abstractmethod
    def is_healthy(self) -> bool:
        """Quick health check — can we reach the cluster?"""

    @abc.abstractmethod
    def get_cluster_info(self) -> dict[str, Any]:
        """Get cluster-level metadata (version, scheduler info, etc.)."""

    # ── Optional enriched operations ─────────────────────────────────────
    # Concrete defaults — providers override what they support.
    # Inspired by BCM's rich node management, GPU telemetry, power control,
    # and monitoring capabilities.

    # --- Node Management ---

    def drain_node(self, node_name: str, reason: str = "") -> bool:
        """Drain a node — remove from scheduling but let running jobs finish.

        SLURM: ``scontrol update NodeName=<n> State=DRAIN Reason=<r>``
        K8s:   ``kubectl cordon <n>``
        """
        logger.warning("drain_node() not implemented by %s", self.name)
        return False

    def resume_node(self, node_name: str) -> bool:
        """Resume a drained/cordoned node — make it schedulable again.

        SLURM: ``scontrol update NodeName=<n> State=RESUME``
        K8s:   ``kubectl uncordon <n>``
        """
        logger.warning("resume_node() not implemented by %s", self.name)
        return False

    # --- Power Management ---

    def power_on(self, node_name: str) -> bool:
        """Power on a node (via IPMI/BMC or scheduler integration)."""
        logger.warning("power_on() not implemented by %s", self.name)
        return False

    def power_off(self, node_name: str, force: bool = False) -> bool:
        """Power off a node (graceful unless *force* is True)."""
        logger.warning("power_off() not implemented by %s", self.name)
        return False

    def power_cycle(self, node_name: str) -> bool:
        """Power cycle (reboot) a node."""
        logger.warning("power_cycle() not implemented by %s", self.name)
        return False

    # --- GPU Telemetry ---

    def get_gpu_info(self, node: str | None = None) -> list[GPUInfo]:
        """Get per-GPU hardware + live telemetry for a node.

        When *node* is ``None``, query the head node / first available.
        Returns one :class:`GPUInfo` per physical GPU.
        """
        return []

    def get_gpu_summary(self) -> dict[str, Any]:
        """Return a cluster-wide GPU summary (model, count, memory, driver).

        Default implementation runs ``nvidia-smi`` on the head node
        via :meth:`run_command` and parses the CSV output.
        """
        result = self.run_command(
            "nvidia-smi "
            "--query-gpu=name,memory.total,driver_version,count "
            "--format=csv,noheader,nounits",
            timeout=15,
        )
        if result.exit_code != 0 or not result.stdout.strip():
            return {
                "gpu_model": "Unknown",
                "gpu_count": 0,
                "gpu_memory": "N/A",
                "driver_version": "N/A",
                "source": "unavailable",
            }

        lines = [
            ln.strip() for ln in result.stdout.strip().splitlines()
            if ln.strip()
        ]
        parts = [p.strip() for p in lines[0].split(",")]
        if len(parts) < 3:
            return {
                "gpu_model": "Unknown",
                "gpu_count": len(lines),
                "gpu_memory": "N/A",
                "driver_version": "N/A",
                "source": "nvidia-smi",
            }

        gpu_model = parts[0]
        gpu_memory_mib = parts[1]
        driver_version = parts[2]
        try:
            gpu_count = int(parts[3]) if len(parts) >= 4 else len(lines)
        except (ValueError, IndexError):
            gpu_count = len(lines)

        try:
            mem_gib = int(gpu_memory_mib) / 1024
            gpu_memory = (
                f"{mem_gib:.0f} GiB"
                if mem_gib == int(mem_gib)
                else f"{mem_gib:.1f} GiB"
            )
        except (ValueError, TypeError):
            gpu_memory = f"{gpu_memory_mib} MiB"

        return {
            "gpu_model": gpu_model,
            "gpu_count": gpu_count,
            "gpu_memory": gpu_memory,
            "driver_version": driver_version,
            "source": "nvidia-smi",
        }

    # --- Monitoring / Metrics ---

    def get_node_metrics(self, node_name: str) -> NodeMetrics | None:
        """Get point-in-time metrics for a node.

        Default implementation runs common Linux commands via
        :meth:`run_command` and parses the output.
        """
        result = self.run_command(
            "nproc 2>/dev/null; echo '---';"
            "free -m 2>/dev/null | awk '/^Mem:/{print $2,$3}'; echo '---';"
            "cat /proc/loadavg 2>/dev/null; echo '---';"
            "df --output=pcent / 2>/dev/null | tail -1",
            node=node_name,
            timeout=15,
        )
        if result.exit_code != 0:
            return None

        import time
        metrics = NodeMetrics(hostname=node_name, timestamp=time.time())

        sections = result.stdout.split("---")
        # CPU count not directly in NodeMetrics, but used for context
        if len(sections) > 1:
            mem_line = sections[1].strip()
            parts = mem_line.split()
            if len(parts) >= 2:
                try:
                    total = int(parts[0])
                    used = int(parts[1])
                    if total:
                        metrics.memory_usage_percent = used / total * 100
                except ValueError:
                    pass

        if len(sections) > 2:
            load_line = sections[2].strip()
            parts = load_line.split()
            try:
                metrics.load_average = [float(x) for x in parts[:3]]
            except (ValueError, IndexError):
                pass

        if len(sections) > 3:
            disk_line = sections[3].strip().replace("%", "")
            try:
                metrics.disk_usage_percent = float(disk_line)
            except ValueError:
                pass

        return metrics

    def get_cluster_metrics(self) -> dict[str, NodeMetrics]:
        """Get metrics for all cluster nodes.

        Default implementation calls :meth:`get_node_metrics` for each
        node returned by :meth:`get_nodes`.  Providers with bulk query
        support (e.g. Prometheus, BCM monitoring) should override this
        for efficiency.
        """
        results: dict[str, NodeMetrics] = {}
        for node in self.get_nodes():
            m = self.get_node_metrics(node.name)
            if m:
                results[node.name] = m
        return results
