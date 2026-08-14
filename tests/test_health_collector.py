"""Tests for agents.collector — generic health data collector.

Covers:
- CollectionMethod enum values
- NodeHealth creation, defaults, to_dict, status fields
- HealthCollector: method detection (ssh/kubectl/local based on env), collect_node dispatch
- _collect_local: reads real /proc files, handles missing files
- _collect_ssh: mock ssh_run calls, parse output
- _collect_kubectl: mock subprocess.run, parse K8s JSON
- _collect_http: mock urllib, parse JSON response
- collect_all: parallel collection, error handling
- _parse_k8s_memory_to_mb: various K8s memory formats
"""
from __future__ import annotations

import json
import os
import time
from unittest import mock

import pytest

from agents.collector import (
    CollectionMethod,
    HealthCollector,
    NodeHealth,
    _parse_k8s_memory_to_mb,
)

# ---------------------------------------------------------------------------
# CollectionMethod enum
# ---------------------------------------------------------------------------

class TestCollectionMethod:
    def test_ssh_value(self):
        assert CollectionMethod.SSH.value == "ssh"

    def test_http_agent_value(self):
        assert CollectionMethod.HTTP_AGENT.value == "http"

    def test_kubectl_exec_value(self):
        assert CollectionMethod.KUBECTL_EXEC.value == "kubectl"

    def test_daemonset_value(self):
        assert CollectionMethod.DAEMONSET.value == "daemonset"

    def test_local_value(self):
        assert CollectionMethod.LOCAL.value == "local"

    def test_from_string_ssh(self):
        assert CollectionMethod("ssh") == CollectionMethod.SSH

    def test_from_string_http(self):
        assert CollectionMethod("http") == CollectionMethod.HTTP_AGENT

    def test_from_string_invalid(self):
        with pytest.raises(ValueError):
            CollectionMethod("nonexistent")

    def test_all_members(self):
        assert len(CollectionMethod) == 5


# ---------------------------------------------------------------------------
# NodeHealth dataclass
# ---------------------------------------------------------------------------

class TestNodeHealth:
    def test_creation_with_hostname(self):
        nh = NodeHealth(hostname="node01")
        assert nh.hostname == "node01"

    def test_default_status(self):
        nh = NodeHealth(hostname="node01")
        assert nh.status == "unknown"

    def test_default_timestamp(self):
        nh = NodeHealth(hostname="node01")
        assert nh.timestamp == 0.0

    def test_default_cpu(self):
        nh = NodeHealth(hostname="x")
        assert nh.cpu_count == 0
        assert nh.cpu_usage_percent == 0.0

    def test_default_memory(self):
        nh = NodeHealth(hostname="x")
        assert nh.memory_total_mb == 0
        assert nh.memory_used_mb == 0
        assert nh.memory_usage_percent == 0.0

    def test_default_disk(self):
        nh = NodeHealth(hostname="x")
        assert nh.disk_total_gb == 0.0
        assert nh.disk_used_gb == 0.0
        assert nh.disk_usage_percent == 0.0

    def test_default_lists_are_independent(self):
        a = NodeHealth(hostname="a")
        b = NodeHealth(hostname="b")
        a.warnings.append("test")
        assert b.warnings == []

    def test_default_gpu(self):
        nh = NodeHealth(hostname="x")
        assert nh.gpu_count == 0
        assert nh.gpu_info == []

    def test_default_scheduler_active(self):
        nh = NodeHealth(hostname="x")
        assert nh.scheduler_active is True

    def test_default_raw(self):
        nh = NodeHealth(hostname="x")
        assert nh.raw == {}

    def test_to_dict_has_all_keys(self):
        nh = NodeHealth(hostname="node01")
        d = nh.to_dict()
        expected_keys = {
            "hostname", "timestamp", "status", "cpu_count",
            "cpu_usage_percent", "memory_total_mb", "memory_used_mb",
            "memory_usage_percent", "disk_total_gb", "disk_used_gb",
            "disk_usage_percent", "load_average", "uptime_seconds",
            "os_version", "kernel_version", "gpu_count", "gpu_info",
            "scheduler_active", "network_interfaces", "services",
            "warnings", "errors",
        }
        assert set(d.keys()) == expected_keys

    def test_to_dict_hostname(self):
        nh = NodeHealth(hostname="node42")
        assert nh.to_dict()["hostname"] == "node42"

    def test_to_dict_rounds_cpu_usage(self):
        nh = NodeHealth(hostname="x", cpu_usage_percent=33.3333)
        assert nh.to_dict()["cpu_usage_percent"] == 33.3

    def test_to_dict_rounds_memory_usage(self):
        nh = NodeHealth(hostname="x", memory_usage_percent=55.5555)
        assert nh.to_dict()["memory_usage_percent"] == 55.6

    def test_to_dict_rounds_disk(self):
        nh = NodeHealth(hostname="x", disk_total_gb=99.999, disk_used_gb=50.555, disk_usage_percent=50.559)
        d = nh.to_dict()
        assert d["disk_total_gb"] == 100.0
        assert d["disk_used_gb"] == 50.6
        assert d["disk_usage_percent"] == 50.6

    def test_to_dict_excludes_raw(self):
        nh = NodeHealth(hostname="x", raw={"foo": "bar"})
        d = nh.to_dict()
        assert "raw" not in d

    def test_to_dict_preserves_warnings(self):
        nh = NodeHealth(hostname="x", warnings=["High load"])
        assert nh.to_dict()["warnings"] == ["High load"]

    def test_to_dict_preserves_errors(self):
        nh = NodeHealth(hostname="x", errors=["Connection refused"])
        assert nh.to_dict()["errors"] == ["Connection refused"]

    def test_custom_status(self):
        nh = NodeHealth(hostname="x", status="critical")
        assert nh.status == "critical"


