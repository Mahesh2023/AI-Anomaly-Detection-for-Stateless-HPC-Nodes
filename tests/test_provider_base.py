"""Tests for provider base classes and data types.

Validates the abstract interfaces, enumerations, dataclasses, and
serialisation methods defined in ``providers/base.py``.
"""
from __future__ import annotations

import abc

import pytest

from providers.base import (
    ClusterProvider,
    ClusterType,
    CommandResult,
    GPUInfo,
    JobInfo,
    JobState,
    NodeInfo,
    NodeMetrics,
    NodeState,
    ResourcePool,
)

# ── ClusterType enum ─────────────────────────────────────────────────────


class TestClusterType:
    def test_slurm_value(self):
        assert ClusterType.SLURM.value == "slurm"

    def test_kubernetes_value(self):
        assert ClusterType.KUBERNETES.value == "kubernetes"

    def test_standalone_value(self):
        assert ClusterType.STANDALONE.value == "standalone"

    def test_cluster_type_count(self):
        """There should be exactly 3 cluster types."""
        assert len(ClusterType) == 3

    def test_from_value_slurm(self):
        assert ClusterType("slurm") is ClusterType.SLURM

    def test_from_value_kubernetes(self):
        assert ClusterType("kubernetes") is ClusterType.KUBERNETES

    def test_from_value_standalone(self):
        assert ClusterType("standalone") is ClusterType.STANDALONE

    def test_invalid_value_raises(self):
        with pytest.raises(ValueError):
            ClusterType("invalid_type")


# ── NodeState enum ───────────────────────────────────────────────────────


class TestNodeState:
    def test_all_states_exist(self):
        states = [
            "IDLE", "ALLOCATED", "MIXED", "DOWN", "DRAINING",
            "DRAINED", "UNKNOWN", "READY", "NOT_READY", "CORDONED",
        ]
        for s in states:
            assert hasattr(NodeState, s), f"NodeState missing {s}"

    def test_idle_value(self):
        assert NodeState.IDLE.value == "idle"

    def test_allocated_value(self):
        assert NodeState.ALLOCATED.value == "allocated"

    def test_down_value(self):
        assert NodeState.DOWN.value == "down"

    def test_ready_value(self):
        assert NodeState.READY.value == "ready"

    def test_not_ready_value(self):
        assert NodeState.NOT_READY.value == "not_ready"

    def test_cordoned_value(self):
        assert NodeState.CORDONED.value == "cordoned"

    def test_state_count(self):
        """There should be exactly 10 node states."""
        assert len(NodeState) == 10


# ── JobState enum ────────────────────────────────────────────────────────


class TestJobState:
    def test_all_states_exist(self):
        states = [
            "PENDING", "RUNNING", "COMPLETED", "FAILED",
            "CANCELLED", "TIMEOUT", "UNKNOWN",
        ]
        for s in states:
            assert hasattr(JobState, s), f"JobState missing {s}"

    def test_running_value(self):
        assert JobState.RUNNING.value == "running"

    def test_pending_value(self):
        assert JobState.PENDING.value == "pending"

    def test_completed_value(self):
        assert JobState.COMPLETED.value == "completed"

    def test_failed_value(self):
        assert JobState.FAILED.value == "failed"

    def test_cancelled_value(self):
        assert JobState.CANCELLED.value == "cancelled"

    def test_timeout_value(self):
        assert JobState.TIMEOUT.value == "timeout"

    def test_state_count(self):
        assert len(JobState) == 7


# ── NodeInfo dataclass ───────────────────────────────────────────────────


class TestNodeInfo:
    def test_creation(self):
        node = NodeInfo(name="node01", state=NodeState.IDLE, cpus=64, memory_mb=256000)
        assert node.name == "node01"
        assert node.state == NodeState.IDLE
        assert node.cpus == 64
        assert node.memory_mb == 256000

    def test_defaults(self):
        node = NodeInfo(name="n", state=NodeState.UNKNOWN)
        assert node.cpus == 0
        assert node.memory_mb == 0
        assert node.gpus == 0
        assert node.labels == {}
        assert node.addresses == []
        assert node.partition == ""
        assert node.extra == {}

    def test_to_dict(self):
        node = NodeInfo(name="node01", state=NodeState.IDLE, cpus=32)
        d = node.to_dict()
        assert d["name"] == "node01"
        assert d["state"] == "idle"
        assert d["cpus"] == 32

    def test_to_dict_has_all_fields(self):
        node = NodeInfo(name="x", state=NodeState.DOWN)
        d = node.to_dict()
        expected_keys = {
            "name", "state", "cpus", "memory_mb", "gpus",
            "labels", "addresses", "partition",
            "bmc_ip", "os_version", "kernel_version", "uptime_seconds",
            "extra",
        }
        assert set(d.keys()) == expected_keys

    def test_to_dict_state_is_string(self):
        node = NodeInfo(name="n", state=NodeState.ALLOCATED)
        d = node.to_dict()
        assert isinstance(d["state"], str)
        assert d["state"] == "allocated"

    def test_labels_and_addresses(self):
        node = NodeInfo(
            name="gpu-node",
            state=NodeState.MIXED,
            labels={"gpu": "a100", "zone": "us-east"},
            addresses=["10.0.0.1", "192.168.1.1"],
        )
        assert node.labels["gpu"] == "a100"
        assert len(node.addresses) == 2

    def test_extra_field(self):
        node = NodeInfo(
            name="n", state=NodeState.IDLE,
            extra={"vendor": "Dell", "model": "R750"},
        )
        assert node.extra["vendor"] == "Dell"

    def test_partition_field(self):
        node = NodeInfo(name="n01", state=NodeState.IDLE, partition="gpu-partition")
        assert node.partition == "gpu-partition"


