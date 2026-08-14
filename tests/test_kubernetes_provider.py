"""Tests for the Kubernetes cluster provider.

All kubectl calls are mocked — no real cluster needed.
"""
from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from providers.base import (
    ClusterType,
    CommandResult,
    JobInfo,
    JobState,
    NodeInfo,
    NodeState,
)
from providers.kubernetes import (
    KubernetesProvider,
    _parse_k8s_job,
    _parse_k8s_memory,
    _parse_k8s_node,
)

# ─── Fixtures ─────────────────────────────────────────────────────────────


@pytest.fixture
def provider():
    """Create a KubernetesProvider with default settings."""
    return KubernetesProvider(namespace="default")


@pytest.fixture
def sample_node_json():
    """Realistic K8s node JSON (kubectl get node -o json)."""
    return {
        "metadata": {
            "name": "worker-01",
            "labels": {
                "kubernetes.io/os": "linux",
                "kubernetes.io/arch": "amd64",
                "node-role.kubernetes.io/worker": "",
            },
        },
        "spec": {},
        "status": {
            "capacity": {
                "cpu": "64",
                "memory": "131072Mi",
                "nvidia.com/gpu": "4",
            },
            "allocatable": {
                "cpu": "63",
                "memory": "130048Mi",
                "nvidia.com/gpu": "4",
            },
            "conditions": [
                {"type": "Ready", "status": "True"},
                {"type": "MemoryPressure", "status": "False"},
                {"type": "DiskPressure", "status": "False"},
            ],
            "addresses": [
                {"type": "InternalIP", "address": "10.0.1.10"},
                {"type": "Hostname", "address": "worker-01"},
            ],
            "nodeInfo": {
                "containerRuntimeVersion": "containerd://1.7.0",
                "kubeletVersion": "v1.28.4",
            },
        },
    }


@pytest.fixture
def sample_nodes_list(sample_node_json):
    """kubectl get nodes -o json response."""
    node2 = {
        "metadata": {
            "name": "worker-02",
            "labels": {"kubernetes.io/os": "linux", "kubernetes.io/arch": "amd64"},
        },
        "spec": {"unschedulable": True},
        "status": {
            "capacity": {"cpu": "32", "memory": "65536Mi"},
            "allocatable": {"cpu": "31", "memory": "64512Mi"},
            "conditions": [{"type": "Ready", "status": "True"}],
            "addresses": [{"type": "InternalIP", "address": "10.0.1.11"}],
            "nodeInfo": {
                "containerRuntimeVersion": "containerd://1.7.0",
                "kubeletVersion": "v1.28.4",
            },
        },
    }
    return {"items": [sample_node_json, node2]}


@pytest.fixture
def sample_job_json():
    """Realistic K8s Job JSON (kubectl get job -o json)."""
    return {
        "apiVersion": "batch/v1",
        "kind": "Job",
        "metadata": {
            "name": "hpc-job-12345",
            "namespace": "default",
            "creationTimestamp": "2025-01-15T10:00:00Z",
        },
        "spec": {
            "parallelism": 2,
            "completions": 2,
            "backoffLimit": 0,
        },
        "status": {
            "succeeded": 2,
            "active": 0,
            "failed": 0,
            "startTime": "2025-01-15T10:00:05Z",
            "completionTime": "2025-01-15T10:05:00Z",
            "conditions": [
                {"type": "Complete", "status": "True"},
            ],
        },
    }


@pytest.fixture
def sample_namespaces_json():
    """kubectl get namespaces -o json response."""
    return {
        "items": [
            {"metadata": {"name": "default"}},
            {"metadata": {"name": "kube-system"}},
            {"metadata": {"name": "hpc-workloads"}},
        ]
    }


# ─── Properties ───────────────────────────────────────────────────────────


class TestProperties:
    def test_cluster_type(self, provider):
        assert provider.cluster_type == ClusterType.KUBERNETES

    def test_name(self, provider):
        assert provider.name == "Kubernetes"

    def test_implements_cluster_provider(self, provider):
        from providers.base import ClusterProvider
        assert isinstance(provider, ClusterProvider)


