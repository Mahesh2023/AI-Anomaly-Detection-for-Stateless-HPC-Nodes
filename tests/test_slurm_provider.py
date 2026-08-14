"""Tests for the SLURM provider (``providers/slurm.py``).

All SSH calls are mocked — no cluster connectivity is required.
"""
from __future__ import annotations

from unittest import mock

import pytest

from providers.base import (
    ClusterType,
    CommandResult,
    JobState,
    NodeState,
)
from providers.slurm import (
    SlurmProvider,
    _map_job_state,
    _map_node_state,
)

# ── Fixtures ──────────────────────────────────────────────────────────────


@pytest.fixture
def provider():
    """Create a SlurmProvider with explicit settings (no env-var reads)."""
    return SlurmProvider(
        controller="root@10.0.0.1",
        remote_dir="/root/slurm_jobs",
        ssh_timeout=30,
        poll_interval=1,
        max_queue_min=5,
    )


# Helper to mock ssh_run / ssh_run_on_node
def _mock_ssh(rc=0, stdout="", stderr=""):
    """Return a patch that replaces ssh_run with a fixed result."""
    return mock.patch(
        "ssh_utils.ssh_run",
        return_value=(rc, stdout, stderr),
    )


def _mock_ssh_on_node(rc=0, stdout="", stderr=""):
    return mock.patch(
        "ssh_utils.ssh_run_on_node",
        return_value=(rc, stdout, stderr),
    )


# ── Provider identity ────────────────────────────────────────────────────


class TestSlurmProviderIdentity:
    def test_cluster_type(self, provider):
        assert provider.cluster_type == ClusterType.SLURM

    def test_name_contains_controller(self, provider):
        assert "10.0.0.1" in provider.name

    def test_name_is_string(self, provider):
        assert isinstance(provider.name, str)


# ── Node state mapping ───────────────────────────────────────────────────


class TestNodeStateMapping:
    @pytest.mark.parametrize("raw,expected", [
        ("idle", NodeState.IDLE),
        ("idle~", NodeState.IDLE),
        ("idle*", NodeState.IDLE),
        ("alloc", NodeState.ALLOCATED),
        ("allocated", NodeState.ALLOCATED),
        ("mix", NodeState.MIXED),
        ("mixed", NodeState.MIXED),
        ("down", NodeState.DOWN),
        ("down*", NodeState.DOWN),
        ("drain", NodeState.DRAINING),
        ("drng", NodeState.DRAINING),
        ("drained", NodeState.DRAINED),
        ("comp", NodeState.ALLOCATED),
        ("completing", NodeState.ALLOCATED),
        ("UNKNOWN_STATE", NodeState.UNKNOWN),
        ("", NodeState.UNKNOWN),
    ])
    def test_state_mapping(self, raw, expected):
        assert _map_node_state(raw) == expected


# ── Job state mapping ────────────────────────────────────────────────────


class TestJobStateMapping:
    @pytest.mark.parametrize("raw,expected", [
        ("PENDING", JobState.PENDING),
        ("RUNNING", JobState.RUNNING),
        ("COMPLETED", JobState.COMPLETED),
        ("FAILED", JobState.FAILED),
        ("CANCELLED", JobState.CANCELLED),
        ("CANCELLED+", JobState.CANCELLED),
        ("TIMEOUT", JobState.TIMEOUT),
        ("NODE_FAIL", JobState.FAILED),
        ("CONFIGURING", JobState.PENDING),
        ("COMPLETING", JobState.RUNNING),
        ("SUSPENDED", JobState.PENDING),
        ("PREEMPTED", JobState.CANCELLED),
        ("CANCELLED by 1000", JobState.CANCELLED),
        ("", JobState.UNKNOWN),
    ])
    def test_job_state_mapping(self, raw, expected):
        assert _map_job_state(raw) == expected


# ── get_nodes ─────────────────────────────────────────────────────────────