# ── JobInfo dataclass ────────────────────────────────────────────────────


class TestJobInfo:
    def test_creation(self):
        job = JobInfo(job_id="123", name="test", state=JobState.RUNNING)
        assert job.job_id == "123"
        assert job.name == "test"
        assert job.state == JobState.RUNNING

    def test_defaults(self):
        job = JobInfo(job_id="1")
        assert job.name == ""
        assert job.state == JobState.UNKNOWN
        assert job.node == ""
        assert job.partition == ""
        assert job.submit_time == ""
        assert job.start_time == ""
        assert job.end_time == ""
        assert job.exit_code is None
        assert job.output == ""
        assert job.error == ""
        assert job.extra == {}

    def test_to_dict(self):
        job = JobInfo(job_id="123", state=JobState.COMPLETED)
        d = job.to_dict()
        assert d["job_id"] == "123"
        assert d["state"] == "completed"

    def test_to_dict_has_expected_keys(self):
        job = JobInfo(job_id="42")
        d = job.to_dict()
        expected_keys = {
            "job_id", "name", "state", "node", "partition",
            "submit_time", "start_time", "end_time", "exit_code", "extra",
        }
        assert set(d.keys()) == expected_keys

    def test_exit_code(self):
        job = JobInfo(job_id="5", exit_code=0)
        assert job.exit_code == 0
        d = job.to_dict()
        assert d["exit_code"] == 0

    def test_failed_job(self):
        job = JobInfo(
            job_id="99", name="broken", state=JobState.FAILED,
            exit_code=1, error="OOM killed",
        )
        assert job.state == JobState.FAILED
        assert job.exit_code == 1
        assert job.error == "OOM killed"


# ── ResourcePool dataclass ───────────────────────────────────────────────


class TestResourcePool:
    def test_creation(self):
        pool = ResourcePool(name="gpu", total_nodes=10, available_nodes=5)
        assert pool.name == "gpu"
        assert pool.total_nodes == 10
        assert pool.available_nodes == 5

    def test_defaults(self):
        pool = ResourcePool(name="default")
        assert pool.total_nodes == 0
        assert pool.available_nodes == 0
        assert pool.total_cpus == 0
        assert pool.total_gpus == 0
        assert pool.is_default is False
        assert pool.extra == {}

    def test_to_dict(self):
        pool = ResourcePool(name="default", is_default=True)
        d = pool.to_dict()
        assert d["is_default"] is True
        assert d["name"] == "default"

    def test_to_dict_has_expected_keys(self):
        pool = ResourcePool(name="x")
        d = pool.to_dict()
        expected = {
            "name", "total_nodes", "available_nodes",
            "total_cpus", "total_gpus", "is_default", "extra",
        }
        assert set(d.keys()) == expected

    def test_gpu_pool(self):
        pool = ResourcePool(
            name="gpu-pool", total_nodes=4,
            available_nodes=2, total_gpus=32,
        )
        assert pool.total_gpus == 32
        d = pool.to_dict()
        assert d["total_gpus"] == 32


# ── CommandResult dataclass ──────────────────────────────────────────────


class TestCommandResult:
    def test_creation(self):
        r = CommandResult(exit_code=0, stdout="ok", stderr="")
        assert r.exit_code == 0
        assert r.stdout == "ok"
        assert r.stderr == ""

    def test_defaults(self):
        r = CommandResult(exit_code=1, stdout="", stderr="err")
        assert r.host == ""
        assert r.duration == 0.0

    def test_with_host_and_duration(self):
        r = CommandResult(
            exit_code=0, stdout="output", stderr="",
            host="node01", duration=2.5,
        )
        assert r.host == "node01"
        assert r.duration == 2.5