# ─── Constructor ──────────────────────────────────────────────────────────


class TestConstructor:
    def test_default_namespace(self):
        p = KubernetesProvider()
        assert p._default_namespace == "default"

    def test_custom_namespace(self):
        p = KubernetesProvider(namespace="hpc")
        assert p._default_namespace == "hpc"

    def test_custom_kubeconfig(self):
        p = KubernetesProvider(kubeconfig="/path/to/config")
        assert p._kubeconfig == "/path/to/config"

    def test_custom_context(self):
        p = KubernetesProvider(context="my-cluster")
        assert p._context == "my-cluster"

    def test_env_namespace(self, monkeypatch):
        monkeypatch.setenv("HPC_K8S_NAMESPACE", "prod-hpc")
        p = KubernetesProvider(namespace="")
        assert p._default_namespace == "prod-hpc"

    def test_env_context(self, monkeypatch):
        monkeypatch.setenv("HPC_K8S_CONTEXT", "remote-cluster")
        p = KubernetesProvider(context="")
        assert p._context == "remote-cluster"


# ─── _kubectl helper ─────────────────────────────────────────────────────


class TestKubectl:
    @patch("providers.kubernetes.subprocess.run")
    def test_basic_command(self, mock_run, provider):
        mock_run.return_value = MagicMock(returncode=0, stdout="ok\n", stderr="")
        rc, out, err = provider._kubectl(["get", "nodes"])
        assert rc == 0
        assert out == "ok\n"
        mock_run.assert_called_once()
        cmd = mock_run.call_args[0][0]
        assert cmd[0] == "kubectl"
        assert "get" in cmd
        assert "nodes" in cmd

    @patch("providers.kubernetes.subprocess.run")
    def test_kubeconfig_flag(self, mock_run):
        p = KubernetesProvider(kubeconfig="/tmp/kube.conf")
        mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
        p._kubectl(["get", "pods"])
        cmd = mock_run.call_args[0][0]
        assert "--kubeconfig" in cmd
        assert "/tmp/kube.conf" in cmd

    @patch("providers.kubernetes.subprocess.run")
    def test_context_flag(self, mock_run):
        p = KubernetesProvider(context="staging")
        mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
        p._kubectl(["get", "pods"])
        cmd = mock_run.call_args[0][0]
        assert "--context" in cmd
        assert "staging" in cmd

    @patch("providers.kubernetes.subprocess.run")
    def test_timeout(self, mock_run, provider):
        from subprocess import TimeoutExpired
        mock_run.side_effect = TimeoutExpired(cmd="kubectl", timeout=30)
        rc, out, err = provider._kubectl(["get", "nodes"])
        assert rc == 1
        assert "timed out" in err

    @patch("providers.kubernetes.subprocess.run")
    def test_kubectl_not_found(self, mock_run, provider):
        mock_run.side_effect = FileNotFoundError()
        rc, out, err = provider._kubectl(["get", "nodes"])
        assert rc == 1
        assert "not found" in err


# ─── _parse_k8s_memory ───────────────────────────────────────────────────


class TestParseK8sMemory:
    def test_ki(self):
        assert _parse_k8s_memory("131072Ki") == 128  # 128 MiB

    def test_mi(self):
        assert _parse_k8s_memory("1024Mi") == 1024

    def test_gi(self):
        assert _parse_k8s_memory("16Gi") == 16384

    def test_ti(self):
        assert _parse_k8s_memory("1Ti") == 1048576

    def test_g_decimal(self):
        assert _parse_k8s_memory("1G") == 1000

    def test_m_decimal(self):
        assert _parse_k8s_memory("512M") == 512

    def test_bytes(self):
        assert _parse_k8s_memory("1073741824") == 1024  # 1 GiB in bytes

    def test_zero(self):
        assert _parse_k8s_memory("0") == 0

    def test_empty(self):
        assert _parse_k8s_memory("") == 0

    def test_invalid(self):
        assert _parse_k8s_memory("notanumber") == 0

    def test_small_ki(self):
        assert _parse_k8s_memory("512Ki") == 0  # 0.5 MiB rounds to 0

    def test_large_gi(self):
        assert _parse_k8s_memory("512Gi") == 524288