class TestGetNodes:
    SINFO_OUTPUT = (
        "node01|idle|64|256000|gpu:a100:4|gpu*\n"
        "node02|alloc|64|256000|gpu:a100:4|gpu*\n"
        "node03|down*|128|512000|(null)|cpu\n"
    )

    def test_parses_nodes(self, provider):
        with _mock_ssh(0, self.SINFO_OUTPUT):
            nodes = provider.get_nodes()
        assert len(nodes) == 3

    def test_node_names(self, provider):
        with _mock_ssh(0, self.SINFO_OUTPUT):
            nodes = provider.get_nodes()
        names = [n.name for n in nodes]
        assert "node01" in names
        assert "node02" in names
        assert "node03" in names

    def test_node_states(self, provider):
        with _mock_ssh(0, self.SINFO_OUTPUT):
            nodes = provider.get_nodes()
        states = {n.name: n.state for n in nodes}
        assert states["node01"] == NodeState.IDLE
        assert states["node02"] == NodeState.ALLOCATED
        assert states["node03"] == NodeState.DOWN

    def test_gpu_parsing(self, provider):
        with _mock_ssh(0, self.SINFO_OUTPUT):
            nodes = provider.get_nodes()
        gpu_counts = {n.name: n.gpus for n in nodes}
        assert gpu_counts["node01"] == 4
        assert gpu_counts["node03"] == 0

    def test_cpu_and_memory(self, provider):
        with _mock_ssh(0, self.SINFO_OUTPUT):
            nodes = provider.get_nodes()
        n1 = [n for n in nodes if n.name == "node01"][0]
        assert n1.cpus == 64
        assert n1.memory_mb == 256000

    def test_partition_field(self, provider):
        with _mock_ssh(0, self.SINFO_OUTPUT):
            nodes = provider.get_nodes()
        n1 = [n for n in nodes if n.name == "node01"][0]
        assert n1.partition == "gpu"  # stripped trailing *

    def test_empty_on_failure(self, provider):
        with _mock_ssh(1, "", "connection refused"):
            nodes = provider.get_nodes()
        assert nodes == []

    def test_skips_duplicate_nodes(self, provider):
        dupes = "node01|idle|64|256000|(null)|part\nnode01|idle|64|256000|(null)|part\n"
        with _mock_ssh(0, dupes):
            nodes = provider.get_nodes()
        assert len(nodes) == 1

    def test_skips_malformed_lines(self, provider):
        bad = "node01|idle|64|256000|gpu:2|part\nBADLINE\nshort|line\n"
        with _mock_ssh(0, bad):
            nodes = provider.get_nodes()
        assert len(nodes) == 1


# ── get_idle_nodes ────────────────────────────────────────────────────────


class TestGetIdleNodes:
    IDLE_OUTPUT = "node01|64|256000|gpu:a100:4|gpu\nnode03|128|512000|(null)|cpu\n"

    def test_returns_idle_nodes_only(self, provider):
        with _mock_ssh(0, self.IDLE_OUTPUT):
            nodes = provider.get_idle_nodes()
        assert all(n.state == NodeState.IDLE for n in nodes)
        assert len(nodes) == 2

    def test_sorted_by_name(self, provider):
        with _mock_ssh(0, self.IDLE_OUTPUT):
            nodes = provider.get_idle_nodes()
        names = [n.name for n in nodes]
        assert names == sorted(names)

    def test_empty_on_failure(self, provider):
        with _mock_ssh(1, "", "error"):
            nodes = provider.get_idle_nodes()
        assert nodes == []


# ── get_resource_pools ────────────────────────────────────────────────────


class TestGetResourcePools:
    PARTITION_OUTPUT = (
        "gpu*|up|4|100/156/0/256|gpu:a100:4\n"
        "cpu|up|8|0/512/0/512|(null)\n"
    )

    def test_parses_partitions(self, provider):
        with _mock_ssh(0, self.PARTITION_OUTPUT):
            pools = provider.get_resource_pools()
        assert len(pools) == 2

    def test_default_partition(self, provider):
        with _mock_ssh(0, self.PARTITION_OUTPUT):
            pools = provider.get_resource_pools()
        defaults = [p for p in pools if p.is_default]
        assert len(defaults) == 1
        assert defaults[0].name == "gpu"

    def test_cpu_parsing(self, provider):
        with _mock_ssh(0, self.PARTITION_OUTPUT):
            pools = provider.get_resource_pools()
        cpu_pool = [p for p in pools if p.name == "cpu"][0]
        assert cpu_pool.total_cpus == 512

    def test_empty_on_failure(self, provider):
        with _mock_ssh(1, "", "error"):
            pools = provider.get_resource_pools()
        assert pools == []


# ── submit_job ────────────────────────────────────────────────────────────


class TestSubmitJob:
    def test_returns_job_id(self, provider):
        with _mock_ssh(0, "Submitted batch job 12345"):
            job_id = provider.submit_job("/path/to/script.sh")
        assert job_id == "12345"

    def test_raises_on_failure(self, provider):
        with _mock_ssh(1, "", "sbatch: error"):
            with pytest.raises(RuntimeError, match="sbatch failed"):
                provider.submit_job("/path/to/script.sh")

    def test_raises_on_unparseable_output(self, provider):
        with _mock_ssh(0, "Something unexpected"):
            with pytest.raises(RuntimeError, match="Could not parse job ID"):
                provider.submit_job("/path/to/script.sh")


# ── get_job ───────────────────────────────────────────────────────────────