# ---------------------------------------------------------------------------
# HealthCollector — method detection
# ---------------------------------------------------------------------------

class TestHealthCollectorDetection:
    def test_explicit_method(self):
        hc = HealthCollector(method=CollectionMethod.LOCAL)
        assert hc.method == CollectionMethod.LOCAL

    def test_detect_ssh_default(self):
        env = {"HPC_HEALTH_COLLECTION": "auto", "HPC_CLUSTER_TYPE": "slurm"}
        with mock.patch.dict(os.environ, env, clear=False):
            hc = HealthCollector()
            assert hc.method == CollectionMethod.SSH

    def test_detect_kubectl_kubernetes(self):
        env = {"HPC_HEALTH_COLLECTION": "auto", "HPC_CLUSTER_TYPE": "kubernetes"}
        with mock.patch.dict(os.environ, env, clear=False):
            hc = HealthCollector()
            assert hc.method == CollectionMethod.KUBECTL_EXEC

    def test_detect_kubectl_k8s(self):
        env = {"HPC_HEALTH_COLLECTION": "auto", "HPC_CLUSTER_TYPE": "k8s"}
        with mock.patch.dict(os.environ, env, clear=False):
            hc = HealthCollector()
            assert hc.method == CollectionMethod.KUBECTL_EXEC

    def test_detect_local_standalone(self):
        env = {"HPC_HEALTH_COLLECTION": "auto", "HPC_CLUSTER_TYPE": "standalone"}
        with mock.patch.dict(os.environ, env, clear=False):
            hc = HealthCollector()
            assert hc.method == CollectionMethod.LOCAL

    def test_detect_explicit_env_http(self):
        env = {"HPC_HEALTH_COLLECTION": "http"}
        with mock.patch.dict(os.environ, env, clear=False):
            hc = HealthCollector()
            assert hc.method == CollectionMethod.HTTP_AGENT

    def test_detect_explicit_env_local(self):
        env = {"HPC_HEALTH_COLLECTION": "local"}
        with mock.patch.dict(os.environ, env, clear=False):
            hc = HealthCollector()
            assert hc.method == CollectionMethod.LOCAL

    def test_detect_invalid_env_falls_back(self):
        env = {"HPC_HEALTH_COLLECTION": "bogus", "HPC_CLUSTER_TYPE": "slurm"}
        with mock.patch.dict(os.environ, env, clear=False):
            hc = HealthCollector()
            assert hc.method == CollectionMethod.SSH

    def test_detect_no_env_defaults_ssh(self):
        env = {}
        with mock.patch.dict(os.environ, env, clear=True):
            hc = HealthCollector()
            assert hc.method == CollectionMethod.SSH