# ─── _parse_k8s_node ─────────────────────────────────────────────────────


class TestParseK8sNode:
    def test_ready_node(self, sample_node_json):
        node = _parse_k8s_node(sample_node_json)
        assert isinstance(node, NodeInfo)
        assert node.name == "worker-01"
        assert node.state == NodeState.READY
        assert node.cpus == 63
        assert node.gpus == 4
        assert "10.0.1.10" in node.addresses
        assert node.extra["kubelet_version"] == "v1.28.4"

    def test_cordoned_node(self, sample_node_json):
        sample_node_json["spec"]["unschedulable"] = True
        node = _parse_k8s_node(sample_node_json)
        assert node.state == NodeState.CORDONED

    def test_not_ready_node(self, sample_node_json):
        sample_node_json["status"]["conditions"] = [
            {"type": "Ready", "status": "False"},
        ]
        node = _parse_k8s_node(sample_node_json)
        assert node.state == NodeState.NOT_READY

    def test_no_gpu(self, sample_node_json):
        del sample_node_json["status"]["allocatable"]["nvidia.com/gpu"]
        del sample_node_json["status"]["capacity"]["nvidia.com/gpu"]
        node = _parse_k8s_node(sample_node_json)
        assert node.gpus == 0

    def test_millicore_cpu(self, sample_node_json):
        sample_node_json["status"]["allocatable"]["cpu"] = "4000m"
        node = _parse_k8s_node(sample_node_json)
        assert node.cpus == 4

    def test_labels_preserved(self, sample_node_json):
        node = _parse_k8s_node(sample_node_json)
        assert "kubernetes.io/os" in node.labels


# ─── _parse_k8s_job ──────────────────────────────────────────────────────


class TestParseK8sJob:
    def test_completed_job(self, sample_job_json):
        job = _parse_k8s_job(sample_job_json)
        assert isinstance(job, JobInfo)
        assert job.job_id == "hpc-job-12345"
        assert job.state == JobState.COMPLETED
        assert job.partition == "default"
        assert job.extra["parallelism"] == 2
        assert job.extra["succeeded"] == 2

    def test_running_job(self, sample_job_json):
        sample_job_json["status"] = {"active": 1, "succeeded": 0, "failed": 0}
        job = _parse_k8s_job(sample_job_json)
        assert job.state == JobState.RUNNING

    def test_failed_job(self, sample_job_json):
        sample_job_json["status"] = {"active": 0, "succeeded": 0, "failed": 1}
        job = _parse_k8s_job(sample_job_json)
        assert job.state == JobState.FAILED

    def test_pending_job(self, sample_job_json):
        sample_job_json["status"] = {}
        job = _parse_k8s_job(sample_job_json)
        assert job.state == JobState.PENDING

    def test_unknown_job(self, sample_job_json):
        # Status exists but all zeros
        sample_job_json["status"] = {"active": 0, "succeeded": 0, "failed": 0}
        job = _parse_k8s_job(sample_job_json)
        assert job.state == JobState.UNKNOWN

    def test_completed_via_conditions(self, sample_job_json):
        sample_job_json["status"] = {
            "active": 0,
            "succeeded": 0,
            "failed": 0,
            "conditions": [{"type": "Complete", "status": "True"}],
        }
        job = _parse_k8s_job(sample_job_json)
        assert job.state == JobState.COMPLETED

    def test_failed_via_conditions(self, sample_job_json):
        sample_job_json["status"] = {
            "active": 0,
            "succeeded": 0,
            "failed": 0,
            "conditions": [{"type": "Failed", "status": "True"}],
        }
        job = _parse_k8s_job(sample_job_json)
        assert job.state == JobState.FAILED

    def test_timestamps(self, sample_job_json):
        job = _parse_k8s_job(sample_job_json)
        assert job.submit_time == "2025-01-15T10:00:00Z"
        assert job.start_time == "2025-01-15T10:00:05Z"
        assert job.end_time == "2025-01-15T10:05:00Z"