class TestGetJob:
    SCONTROL_OUTPUT = (
        "JobId=12345 JobName=test UserId=root(0) GroupId=root(0) MCS_label=N/A\n"
        "   Priority=4294901758 Nice=0 Account=(null) QOS=normal\n"
        "   JobState=RUNNING Reason=None Dependency=(null)\n"
        "   Requeue=1 Restarts=0 BatchFlag=1 Reboot=0 ExitCode=0:0\n"
        "   RunTime=00:05:00 TimeLimit=01:00:00 TimeMin=N/A\n"
        "   SubmitTime=2025-01-15T10:00:00 StartTime=2025-01-15T10:00:30\n"
        "   EndTime=Unknown\n"
        "   BatchHost=node01 NodeList=node01 Partition=gpu\n"
    )

    def test_parses_running_job(self, provider):
        with _mock_ssh(0, self.SCONTROL_OUTPUT):
            job = provider.get_job("12345")
        assert job is not None
        assert job.job_id == "12345"
        assert job.state == JobState.RUNNING
        assert job.name == "test"
        assert job.partition == "gpu"

    def test_returns_none_on_failure(self, provider):
        # First call (scontrol) fails, second call (sacct) fails
        with mock.patch("ssh_utils.ssh_run", side_effect=[
            (1, "", "Invalid job id"),
            (1, "", ""),
        ]):
            job = provider.get_job("99999")
        assert job is None

    def test_falls_back_to_sacct(self, provider):
        sacct_output = "12345|test_job|COMPLETED|node01|gpu|2025-01-15T10:00:00|2025-01-15T10:00:30|2025-01-15T10:30:00|0:0"
        with mock.patch("ssh_utils.ssh_run", side_effect=[
            (1, "", "Invalid job id"),  # scontrol fails
            (0, sacct_output, ""),       # sacct succeeds
        ]):
            job = provider.get_job("12345")
        assert job is not None
        assert job.state == JobState.COMPLETED
        assert job.name == "test_job"


# ── cancel_job ────────────────────────────────────────────────────────────


class TestCancelJob:
    def test_success(self, provider):
        with _mock_ssh(0, ""):
            result = provider.cancel_job("12345")
        assert result is True

    def test_failure(self, provider):
        with _mock_ssh(1, "", "error"):
            result = provider.cancel_job("12345")
        assert result is False


# ── run_command ───────────────────────────────────────────────────────────


class TestRunCommand:
    def test_head_node(self, provider):
        with _mock_ssh(0, "hello", ""):
            result = provider.run_command("echo hello")
        assert isinstance(result, CommandResult)
        assert result.exit_code == 0
        assert result.stdout == "hello"

    def test_specific_node(self, provider):
        with _mock_ssh_on_node(0, "world", ""):
            result = provider.run_command("echo world", node="node01")
        assert result.exit_code == 0
        assert result.stdout == "world"

    def test_records_duration(self, provider):
        with _mock_ssh(0, "ok", ""):
            result = provider.run_command("echo ok")
        assert result.duration >= 0


# ── is_healthy ────────────────────────────────────────────────────────────


class TestIsHealthy:
    def test_healthy(self, provider):
        with _mock_ssh(0, "slurm 23.02.1"):
            assert provider.is_healthy() is True

    def test_unhealthy_nonzero_rc(self, provider):
        with _mock_ssh(1, "", "connection refused"):
            assert provider.is_healthy() is False

    def test_unhealthy_no_slurm_in_output(self, provider):
        with _mock_ssh(0, "some other output"):
            assert provider.is_healthy() is False


# ── get_cluster_info ──────────────────────────────────────────────────────


class TestGetClusterInfo:
    def test_basic_info(self, provider):
        with mock.patch("ssh_utils.ssh_run", side_effect=[
            (0, "slurm 23.02.1", ""),             # version
            (0, "ClusterName = mycluster", ""),     # cluster name
            (0, "10", ""),                          # node count
        ]):
            info = provider.get_cluster_info()
        assert info["type"] == "slurm"
        assert info["controller"] == "root@10.0.0.1"
        assert "slurm_version" in info

    def test_handles_ssh_failures(self, provider):
        with mock.patch("ssh_utils.ssh_run", return_value=(1, "", "err")):
            info = provider.get_cluster_info()
        assert info["type"] == "slurm"
        assert "slurm_version" not in info


# ── get_node ──────────────────────────────────────────────────────────────