# ---------------------------------------------------------------------------
# HealthCollector — collect_node dispatch
# ---------------------------------------------------------------------------

class TestHealthCollectorDispatch:
    def test_dispatch_local(self):
        hc = HealthCollector(method=CollectionMethod.LOCAL)
        with mock.patch.object(hc, "_collect_local", return_value=NodeHealth(hostname="n")) as m:
            hc.collect_node("n")
            m.assert_called_once_with("n")

    def test_dispatch_ssh(self):
        hc = HealthCollector(method=CollectionMethod.SSH)
        with mock.patch.object(hc, "_collect_ssh", return_value=NodeHealth(hostname="n")) as m:
            hc.collect_node("n")
            m.assert_called_once_with("n")

    def test_dispatch_kubectl(self):
        hc = HealthCollector(method=CollectionMethod.KUBECTL_EXEC)
        with mock.patch.object(hc, "_collect_kubectl", return_value=NodeHealth(hostname="n")) as m:
            hc.collect_node("n")
            m.assert_called_once_with("n")

    def test_dispatch_http(self):
        hc = HealthCollector(method=CollectionMethod.HTTP_AGENT)
        with mock.patch.object(hc, "_collect_http", return_value=NodeHealth(hostname="n")) as m:
            hc.collect_node("n")
            m.assert_called_once_with("n")

    def test_dispatch_daemonset_calls_collect_daemonset(self):
        hc = HealthCollector(method=CollectionMethod.DAEMONSET)
        with mock.patch.object(hc, "_collect_daemonset", return_value=NodeHealth(hostname="n")) as m:
            hc.collect_node("n")
            m.assert_called_once_with("n")


# ---------------------------------------------------------------------------
# _collect_local
# ---------------------------------------------------------------------------

class TestCollectLocal:
    def test_local_returns_node_health(self):
        hc = HealthCollector(method=CollectionMethod.LOCAL)
        result = hc._collect_local("testnode")
        assert isinstance(result, NodeHealth)

    def test_local_hostname(self):
        hc = HealthCollector(method=CollectionMethod.LOCAL)
        result = hc._collect_local("myhost")
        assert result.hostname == "myhost"

    def test_local_status_ok(self):
        hc = HealthCollector(method=CollectionMethod.LOCAL)
        result = hc._collect_local("myhost")
        assert result.status == "ok"

    def test_local_cpu_count(self):
        hc = HealthCollector(method=CollectionMethod.LOCAL)
        result = hc._collect_local("myhost")
        assert result.cpu_count > 0

    def test_local_timestamp(self):
        hc = HealthCollector(method=CollectionMethod.LOCAL)
        before = time.time()
        result = hc._collect_local("myhost")
        after = time.time()
        assert before <= result.timestamp <= after

    def test_local_kernel_version(self):
        hc = HealthCollector(method=CollectionMethod.LOCAL)
        result = hc._collect_local("myhost")
        assert result.kernel_version != ""

    def test_local_os_version(self):
        hc = HealthCollector(method=CollectionMethod.LOCAL)
        result = hc._collect_local("myhost")
        assert result.os_version != ""

    def test_local_load_average_on_linux(self):
        hc = HealthCollector(method=CollectionMethod.LOCAL)
        result = hc._collect_local("myhost")
        if os.path.exists("/proc/loadavg"):
            assert len(result.load_average) == 3
            assert all(isinstance(x, float) for x in result.load_average)

    def test_local_memory_on_linux(self):
        hc = HealthCollector(method=CollectionMethod.LOCAL)
        result = hc._collect_local("myhost")
        if os.path.exists("/proc/meminfo"):
            assert result.memory_total_mb > 0
            assert result.memory_used_mb >= 0

    def test_local_uptime_on_linux(self):
        hc = HealthCollector(method=CollectionMethod.LOCAL)
        result = hc._collect_local("myhost")
        if os.path.exists("/proc/uptime"):
            assert result.uptime_seconds > 0

    def test_local_empty_hostname_uses_platform(self):
        import platform
        hc = HealthCollector(method=CollectionMethod.LOCAL)
        result = hc._collect_local("")
        assert result.hostname == platform.node()