# ─── get_nodes ────────────────────────────────────────────────────────────


class TestGetNodes:
    def test_get_nodes_success(self, provider, sample_nodes_list):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, json.dumps(sample_nodes_list), "")
            nodes = provider.get_nodes()
        assert len(nodes) == 2
        assert nodes[0].name == "worker-01"
        assert nodes[0].state == NodeState.READY
        assert nodes[1].name == "worker-02"
        assert nodes[1].state == NodeState.CORDONED

    def test_get_nodes_kubectl_fail(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (1, "", "connection refused")
            nodes = provider.get_nodes()
        assert nodes == []

    def test_get_nodes_invalid_json(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, "not json", "")
            nodes = provider.get_nodes()
        assert nodes == []

    def test_get_nodes_empty(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, json.dumps({"items": []}), "")
            nodes = provider.get_nodes()
        assert nodes == []


# ─── get_node ─────────────────────────────────────────────────────────────


class TestGetNode:
    def test_get_node_found(self, provider, sample_node_json):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, json.dumps(sample_node_json), "")
            node = provider.get_node("worker-01")
        assert node is not None
        assert node.name == "worker-01"

    def test_get_node_not_found(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (1, "", "not found")
            node = provider.get_node("nonexistent")
        assert node is None

    def test_get_node_invalid_json(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, "bad json", "")
            node = provider.get_node("worker-01")
        assert node is None


# ─── get_idle_nodes ───────────────────────────────────────────────────────


class TestGetIdleNodes:
    def test_idle_nodes(self, provider, sample_nodes_list):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, json.dumps(sample_nodes_list), "")
            idle = provider.get_idle_nodes()
        # worker-01 is READY (idle), worker-02 is CORDONED (not idle)
        assert len(idle) == 1
        assert idle[0].name == "worker-01"


# ─── get_node_count ───────────────────────────────────────────────────────


class TestGetNodeCount:
    def test_total_count(self, provider, sample_nodes_list):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, json.dumps(sample_nodes_list), "")
            count = provider.get_node_count()
        assert count == 2

    def test_filtered_count(self, provider, sample_nodes_list):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, json.dumps(sample_nodes_list), "")
            count = provider.get_node_count(state=NodeState.READY)
        assert count == 1

    def test_zero_count_state(self, provider, sample_nodes_list):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, json.dumps(sample_nodes_list), "")
            count = provider.get_node_count(state=NodeState.DOWN)
        assert count == 0


# ─── Resource Pools ───────────────────────────────────────────────────────