class TestGetNode:
    SCONTROL_NODE = (
        "NodeName=node01 Arch=x86_64 CoresPerSocket=32\n"
        "   CPUAlloc=0 CPUTot=64 CPULoad=0.50\n"
        "   RealMemory=256000 State=IDLE\n"
        "   Gres=gpu:a100:4 NodeAddr=10.0.0.10 NodeHostName=node01\n"
        "   Partitions=gpu,cpu\n"
    )

    def test_parses_node_detail(self, provider):
        with _mock_ssh(0, self.SCONTROL_NODE):
            node = provider.get_node("node01")
        assert node is not None
        assert node.name == "node01"
        assert node.cpus == 64
        assert node.memory_mb == 256000
        assert node.gpus == 4
        assert "10.0.0.10" in node.addresses

    def test_returns_none_on_failure(self, provider):
        with _mock_ssh(1, "", "not found"):
            node = provider.get_node("nonexistent")
        assert node is None


# ── get_node_count ────────────────────────────────────────────────────────


class TestGetNodeCount:
    def test_count(self, provider):
        with _mock_ssh(0, "node01\nnode02\nnode03\n"):
            count = provider.get_node_count()
        assert count == 3

    def test_zero_on_failure(self, provider):
        with _mock_ssh(1, "", "error"):
            count = provider.get_node_count()
        assert count == 0


# ── Exit code parsing ─────────────────────────────────────────────────────


class TestParseExitCode:
    def test_zero(self):
        assert SlurmProvider._parse_exit_code("0:0") == 0

    def test_nonzero(self):
        assert SlurmProvider._parse_exit_code("1:0") == 1

    def test_empty(self):
        assert SlurmProvider._parse_exit_code("") is None

    def test_invalid(self):
        assert SlurmProvider._parse_exit_code("abc") is None


# ── Enriched Operations ──────────────────────────────────────────────────


class TestDrainNode:
    def test_drain_success(self, provider):
        with _mock_ssh(0, ""):
            assert provider.drain_node("node01", reason="maintenance") is True

    def test_drain_failure(self, provider):
        with _mock_ssh(1, "", "Error: Invalid node"):
            assert provider.drain_node("badnode") is False

    def test_drain_default_reason(self, provider):
        with _mock_ssh(0, "") as m:
            provider.drain_node("node01")
            call_args = m.call_args[0][0]
            assert "Drained via provider API" in call_args


class TestResumeNode:
    def test_resume_success(self, provider):
        with _mock_ssh(0, ""):
            assert provider.resume_node("node01") is True

    def test_resume_failure(self, provider):
        with _mock_ssh(1, "", "Error: Invalid node"):
            assert provider.resume_node("badnode") is False


class TestGetGPUInfo:
    _NVIDIA_SMI_OUTPUT = (
        "0, NVIDIA H100 80GB HBM3, 81559, 1024, 45, 62, 350, 700, "
        "550.54.15, 00000000:3B:00.0, 0\n"
        "1, NVIDIA H100 80GB HBM3, 81559, 2048, 78, 65, 420, 700, "
        "550.54.15, 00000000:86:00.0, 0\n"
    )

    def test_get_gpu_info_head_node(self, provider):
        with _mock_ssh(0, self._NVIDIA_SMI_OUTPUT):
            gpus = provider.get_gpu_info()
            assert len(gpus) == 2
            assert gpus[0].index == 0
            assert gpus[0].name == "NVIDIA H100 80GB HBM3"
            assert gpus[0].memory_total_mb == 81559
            assert gpus[0].memory_used_mb == 1024
            assert gpus[0].utilization_percent == 45.0
            assert gpus[0].temperature_c == 62.0
            assert gpus[0].driver_version == "550.54.15"
            assert gpus[1].index == 1
            assert gpus[1].pci_bus_id == "00000000:86:00.0"

    def test_get_gpu_info_specific_node(self, provider):
        with _mock_ssh_on_node(0, self._NVIDIA_SMI_OUTPUT):
            gpus = provider.get_gpu_info(node="gpu-node01")
            assert len(gpus) == 2

    def test_get_gpu_info_nvidia_smi_fails(self, provider):
        with _mock_ssh(1, "", "nvidia-smi not found"):
            assert provider.get_gpu_info() == []

    def test_get_gpu_info_empty_output(self, provider):
        with _mock_ssh(0, ""):
            assert provider.get_gpu_info() == []

    def test_get_gpu_info_malformed_line(self, provider):
        output = "bad,data\n0, H100, 81559, 1024, 45, 62, 350, 700, 550.54.15, bus, 0\n"
        with _mock_ssh(0, output):
            gpus = provider.get_gpu_info()
            assert len(gpus) == 1  # Skips malformed, keeps good

    def test_get_gpu_info_na_values(self, provider):
        output = "0, H100, 81559, [N/A], [N/A], [N/A], [N/A], 700, 550.54.15, bus, [N/A]\n"
        with _mock_ssh(0, output):
            gpus = provider.get_gpu_info()
            assert len(gpus) == 1
            assert gpus[0].memory_used_mb == 0
            assert gpus[0].utilization_percent == 0.0
            assert gpus[0].ecc_errors == 0