# ---------------------------------------------------------------------------
# _collect_ssh — mocked
# ---------------------------------------------------------------------------

class TestCollectSSH:
    def _make_ssh_run(self, responses):
        """Helper to create a mock ssh_run that returns different outputs per command."""
        call_count = [0]
        def fake_ssh_run(cmd, host=None):
            idx = call_count[0]
            call_count[0] += 1
            if idx < len(responses):
                return responses[idx]
            return (1, "", "error")
        return fake_ssh_run

    def test_ssh_success(self):
        responses = [
            (0, "8\n", ""),        # nproc
            (0, "16000 8000\n", ""),  # free -m
            (0, "1.5 2.0 1.8 1/300 12345\n", ""),  # loadavg
            (0, "100G 50G 50%\n", ""),  # df
            (0, "123456.78 99999.99\n", ""),  # uptime
            (0, "Ubuntu 22.04\n", ""),  # os-release
            (0, "5.15.0-generic\n", ""),  # uname -r
        ]
        hc = HealthCollector(method=CollectionMethod.SSH)
        with mock.patch("agents.collector.time") as mock_time:
            mock_time.time.return_value = 1000.0
            with mock.patch.dict("sys.modules", {"ssh_utils": mock.MagicMock()}):
                import sys
                sys.modules["ssh_utils"].ssh_run = self._make_ssh_run(responses)
                result = hc._collect_ssh("node01")

        assert result.hostname == "node01"
        assert result.cpu_count == 8
        assert result.memory_total_mb == 16000
        assert result.memory_used_mb == 8000
        assert result.memory_usage_percent == 50.0
        assert result.status == "ok"

    def test_ssh_high_memory_warning(self):
        responses = [
            (0, "4\n", ""),
            (0, "16000 15000\n", ""),  # 93.75% memory
            (0, "1.0 1.0 1.0 1/100 123\n", ""),
            (0, "100G 50G 50%\n", ""),
            (0, "1000.0 900.0\n", ""),
            (0, "Ubuntu\n", ""),
            (0, "5.15.0\n", ""),
        ]
        hc = HealthCollector(method=CollectionMethod.SSH)
        with mock.patch.dict("sys.modules", {"ssh_utils": mock.MagicMock()}):
            import sys
            sys.modules["ssh_utils"].ssh_run = self._make_ssh_run(responses)
            result = hc._collect_ssh("node01")

        assert result.status == "warning"
        assert "High memory usage" in result.warnings

    def test_ssh_connection_error(self):
        hc = HealthCollector(method=CollectionMethod.SSH)
        with mock.patch.dict("sys.modules", {"ssh_utils": mock.MagicMock()}):
            import sys
            sys.modules["ssh_utils"].ssh_run = mock.MagicMock(side_effect=ConnectionError("refused"))
            result = hc._collect_ssh("node01")

        assert result.status == "unreachable"
        assert len(result.errors) > 0

    def test_ssh_high_disk_warning(self):
        responses = [
            (0, "4\n", ""),
            (0, "16000 4000\n", ""),
            (0, "1.0 1.0 1.0 1/100 123\n", ""),
            (0, "100G 95G 95%\n", ""),
            (0, "1000.0 900.0\n", ""),
            (0, "Ubuntu\n", ""),
            (0, "5.15.0\n", ""),
        ]
        hc = HealthCollector(method=CollectionMethod.SSH)
        with mock.patch.dict("sys.modules", {"ssh_utils": mock.MagicMock()}):
            import sys
            sys.modules["ssh_utils"].ssh_run = self._make_ssh_run(responses)
            result = hc._collect_ssh("node01")

        assert "High disk usage" in result.warnings

    def test_ssh_high_load_warning(self):
        responses = [
            (0, "2\n", ""),          # 2 CPUs
            (0, "16000 4000\n", ""),
            (0, "10.0 8.0 6.0 1/100 123\n", ""),  # load 10 > 2*2=4
            (0, "100G 50G 50%\n", ""),
            (0, "1000.0 900.0\n", ""),
            (0, "Ubuntu\n", ""),
            (0, "5.15.0\n", ""),
        ]
        hc = HealthCollector(method=CollectionMethod.SSH)
        with mock.patch.dict("sys.modules", {"ssh_utils": mock.MagicMock()}):
            import sys
            sys.modules["ssh_utils"].ssh_run = self._make_ssh_run(responses)
            result = hc._collect_ssh("node01")

        assert "High load average" in result.warnings