class TestResourcePools:
    _EMPTY_NODES = json.dumps({"items": []})

    def test_get_resource_pools(self, provider, sample_namespaces_json):
        with patch.object(provider, "_kubectl") as mock:
            mock.side_effect = [
                (0, json.dumps(sample_namespaces_json), ""),  # namespaces
                (0, self._EMPTY_NODES, ""),                    # nodes
            ]
            pools = provider.get_resource_pools()
        assert len(pools) == 3
        names = [p.name for p in pools]
        assert "default" in names
        assert "kube-system" in names
        default_pool = [p for p in pools if p.name == "default"][0]
        assert default_pool.is_default is True

    def test_get_resource_pools_fail(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (1, "", "err")
            pools = provider.get_resource_pools()
        assert pools == []

    def test_get_default_pool(self, provider, sample_namespaces_json):
        with patch.object(provider, "_kubectl") as mock:
            mock.side_effect = [
                (0, json.dumps(sample_namespaces_json), ""),  # namespaces
                (0, self._EMPTY_NODES, ""),                    # nodes
            ]
            pool = provider.get_default_pool()
        assert pool is not None
        assert pool.name == "default"
        assert pool.is_default is True

    def test_get_default_pool_empty(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (1, "", "err")
            pool = provider.get_default_pool()
        assert pool is None

    def test_get_default_pool_fallback_first(self):
        """If no namespace matches default, return first."""
        p = KubernetesProvider(namespace="nonexistent")
        ns_json = {"items": [{"metadata": {"name": "only-ns"}}]}
        with patch.object(p, "_kubectl") as mock:
            mock.side_effect = [
                (0, json.dumps(ns_json), ""),   # namespaces
                (0, self._EMPTY_NODES, ""),      # nodes
                # get_default_pool → get_resource_pools (again)
                (0, json.dumps(ns_json), ""),
                (0, self._EMPTY_NODES, ""),
            ]
            pool = p.get_default_pool()
        assert pool is not None
        assert pool.name == "only-ns"


# ─── Job Operations ──────────────────────────────────────────────────────


class TestJobOperations:
    def test_submit_job_shell_command(self, provider):
        apply_result = json.dumps({"metadata": {"name": "hpc-job-99"}})
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, apply_result, "")
            job_id = provider.submit_job("echo hello", name="hpc-job-99")
        assert job_id == "hpc-job-99"

    def test_submit_job_yaml(self, provider):
        yaml_spec = "apiVersion: batch/v1\nkind: Job\nmetadata:\n  name: yaml-job"
        apply_result = json.dumps({"metadata": {"name": "yaml-job"}})
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, apply_result, "")
            job_id = provider.submit_job(yaml_spec)
        assert job_id == "yaml-job"

    def test_submit_job_json(self, provider):
        json_spec = json.dumps({
            "apiVersion": "batch/v1",
            "kind": "Job",
            "metadata": {"name": "json-job"},
        })
        apply_result = json.dumps({"metadata": {"name": "json-job"}})
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, apply_result, "")
            job_id = provider.submit_job(json_spec)
        assert job_id == "json-job"

    def test_submit_job_failure(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (1, "", "namespace not found")
            with pytest.raises(RuntimeError, match="Failed to submit"):
                provider.submit_job("echo fail")

    def test_submit_job_with_gpu(self, provider):
        apply_result = json.dumps({"metadata": {"name": "gpu-job"}})
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, apply_result, "")
            job_id = provider.submit_job(
                "nvidia-smi", name="gpu-job", gpus_per_node=2
            )
        assert job_id == "gpu-job"

    def test_submit_job_custom_partition(self, provider):
        apply_result = json.dumps({"metadata": {"name": "ns-job"}})
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, apply_result, "")
            job_id = provider.submit_job(
                "echo ok", name="ns-job", partition="hpc-ns"
            )
        assert job_id == "ns-job"
        # Check that -n hpc-ns was passed
        call_args = mock.call_args[0][0]
        ns_idx = call_args.index("-n")
        assert call_args[ns_idx + 1] == "hpc-ns"

    def test_submit_job_parse_text_output(self, provider):
        """Fallback: parse job name from kubectl text output."""
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, "job.batch/my-job created\n", "")
            job_id = provider.submit_job("echo test", name="my-job")
        assert job_id == "my-job"

    def test_submit_job_unparsable_output(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, "something weird", "")
            with pytest.raises(RuntimeError, match="Could not parse job ID"):
                provider.submit_job("echo test")

    def test_get_job_success(self, provider, sample_job_json):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, json.dumps(sample_job_json), "")
            job = provider.get_job("hpc-job-12345")
        assert job is not None
        assert job.job_id == "hpc-job-12345"
        assert job.state == JobState.COMPLETED

    def test_get_job_not_found(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (1, "", "not found")
            job = provider.get_job("nonexistent")
        assert job is None

    def test_get_job_invalid_json(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, "bad json", "")
            job = provider.get_job("bad")
        assert job is None

    def test_cancel_job_success(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, "", "")
            assert provider.cancel_job("job-1") is True

    def test_cancel_job_failure(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (1, "", "error")
            assert provider.cancel_job("job-1") is False


# ─── wait_for_job ─────────────────────────────────────────────────────────


class TestWaitForJob:
    def test_wait_completed_immediately(self, provider, sample_job_json):
        with patch.object(provider, "get_job") as mock_get:
            completed_job = _parse_k8s_job(sample_job_json)
            mock_get.return_value = completed_job
            result = provider.wait_for_job("hpc-job-12345", timeout=10, poll_interval=0.01)
        assert result.state == JobState.COMPLETED

    def test_wait_timeout(self, provider):
        with (
            patch.object(provider, "get_job") as mock_get,
            patch.object(provider, "cancel_job") as mock_cancel,
        ):
            mock_get.return_value = JobInfo(job_id="stuck", state=JobState.RUNNING)
            mock_cancel.return_value = True
            result = provider.wait_for_job("stuck", timeout=0.05, poll_interval=0.01)
        assert result.state == JobState.TIMEOUT
        mock_cancel.assert_called_once_with("stuck")


# ─── get_job_output ───────────────────────────────────────────────────────


class TestGetJobOutput:
    def test_get_job_output_success(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.side_effect = [
                (0, "hpc-job-pod-abc", ""),    # get pods
                (0, "Hello World\n", ""),       # logs
            ]
            stdout, stderr = provider.get_job_output("my-job")
        assert stdout == "Hello World\n"

    def test_get_job_output_no_pods(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (1, "", "no resources found")
            stdout, stderr = provider.get_job_output("missing-job")
        assert stdout == ""
        assert "No pods found" in stderr


# ─── run_command ──────────────────────────────────────────────────────────


class TestRunCommand:
    def test_run_on_node(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, "hostname\n", "")
            result = provider.run_command("hostname", node="worker-01")
        assert isinstance(result, CommandResult)
        assert result.exit_code == 0
        assert result.host == "worker-01"

    def test_run_on_cluster(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, "output", "")
            result = provider.run_command("date")
        assert result.host == "cluster"

    def test_run_command_on_nodes(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, "ok", "")
            results = provider.run_command_on_nodes(
                "uptime", ["node1", "node2"], timeout=5.0
            )
        assert "node1" in results
        assert "node2" in results


# ─── File Operations ─────────────────────────────────────────────────────


class TestFileOperations:
    def test_upload_file_with_node(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, "", "")
            assert provider.upload_file("/tmp/data.txt", "/data/data.txt", node="pod-1") is True

    def test_upload_file_no_node(self, provider):
        assert provider.upload_file("/tmp/x", "/x") is False

    def test_download_file_with_node(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, "", "")
            assert provider.download_file("/data/out.txt", "/tmp/out.txt", node="pod-1") is True

    def test_download_file_no_node(self, provider):
        assert provider.download_file("/x", "/tmp/x") is False

    def test_upload_file_failure(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (1, "", "error copying")
            assert provider.upload_file("/tmp/x", "/x", node="pod") is False


# ─── Health ───────────────────────────────────────────────────────────────


class TestHealth:
    def test_is_healthy_true(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, "Kubernetes control plane is running", "")
            assert provider.is_healthy() is True

    def test_is_healthy_false(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (1, "", "connection refused")
            assert provider.is_healthy() is False

    def test_get_cluster_info(self, provider):
        version_json = json.dumps({
            "serverVersion": {"gitVersion": "v1.28.4"},
            "clientVersion": {"gitVersion": "v1.28.4"},
        })
        nodes_json = json.dumps({"items": [{"metadata": {"name": "n1"}, "spec": {},
            "status": {"conditions": [{"type": "Ready", "status": "True"}],
                       "capacity": {"cpu": "4", "memory": "8Gi"},
                       "allocatable": {"cpu": "4", "memory": "8Gi"},
                       "addresses": [],
                       "nodeInfo": {"containerRuntimeVersion": "", "kubeletVersion": ""}}}]})
        with patch.object(provider, "_kubectl") as mock:
            mock.side_effect = [
                (0, version_json, ""),             # version
                (0, "cluster info here", ""),       # cluster-info
                (0, nodes_json, ""),                # get nodes (for node_count)
            ]
            info = provider.get_cluster_info()
        assert info["type"] == "kubernetes"
        assert info["server_version"] == "v1.28.4"
        assert info["default_namespace"] == "default"
        assert info["node_count"] == 1


# ── Enriched Operations ──────────────────────────────────────────────────


class TestK8sDrainNode:
    def test_cordon_success(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, "node/node01 cordoned\n", "")
            assert provider.drain_node("node01") is True

    def test_cordon_failure(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (1, "", "Error from server (NotFound)")
            assert provider.drain_node("badnode") is False


class TestK8sResumeNode:
    def test_uncordon_success(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (0, "node/node01 uncordoned\n", "")
            assert provider.resume_node("node01") is True

    def test_uncordon_failure(self, provider):
        with patch.object(provider, "_kubectl") as mock:
            mock.return_value = (1, "", "Error from server (NotFound)")
            assert provider.resume_node("badnode") is False


class TestK8sResourcePoolEnriched:
    """Verify that get_resource_pools now returns non-zero counts."""

    def test_pools_have_node_counts(self, provider, sample_namespaces_json):
        node_json = {
            "items": [
                {
                    "metadata": {"name": "worker-1", "labels": {}},
                    "spec": {},
                    "status": {
                        "conditions": [{"type": "Ready", "status": "True"}],
                        "capacity": {"cpu": "16", "memory": "64Gi", "nvidia.com/gpu": "4"},
                        "allocatable": {"cpu": "16", "memory": "64Gi", "nvidia.com/gpu": "4"},
                        "addresses": [],
                        "nodeInfo": {"containerRuntimeVersion": "", "kubeletVersion": ""},
                    },
                },
                {
                    "metadata": {"name": "worker-2", "labels": {}},
                    "spec": {},
                    "status": {
                        "conditions": [{"type": "Ready", "status": "True"}],
                        "capacity": {"cpu": "8", "memory": "32Gi"},
                        "allocatable": {"cpu": "8", "memory": "32Gi"},
                        "addresses": [],
                        "nodeInfo": {"containerRuntimeVersion": "", "kubeletVersion": ""},
                    },
                },
            ]
        }
        with patch.object(provider, "_kubectl") as mock:
            mock.side_effect = [
                (0, json.dumps(sample_namespaces_json), ""),  # namespaces
                (0, json.dumps(node_json), ""),                # nodes
            ]
            pools = provider.get_resource_pools()

        default = next(p for p in pools if p.is_default)
        assert default.total_nodes == 2
        assert default.available_nodes == 2
        assert default.total_cpus == 24
        assert default.total_gpus == 4

    def test_system_namespaces_have_zero_counts(self, provider, sample_namespaces_json):
        node_json = {
            "items": [
                {
                    "metadata": {"name": "worker-1", "labels": {}},
                    "spec": {},
                    "status": {
                        "conditions": [{"type": "Ready", "status": "True"}],
                        "capacity": {"cpu": "4", "memory": "8Gi"},
                        "allocatable": {"cpu": "4", "memory": "8Gi"},
                        "addresses": [],
                        "nodeInfo": {"containerRuntimeVersion": "", "kubeletVersion": ""},
                    },
                },
            ]
        }
        with patch.object(provider, "_kubectl") as mock:
            mock.side_effect = [
                (0, json.dumps(sample_namespaces_json), ""),
                (0, json.dumps(node_json), ""),
            ]
            pools = provider.get_resource_pools()

        kube_system = next((p for p in pools if p.name == "kube-system"), None)
        assert kube_system is not None
        assert kube_system.total_nodes == 0
        assert kube_system.total_cpus == 0