# ── ClusterProvider ABC ─────────────────────────────────────────────────


class TestClusterProviderABC:
    def test_cannot_instantiate_abc(self):
        """ClusterProvider cannot be instantiated directly."""
        with pytest.raises(TypeError):
            ClusterProvider()

    def test_is_abstract(self):
        """ClusterProvider is an ABC."""
        assert abc.ABC in ClusterProvider.__mro__

    def test_required_abstract_methods(self):
        """All required abstract methods are declared."""
        required = {
            "cluster_type", "name",
            "get_nodes", "get_node", "get_idle_nodes", "get_node_count",
            "get_resource_pools", "get_default_pool",
            "submit_job", "get_job", "cancel_job", "wait_for_job", "get_job_output",
            "run_command", "run_command_on_nodes",
            "upload_file", "download_file",
            "is_healthy", "get_cluster_info",
        }
        # abstractmethods is on the class itself
        abstract = getattr(ClusterProvider, "__abstractmethods__", set())
        for method in required:
            assert method in abstract, f"{method} should be abstract"

    def test_concrete_subclass_requires_all_methods(self):
        """Subclass missing any abstract method cannot be instantiated."""

        class IncompleteProvider(ClusterProvider):
            @property
            def cluster_type(self):
                return ClusterType.STANDALONE

            @property
            def name(self):
                return "incomplete"

        with pytest.raises(TypeError):
            IncompleteProvider()


# ── GPUInfo dataclass ─────────────────────────────────────────────────────


class TestGPUInfo:
    """Tests for the GPUInfo dataclass."""

    def test_defaults(self):
        gpu = GPUInfo()
        assert gpu.index == 0
        assert gpu.name == ""
        assert gpu.memory_total_mb == 0
        assert gpu.memory_used_mb == 0
        assert gpu.utilization_percent == 0.0
        assert gpu.temperature_c == 0.0
        assert gpu.power_draw_w == 0.0
        assert gpu.power_limit_w == 0.0
        assert gpu.driver_version == ""
        assert gpu.pci_bus_id == ""
        assert gpu.ecc_errors == 0
        assert gpu.extra == {}

    def test_creation_with_values(self):
        gpu = GPUInfo(
            index=0,
            name="NVIDIA H100 80GB HBM3",
            memory_total_mb=81559,
            memory_used_mb=1024,
            utilization_percent=45.3,
            temperature_c=62.0,
            power_draw_w=350.5,
            power_limit_w=700.0,
            driver_version="550.54.15",
            pci_bus_id="00000000:3B:00.0",
            ecc_errors=0,
        )
        assert gpu.name == "NVIDIA H100 80GB HBM3"
        assert gpu.memory_total_mb == 81559
        assert gpu.utilization_percent == 45.3

    def test_to_dict(self):
        gpu = GPUInfo(index=1, name="A100", utilization_percent=99.99)
        d = gpu.to_dict()
        expected_keys = {
            "index", "name", "memory_total_mb", "memory_used_mb",
            "utilization_percent", "temperature_c", "power_draw_w",
            "power_limit_w", "driver_version", "pci_bus_id",
            "ecc_errors", "extra",
        }
        assert set(d.keys()) == expected_keys
        assert d["index"] == 1
        assert d["name"] == "A100"
        assert d["utilization_percent"] == 100.0  # rounded to 1 decimal

    def test_to_dict_rounding(self):
        gpu = GPUInfo(
            temperature_c=62.456,
            power_draw_w=350.789,
        )
        d = gpu.to_dict()
        assert d["temperature_c"] == 62.5
        assert d["power_draw_w"] == 350.8

    def test_extra_field(self):
        gpu = GPUInfo(extra={"compute_mode": "Default"})
        assert gpu.extra["compute_mode"] == "Default"
        assert gpu.to_dict()["extra"] == {"compute_mode": "Default"}


# ── NodeMetrics dataclass ─────────────────────────────────────────────────