# ---------------------------------------------------------------------------
# _collect_kubectl — mocked
# ---------------------------------------------------------------------------

class TestCollectKubectl:
    @staticmethod
    def _k8s_node_json(ready=True, mem_pressure=False, disk_pressure=False,
                       pid_pressure=False, cpu="8", memory="16Gi", gpus="0",
                       unschedulable=False):
        conditions = [
            {"type": "Ready", "status": "True" if ready else "False"},
            {"type": "MemoryPressure", "status": "True" if mem_pressure else "False"},
            {"type": "DiskPressure", "status": "True" if disk_pressure else "False"},
            {"type": "PIDPressure", "status": "True" if pid_pressure else "False"},
        ]
        node = {
            "status": {
                "capacity": {"cpu": cpu, "memory": memory},
                "allocatable": {"cpu": cpu, "memory": memory, "nvidia.com/gpu": gpus},
                "conditions": conditions,
                "nodeInfo": {
                    "osImage": "Ubuntu 22.04",
                    "kernelVersion": "5.15.0",
                },
            },
            "spec": {},
        }
        if unschedulable:
            node["spec"]["unschedulable"] = True
        return json.dumps(node)

    def test_kubectl_healthy_node(self):
        hc = HealthCollector(method=CollectionMethod.KUBECTL_EXEC)
        proc = mock.MagicMock()
        proc.returncode = 0
        proc.stdout = self._k8s_node_json()
        with mock.patch("subprocess.run", return_value=proc):
            result = hc._collect_kubectl("k8s-node-1")

        assert result.status == "ok"
        assert result.cpu_count == 8
        assert result.hostname == "k8s-node-1"

    def test_kubectl_node_not_ready(self):
        hc = HealthCollector(method=CollectionMethod.KUBECTL_EXEC)
        proc = mock.MagicMock()
        proc.returncode = 0
        proc.stdout = self._k8s_node_json(ready=False)
        with mock.patch("subprocess.run", return_value=proc):
            result = hc._collect_kubectl("k8s-node-1")

        assert result.status == "critical"
        assert "Node not ready" in result.errors

    def test_kubectl_memory_pressure(self):
        hc = HealthCollector(method=CollectionMethod.KUBECTL_EXEC)
        proc = mock.MagicMock()
        proc.returncode = 0
        proc.stdout = self._k8s_node_json(mem_pressure=True)
        with mock.patch("subprocess.run", return_value=proc):
            result = hc._collect_kubectl("k8s-node-1")

        assert result.status == "warning"
        assert "Memory pressure detected" in result.warnings

    def test_kubectl_disk_pressure(self):
        hc = HealthCollector(method=CollectionMethod.KUBECTL_EXEC)
        proc = mock.MagicMock()
        proc.returncode = 0
        proc.stdout = self._k8s_node_json(disk_pressure=True)
        with mock.patch("subprocess.run", return_value=proc):
            result = hc._collect_kubectl("k8s-node-1")

        assert result.status == "warning"
        assert "Disk pressure detected" in result.warnings

    def test_kubectl_pid_pressure(self):
        hc = HealthCollector(method=CollectionMethod.KUBECTL_EXEC)
        proc = mock.MagicMock()
        proc.returncode = 0
        proc.stdout = self._k8s_node_json(pid_pressure=True)
        with mock.patch("subprocess.run", return_value=proc):
            result = hc._collect_kubectl("k8s-node-1")

        assert result.status == "warning"
        assert "PID pressure detected" in result.warnings

    def test_kubectl_cordoned_node(self):
        hc = HealthCollector(method=CollectionMethod.KUBECTL_EXEC)
        proc = mock.MagicMock()
        proc.returncode = 0
        proc.stdout = self._k8s_node_json(unschedulable=True)
        with mock.patch("subprocess.run", return_value=proc):
            result = hc._collect_kubectl("k8s-node-1")

        assert result.scheduler_active is False
        assert "Node cordoned (unschedulable)" in result.warnings

    def test_kubectl_gpu_count(self):
        hc = HealthCollector(method=CollectionMethod.KUBECTL_EXEC)
        proc = mock.MagicMock()
        proc.returncode = 0
        proc.stdout = self._k8s_node_json(gpus="4")
        with mock.patch("subprocess.run", return_value=proc):
            result = hc._collect_kubectl("k8s-node-1")

        assert result.gpu_count == 4

    def test_kubectl_command_failure(self):
        hc = HealthCollector(method=CollectionMethod.KUBECTL_EXEC)
        proc = mock.MagicMock()
        proc.returncode = 1
        proc.stderr = "error: node not found"
        with mock.patch("subprocess.run", return_value=proc):
            result = hc._collect_kubectl("k8s-node-1")

        assert result.status == "unreachable"
        assert len(result.errors) > 0

    def test_kubectl_timeout(self):
        hc = HealthCollector(method=CollectionMethod.KUBECTL_EXEC)
        import subprocess as sp
        with mock.patch("subprocess.run", side_effect=sp.TimeoutExpired("kubectl", 30)):
            result = hc._collect_kubectl("k8s-node-1")

        assert result.status == "unreachable"

    def test_kubectl_os_and_kernel(self):
        hc = HealthCollector(method=CollectionMethod.KUBECTL_EXEC)
        proc = mock.MagicMock()
        proc.returncode = 0
        proc.stdout = self._k8s_node_json()
        with mock.patch("subprocess.run", return_value=proc):
            result = hc._collect_kubectl("k8s-node-1")

        assert result.os_version == "Ubuntu 22.04"
        assert result.kernel_version == "5.15.0"

    def test_kubectl_memory_parsed(self):
        hc = HealthCollector(method=CollectionMethod.KUBECTL_EXEC)
        proc = mock.MagicMock()
        proc.returncode = 0
        proc.stdout = self._k8s_node_json(memory="16Gi")
        with mock.patch("subprocess.run", return_value=proc):
            result = hc._collect_kubectl("k8s-node-1")

        assert result.memory_total_mb == 16384  # 16 * 1024


# ---------------------------------------------------------------------------
# _collect_http — mocked
# ---------------------------------------------------------------------------

class TestCollectHTTP:
    def test_http_success(self):
        hc = HealthCollector(method=CollectionMethod.HTTP_AGENT)
        response_data = {
            "cpu_count": 16,
            "memory_total_mb": 32000,
            "memory_used_mb": 16000,
            "memory_usage_percent": 50.0,
            "disk_total_gb": 500.0,
            "disk_used_gb": 250.0,
            "disk_usage_percent": 50.0,
            "load_average": [1.0, 2.0, 1.5],
            "uptime_seconds": 86400.0,
            "os_version": "Ubuntu 22.04",
            "kernel_version": "5.15.0",
            "gpu_count": 2,
            "status": "ok",
            "warnings": [],
        }
        resp_mock = mock.MagicMock()
        resp_mock.read.return_value = json.dumps(response_data).encode()
        resp_mock.__enter__ = mock.MagicMock(return_value=resp_mock)
        resp_mock.__exit__ = mock.MagicMock(return_value=False)

        with mock.patch("urllib.request.urlopen", return_value=resp_mock):
            result = hc._collect_http("agent-node")

        assert result.status == "ok"
        assert result.cpu_count == 16
        assert result.memory_total_mb == 32000
        assert result.gpu_count == 2
        assert result.load_average == [1.0, 2.0, 1.5]

    def test_http_connection_refused(self):
        hc = HealthCollector(method=CollectionMethod.HTTP_AGENT)
        with mock.patch("urllib.request.urlopen", side_effect=ConnectionRefusedError("refused")):
            result = hc._collect_http("unreachable-node")

        assert result.status == "unreachable"
        assert len(result.errors) > 0

    def test_http_timeout(self):
        from urllib.error import URLError
        hc = HealthCollector(method=CollectionMethod.HTTP_AGENT)
        with mock.patch("urllib.request.urlopen", side_effect=URLError("timeout")):
            result = hc._collect_http("slow-node")

        assert result.status == "unreachable"

    def test_http_custom_port(self):
        hc = HealthCollector(method=CollectionMethod.HTTP_AGENT)
        resp_mock = mock.MagicMock()
        resp_mock.read.return_value = json.dumps({"status": "ok"}).encode()
        resp_mock.__enter__ = mock.MagicMock(return_value=resp_mock)
        resp_mock.__exit__ = mock.MagicMock(return_value=False)

        with mock.patch.dict(os.environ, {"HPC_AGENT_PORT": "8080"}):
            with mock.patch("urllib.request.urlopen", return_value=resp_mock) as mock_open:
                hc._collect_http("node01")
                call_args = mock_open.call_args
                req = call_args[0][0]
                assert "8080" in req.full_url