class TestNodeMetrics:
    """Tests for the NodeMetrics dataclass."""

    def test_creation_minimal(self):
        m = NodeMetrics(hostname="node01")
        assert m.hostname == "node01"
        assert m.timestamp == 0.0
        assert m.cpu_usage_percent == 0.0
        assert m.memory_usage_percent == 0.0
        assert m.disk_usage_percent == 0.0
        assert m.load_average == []
        assert m.network_rx_bytes == 0
        assert m.network_tx_bytes == 0
        assert m.gpu_info == []
        assert m.extra == {}

    def test_creation_full(self):
        gpu = GPUInfo(index=0, name="H100")
        m = NodeMetrics(
            hostname="gpu-node01",
            timestamp=1700000000.0,
            cpu_usage_percent=85.5,
            memory_usage_percent=72.3,
            disk_usage_percent=45.0,
            load_average=[4.2, 3.8, 3.5],
            network_rx_bytes=1_000_000,
            network_tx_bytes=500_000,
            gpu_info=[gpu],
            extra={"source": "prometheus"},
        )
        assert m.hostname == "gpu-node01"
        assert len(m.gpu_info) == 1
        assert m.gpu_info[0].name == "H100"

    def test_to_dict(self):
        gpu = GPUInfo(index=0, name="V100")
        m = NodeMetrics(
            hostname="node01",
            cpu_usage_percent=50.555,
            gpu_info=[gpu],
        )
        d = m.to_dict()
        expected_keys = {
            "hostname", "timestamp", "cpu_usage_percent",
            "memory_usage_percent", "disk_usage_percent", "load_average",
            "network_rx_bytes", "network_tx_bytes", "gpu_info", "extra",
        }
        assert set(d.keys()) == expected_keys
        assert d["cpu_usage_percent"] == 50.6  # rounded
        assert len(d["gpu_info"]) == 1
        assert d["gpu_info"][0]["name"] == "V100"

    def test_to_dict_rounding(self):
        m = NodeMetrics(
            hostname="node01",
            cpu_usage_percent=33.333,
            memory_usage_percent=66.666,
            disk_usage_percent=99.999,
        )
        d = m.to_dict()
        assert d["cpu_usage_percent"] == 33.3
        assert d["memory_usage_percent"] == 66.7
        assert d["disk_usage_percent"] == 100.0


# ── Enriched NodeInfo fields ──────────────────────────────────────────────


class TestNodeInfoEnrichedFields:
    """Tests for the BCM-inspired enriched fields on NodeInfo."""

    def test_new_fields_have_defaults(self):
        node = NodeInfo(name="n01", state=NodeState.IDLE)
        assert node.bmc_ip == ""
        assert node.os_version == ""
        assert node.kernel_version == ""
        assert node.uptime_seconds == 0.0

    def test_new_fields_with_values(self):
        node = NodeInfo(
            name="n01",
            state=NodeState.IDLE,
            bmc_ip="10.0.1.100",
            os_version="Rocky Linux 9.2",
            kernel_version="5.14.0-284.el9.x86_64",
            uptime_seconds=86400.0,
        )
        assert node.bmc_ip == "10.0.1.100"
        assert node.os_version == "Rocky Linux 9.2"
        assert node.kernel_version == "5.14.0-284.el9.x86_64"
        assert node.uptime_seconds == 86400.0

    def test_to_dict_includes_enriched_fields(self):
        node = NodeInfo(
            name="n01",
            state=NodeState.IDLE,
            bmc_ip="10.0.1.100",
        )
        d = node.to_dict()
        assert "bmc_ip" in d
        assert "os_version" in d
        assert "kernel_version" in d
        assert "uptime_seconds" in d
        assert d["bmc_ip"] == "10.0.1.100"


# ── Default enriched method behaviour ─────────────────────────────────────


class TestClusterProviderEnrichedDefaults:
    """Verify that the concrete default methods behave correctly."""

    @pytest.fixture()
    def provider(self):
        """Minimal concrete provider just for testing defaults."""
        from providers.standalone import StandaloneProvider
        return StandaloneProvider()

    def test_drain_node_default_returns_false(self, provider):
        assert provider.drain_node("node01") is False

    def test_resume_node_default_returns_false(self, provider):
        assert provider.resume_node("node01") is False

    def test_power_on_default_returns_false(self, provider):
        assert provider.power_on("node01") is False

    def test_power_off_default_returns_false(self, provider):
        assert provider.power_off("node01") is False

    def test_power_off_force_default_returns_false(self, provider):
        assert provider.power_off("node01", force=True) is False

    def test_power_cycle_default_returns_false(self, provider):
        assert provider.power_cycle("node01") is False

    def test_get_gpu_info_default_returns_empty_list(self, provider):
        assert provider.get_gpu_info() == []
        assert provider.get_gpu_info(node="node01") == []

    def test_get_gpu_summary_default_fallback(self, provider):
        # StandaloneProvider.run_command returns rc=-1 so get_gpu_summary
        # should return the "unavailable" fallback.
        summary = provider.get_gpu_summary()
        assert summary["source"] == "unavailable"
        assert summary["gpu_count"] == 0

    def test_get_node_metrics_default_fallback(self, provider):
        # Standalone run_command returns rc=-1 → None
        assert provider.get_node_metrics("node01") is None

    def test_get_cluster_metrics_default_returns_empty(self, provider):
        # Standalone has no nodes → empty dict
        assert provider.get_cluster_metrics() == {}