# ---------------------------------------------------------------------------
# collect_all — parallel collection
# ---------------------------------------------------------------------------

class TestCollectAll:
    def test_collect_all_multiple_nodes(self):
        hc = HealthCollector(method=CollectionMethod.LOCAL)
        with mock.patch.object(hc, "collect_node") as m:
            m.return_value = NodeHealth(hostname="x", status="ok")
            results = hc.collect_all(["n1", "n2", "n3"])

        assert len(results) == 3
        assert "n1" in results
        assert "n2" in results
        assert "n3" in results

    def test_collect_all_empty_list(self):
        hc = HealthCollector(method=CollectionMethod.LOCAL)
        results = hc.collect_all([])
        assert results == {}

    def test_collect_all_single_node(self):
        hc = HealthCollector(method=CollectionMethod.LOCAL)
        with mock.patch.object(hc, "collect_node") as m:
            m.return_value = NodeHealth(hostname="only", status="ok")
            results = hc.collect_all(["only"])
        assert len(results) == 1

    def test_collect_all_preserves_errors(self):
        hc = HealthCollector(method=CollectionMethod.LOCAL)

        def mock_collect(hostname):
            if hostname == "bad":
                return NodeHealth(hostname=hostname, status="unreachable", errors=["fail"])
            return NodeHealth(hostname=hostname, status="ok")

        with mock.patch.object(hc, "collect_node", side_effect=mock_collect):
            results = hc.collect_all(["good", "bad"])

        assert results["good"].status == "ok"
        assert results["bad"].status == "unreachable"


# ---------------------------------------------------------------------------
# _parse_k8s_memory_to_mb
# ---------------------------------------------------------------------------

class TestParseK8sMemory:
    def test_gi_to_mb(self):
        assert _parse_k8s_memory_to_mb("16Gi") == 16384

    def test_mi_to_mb(self):
        assert _parse_k8s_memory_to_mb("1024Mi") == 1024

    def test_ki_to_mb(self):
        assert _parse_k8s_memory_to_mb("1048576Ki") == 1024

    def test_ti_to_mb(self):
        assert _parse_k8s_memory_to_mb("1Ti") == 1048576

    def test_zero(self):
        assert _parse_k8s_memory_to_mb("0") == 0

    def test_empty_string(self):
        assert _parse_k8s_memory_to_mb("") == 0

    def test_bytes(self):
        # 1073741824 bytes = 1 GiB = 1024 MB
        assert _parse_k8s_memory_to_mb("1073741824") == 1024

    def test_invalid_string(self):
        assert _parse_k8s_memory_to_mb("notanumber") == 0

    def test_fractional_gi(self):
        assert _parse_k8s_memory_to_mb("0.5Gi") == 512

    def test_whitespace(self):
        assert _parse_k8s_memory_to_mb("  16Gi  ") == 16384


# ---------------------------------------------------------------------------
# _collect_daemonset
# ---------------------------------------------------------------------------

class TestCollectDaemonset:
    """Tests for the DaemonSet-based collection method."""

    _HEALTH_JSON = json.dumps({
        "cpu_count": 32,
        "memory_total_mb": 65536,
        "memory_used_mb": 32000,
        "memory_usage_percent": 48.8,
        "disk_total_gb": 500.0,
        "disk_used_gb": 200.0,
        "disk_usage_percent": 40.0,
        "load_average": [2.5, 2.0, 1.5],
        "uptime_seconds": 172800.0,
        "os_version": "Ubuntu 22.04",
        "kernel_version": "5.15.0",
        "gpu_count": 4,
        "status": "ok",
    })

    def test_success_via_exec(self):
        hc = HealthCollector(method=CollectionMethod.DAEMONSET)
        mock_find = mock.MagicMock(returncode=0, stdout="health-pod-abc", stderr="")
        mock_exec = mock.MagicMock(returncode=0, stdout=self._HEALTH_JSON, stderr="")

        with mock.patch("agents.collector.subprocess.run", side_effect=[mock_find, mock_exec]):
            result = hc._collect_daemonset("gpu-node01")

        assert result.status == "ok"
        assert result.cpu_count == 32
        assert result.memory_total_mb == 65536
        assert result.gpu_count == 4
        assert result.os_version == "Ubuntu 22.04"

    def test_fallback_to_logs(self):
        hc = HealthCollector(method=CollectionMethod.DAEMONSET)
        mock_find = mock.MagicMock(returncode=0, stdout="health-pod-abc", stderr="")
        mock_exec_fail = mock.MagicMock(returncode=1, stdout="", stderr="exec failed")
        mock_logs = mock.MagicMock(returncode=0, stdout=self._HEALTH_JSON, stderr="")

        with mock.patch("agents.collector.subprocess.run", side_effect=[mock_find, mock_exec_fail, mock_logs]):
            result = hc._collect_daemonset("gpu-node01")

        assert result.status == "ok"
        assert result.cpu_count == 32

    def test_no_pod_found(self):
        hc = HealthCollector(method=CollectionMethod.DAEMONSET)
        mock_find = mock.MagicMock(returncode=1, stdout="", stderr="not found")

        with mock.patch("agents.collector.subprocess.run", return_value=mock_find):
            result = hc._collect_daemonset("gpu-node01")

        assert result.status == "unreachable"
        assert len(result.errors) > 0
        assert "No DaemonSet pod" in result.errors[0]

    def test_exec_and_logs_both_fail(self):
        hc = HealthCollector(method=CollectionMethod.DAEMONSET)
        mock_find = mock.MagicMock(returncode=0, stdout="health-pod-abc", stderr="")
        mock_exec_fail = mock.MagicMock(returncode=1, stdout="", stderr="exec failed")
        mock_logs_fail = mock.MagicMock(returncode=1, stdout="", stderr="logs failed")

        with mock.patch("agents.collector.subprocess.run", side_effect=[mock_find, mock_exec_fail, mock_logs_fail]):
            result = hc._collect_daemonset("gpu-node01")

        assert result.status == "unreachable"
        assert "exec and log retrieval failed" in result.errors[0]

    def test_invalid_json(self):
        hc = HealthCollector(method=CollectionMethod.DAEMONSET)
        mock_find = mock.MagicMock(returncode=0, stdout="health-pod-abc", stderr="")
        mock_exec = mock.MagicMock(returncode=0, stdout="not valid json", stderr="")

        with mock.patch("agents.collector.subprocess.run", side_effect=[mock_find, mock_exec]):
            result = hc._collect_daemonset("gpu-node01")

        assert result.status == "unreachable"
        assert "Invalid JSON" in result.errors[0]

    def test_custom_label_and_namespace(self, monkeypatch):
        hc = HealthCollector(method=CollectionMethod.DAEMONSET)
        monkeypatch.setenv("HPC_DAEMONSET_LABEL", "app=my-agent")
        monkeypatch.setenv("HPC_K8S_NAMESPACE", "monitoring")

        mock_find = mock.MagicMock(returncode=0, stdout="my-pod", stderr="")
        mock_exec = mock.MagicMock(returncode=0, stdout=self._HEALTH_JSON, stderr="")

        with mock.patch("agents.collector.subprocess.run", side_effect=[mock_find, mock_exec]) as mock_run:
            hc._collect_daemonset("node01")

        # Verify the kubectl command used the custom label/namespace
        find_call = mock_run.call_args_list[0]
        cmd = find_call[0][0]
        assert "-l" in cmd
        label_idx = cmd.index("-l")
        assert cmd[label_idx + 1] == "app=my-agent"
        assert "-n" in cmd
        ns_idx = cmd.index("-n")
        assert cmd[ns_idx + 1] == "monitoring"
