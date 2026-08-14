"""Tests for checks/adapters.py — provider-specific check adapters.

Covers: check_scheduler_health, _check_slurm_health, _check_k8s_health,
        check_network_connectivity, get_cluster_type.
"""
from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace
from unittest.mock import patch

# ---------------------------------------------------------------------------
# get_cluster_type
# ---------------------------------------------------------------------------

class TestGetClusterType:
    """Tests for get_cluster_type() env-var detection."""

    def test_default_is_slurm(self):
        with patch.dict("os.environ", {}, clear=True):
            from checks.adapters import get_cluster_type
            # With no env var set, there may be system-level envs, but default is "slurm"
            # We need to clear only HPC_CLUSTER_TYPE
            pass
        with patch.dict("os.environ", {"HPC_CLUSTER_TYPE": "slurm"}):
            from checks.adapters import get_cluster_type
            assert get_cluster_type() == "slurm"

    def test_kubernetes_type(self):
        with patch.dict("os.environ", {"HPC_CLUSTER_TYPE": "kubernetes"}):
            from checks.adapters import get_cluster_type
            assert get_cluster_type() == "kubernetes"

    def test_k8s_type(self):
        with patch.dict("os.environ", {"HPC_CLUSTER_TYPE": "k8s"}):
            from checks.adapters import get_cluster_type
            assert get_cluster_type() == "k8s"

    def test_standalone_type(self):
        with patch.dict("os.environ", {"HPC_CLUSTER_TYPE": "standalone"}):
            from checks.adapters import get_cluster_type
            assert get_cluster_type() == "standalone"

    def test_uppercase_lowered(self):
        with patch.dict("os.environ", {"HPC_CLUSTER_TYPE": "KUBERNETES"}):
            from checks.adapters import get_cluster_type
            assert get_cluster_type() == "kubernetes"

    def test_missing_env_defaults_slurm(self):
        with patch.dict("os.environ", {}, clear=False):
            import os
            os.environ.pop("HPC_CLUSTER_TYPE", None)
            from checks.adapters import get_cluster_type
            assert get_cluster_type() == "slurm"


# ---------------------------------------------------------------------------
# check_scheduler_health — routing
# ---------------------------------------------------------------------------

class TestCheckSchedulerHealth:
    """Tests for the top-level check_scheduler_health() dispatcher."""

    @patch("checks.adapters._check_slurm_health")
    def test_routes_to_slurm(self, mock_slurm):
        mock_slurm.return_value = ("SLURM Health", [{"name": "test", "status": "pass"}])
        with patch.dict("os.environ", {"HPC_CLUSTER_TYPE": "slurm"}):
            from checks.adapters import check_scheduler_health
            title, items = check_scheduler_health()
        assert title == "SLURM Health"
        mock_slurm.assert_called_once()

    @patch("checks.adapters._check_k8s_health")
    def test_routes_to_k8s(self, mock_k8s):
        mock_k8s.return_value = ("Kubernetes Health", [{"name": "test", "status": "pass"}])
        with patch.dict("os.environ", {"HPC_CLUSTER_TYPE": "kubernetes"}):
            from checks.adapters import check_scheduler_health
            title, items = check_scheduler_health()
        assert title == "Kubernetes Health"
        mock_k8s.assert_called_once()

    @patch("checks.adapters._check_k8s_health")
    def test_routes_to_k8s_short(self, mock_k8s):
        mock_k8s.return_value = ("Kubernetes Health", [])
        with patch.dict("os.environ", {"HPC_CLUSTER_TYPE": "k8s"}):
            from checks.adapters import check_scheduler_health
            title, items = check_scheduler_health()
        assert title == "Kubernetes Health"

    def test_standalone_returns_skip(self):
        with patch.dict("os.environ", {"HPC_CLUSTER_TYPE": "standalone"}):
            from checks.adapters import check_scheduler_health
            title, items = check_scheduler_health()
        assert title == "Scheduler Health"
        assert len(items) == 1
        assert items[0]["status"] == "skip"
        assert "Standalone" in items[0]["detail"]


# ---------------------------------------------------------------------------
# _check_slurm_health — detailed tests
# ---------------------------------------------------------------------------

class TestCheckSlurmHealth:
    """Tests for _check_slurm_health() with mocked run_check_command."""

    @patch("checks.adapters.run_check_command")
    def test_all_pass(self, mock_run):
        mock_run.side_effect = [
            (0, "slurmctld is alive", ""),       # slurmctld check
            (0, "  3 idle\n  1 mixed", ""),       # node states
            (0, "batch\ngpu\ndefault*", ""),       # partitions
        ]
        from checks.adapters import _check_slurm_health
        title, items = _check_slurm_health()
        assert title == "SLURM Health"
        assert len(items) == 3
        assert items[0]["name"] == "slurmctld"
        assert items[0]["status"] == "pass"
        assert items[1]["name"] == "Node states"
        assert items[1]["status"] == "pass"
        assert items[2]["name"] == "Partitions"
        assert items[2]["status"] == "pass"
        assert "3 partition(s)" in items[2]["detail"]

    @patch("checks.adapters.run_check_command")
    def test_slurmctld_active(self, mock_run):
        mock_run.side_effect = [
            (0, "active", ""),
            (0, "  2 idle", ""),
            (0, "default*", ""),
        ]
        from checks.adapters import _check_slurm_health
        _, items = _check_slurm_health()
        assert items[0]["status"] == "pass"

    @patch("checks.adapters.run_check_command")
    def test_slurmctld_fail(self, mock_run):
        mock_run.side_effect = [
            (1, "dead", ""),          # slurmctld failed
            (0, "  2 idle", ""),
            (0, "batch", ""),
        ]
        from checks.adapters import _check_slurm_health
        _, items = _check_slurm_health()
        assert items[0]["status"] == "fail"
        assert "slurmctld check failed" in items[0]["detail"]

    @patch("checks.adapters.run_check_command")
    def test_node_states_warn(self, mock_run):
        mock_run.side_effect = [
            (0, "slurmctld is alive", ""),
            (1, "", ""),              # node states failed
            (0, "batch", ""),
        ]
        from checks.adapters import _check_slurm_health
        _, items = _check_slurm_health()
        assert items[1]["status"] == "warn"
        assert "Could not query" in items[1]["detail"]

    @patch("checks.adapters.run_check_command")
    def test_node_states_empty(self, mock_run):
        mock_run.side_effect = [
            (0, "slurmctld is alive", ""),
            (0, "", ""),              # empty output
            (0, "batch", ""),
        ]
        from checks.adapters import _check_slurm_health
        _, items = _check_slurm_health()
        assert items[1]["status"] == "warn"

    @patch("checks.adapters.run_check_command")
    def test_partitions_warn(self, mock_run):
        mock_run.side_effect = [
            (0, "slurmctld is alive", ""),
            (0, "  2 idle", ""),
            (1, "", ""),              # partitions failed
        ]
        from checks.adapters import _check_slurm_health
        _, items = _check_slurm_health()
        assert items[2]["status"] == "warn"
        assert "No partitions" in items[2]["detail"]

    @patch("checks.adapters.run_check_command")
    def test_partitions_truncated_at_five(self, mock_run):
        mock_run.side_effect = [
            (0, "slurmctld is alive", ""),
            (0, "  2 idle", ""),
            (0, "p1\np2\np3\np4\np5\np6\np7", ""),
        ]
        from checks.adapters import _check_slurm_health
        _, items = _check_slurm_health()
        assert items[2]["status"] == "pass"
        assert "7 partition(s)" in items[2]["detail"]
        # The display joins only first 5
        detail_parts = items[2]["detail"].split(": ")[1].split(", ")
        assert len(detail_parts) == 5

    @patch("checks.adapters.run_check_command")
    def test_all_fail(self, mock_run):
        mock_run.side_effect = [
            (1, "unknown", ""),
            (1, "", "error"),
            (1, "", ""),
        ]
        from checks.adapters import _check_slurm_health
        _, items = _check_slurm_health()
        assert items[0]["status"] == "fail"
        assert items[1]["status"] == "warn"
        assert items[2]["status"] == "warn"


# ---------------------------------------------------------------------------
# _check_k8s_health — detailed tests
# ---------------------------------------------------------------------------

class TestCheckK8sHealth:
    """Tests for _check_k8s_health() with mocked subprocess."""

    def _make_result(self, returncode=0, stdout="", stderr=""):
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)

    @patch("checks.adapters.subprocess.run")
    def test_all_pass(self, mock_run):
        nodes_json = json.dumps({
            "items": [
                {"status": {"conditions": [{"type": "Ready", "status": "True"}]}},
                {"status": {"conditions": [{"type": "Ready", "status": "True"}]}},
            ]
        })
        mock_run.side_effect = [
            self._make_result(0, "Kubernetes control plane is running"),  # cluster-info
            self._make_result(0, nodes_json),                             # get nodes
            self._make_result(0, "namespace/default"),                    # namespace
            self._make_result(0, "daemonset.apps/nvidia"),                # gpu plugin
        ]
        from checks.adapters import _check_k8s_health
        title, items = _check_k8s_health()
        assert title == "Kubernetes Health"
        assert len(items) == 4
        assert all(i["status"] == "pass" for i in items)
        assert "2/2 nodes ready" in items[1]["detail"]

    @patch("checks.adapters.subprocess.run")
    def test_kubectl_not_found(self, mock_run):
        mock_run.side_effect = FileNotFoundError("kubectl")
        from checks.adapters import _check_k8s_health
        title, items = _check_k8s_health()
        assert title == "Kubernetes Health"
        assert len(items) == 1
        assert items[0]["status"] == "fail"
        assert "not found" in items[0]["detail"]

    @patch("checks.adapters.subprocess.run")
    def test_kubectl_timeout(self, mock_run):
        mock_run.side_effect = subprocess.TimeoutExpired(cmd="kubectl", timeout=10)
        from checks.adapters import _check_k8s_health
        title, items = _check_k8s_health()
        assert len(items) == 1
        assert items[0]["status"] == "fail"
        assert "timed out" in items[0]["detail"]

    @patch("checks.adapters.subprocess.run")
    def test_api_server_fail(self, mock_run):
        mock_run.side_effect = [
            self._make_result(1, "", "connection refused"),  # cluster-info fails
            self._make_result(0, json.dumps({"items": []})), # nodes
            self._make_result(0, "namespace/default"),        # namespace
            self._make_result(0, ""),                         # gpu plugin empty
        ]
        from checks.adapters import _check_k8s_health
        _, items = _check_k8s_health()
        assert items[0]["status"] == "fail"
        assert "kubectl error" in items[0]["detail"]

    @patch("checks.adapters.subprocess.run")
    def test_nodes_not_ready(self, mock_run):
        nodes_json = json.dumps({
            "items": [
                {"status": {"conditions": [{"type": "Ready", "status": "False"}]}},
                {"status": {"conditions": [{"type": "Ready", "status": "True"}]}},
            ]
        })
        mock_run.side_effect = [
            self._make_result(0, "running"),
            self._make_result(0, nodes_json),
            self._make_result(0, "namespace/default"),
            self._make_result(0, "daemonset.apps/nvidia"),
        ]
        from checks.adapters import _check_k8s_health
        _, items = _check_k8s_health()
        assert "1/2 nodes ready" in items[1]["detail"]

    @patch("checks.adapters.subprocess.run")
    def test_nodes_query_fail(self, mock_run):
        mock_run.side_effect = [
            self._make_result(0, "running"),
            self._make_result(1, "", "error"),           # nodes fail
            self._make_result(0, "namespace/default"),
            self._make_result(0, ""),
        ]
        from checks.adapters import _check_k8s_health
        _, items = _check_k8s_health()
        assert items[1]["status"] == "warn"
        assert "Could not list" in items[1]["detail"]

    @patch("checks.adapters.subprocess.run")
    def test_namespace_not_found(self, mock_run):
        mock_run.side_effect = [
            self._make_result(0, "running"),
            self._make_result(0, json.dumps({"items": []})),
            self._make_result(1, "", "not found"),       # namespace fail
            self._make_result(0, "daemonset"),
        ]
        from checks.adapters import _check_k8s_health
        _, items = _check_k8s_health()
        assert items[2]["status"] == "fail"
        assert "not found" in items[2]["detail"]

    @patch("checks.adapters.subprocess.run")
    def test_custom_namespace(self, mock_run):
        mock_run.side_effect = [
            self._make_result(0, "running"),
            self._make_result(0, json.dumps({"items": []})),
            self._make_result(0, "namespace/hpc-jobs"),
            self._make_result(0, ""),
        ]
        with patch.dict("os.environ", {"HPC_K8S_NAMESPACE": "hpc-jobs"}):
            from checks.adapters import _check_k8s_health
            _, items = _check_k8s_health()
        assert "hpc-jobs" in items[2]["detail"]

    @patch("checks.adapters.subprocess.run")
    def test_gpu_plugin_not_detected(self, mock_run):
        mock_run.side_effect = [
            self._make_result(0, "running"),
            self._make_result(0, json.dumps({"items": []})),
            self._make_result(0, "namespace/default"),
            self._make_result(0, ""),                     # empty => no GPU plugin
        ]
        from checks.adapters import _check_k8s_health
        _, items = _check_k8s_health()
        assert items[3]["status"] == "warn"
        assert "not detected" in items[3]["detail"]

    @patch("checks.adapters.subprocess.run")
    def test_gpu_plugin_exception(self, mock_run):
        mock_run.side_effect = [
            self._make_result(0, "running"),
            self._make_result(0, json.dumps({"items": []})),
            self._make_result(0, "namespace/default"),
            Exception("boom"),
        ]
        from checks.adapters import _check_k8s_health
        _, items = _check_k8s_health()
        assert items[3]["status"] == "skip"

    @patch("checks.adapters.subprocess.run")
    def test_nodes_exception(self, mock_run):
        mock_run.side_effect = [
            self._make_result(0, "running"),
            Exception("network issue"),                   # nodes raises
            self._make_result(0, "namespace/default"),
            self._make_result(0, "daemonset"),
        ]
        from checks.adapters import _check_k8s_health
        _, items = _check_k8s_health()
        assert items[1]["status"] == "warn"

    @patch("checks.adapters.subprocess.run")
    def test_namespace_exception(self, mock_run):
        mock_run.side_effect = [
            self._make_result(0, "running"),
            self._make_result(0, json.dumps({"items": []})),
            Exception("ns error"),                        # namespace raises
            self._make_result(0, "daemonset"),
        ]
        from checks.adapters import _check_k8s_health
        _, items = _check_k8s_health()
        assert items[2]["status"] == "warn"


# ---------------------------------------------------------------------------
# check_network_connectivity
# ---------------------------------------------------------------------------

class TestCheckNetworkConnectivity:
    """Tests for check_network_connectivity() with both K8s and generic paths."""

    def _make_result(self, returncode=0, stdout="", stderr=""):
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)

    @patch("checks.adapters.subprocess.run")
    def test_k8s_coredns_running(self, mock_run):
        pods_json = json.dumps({
            "items": [
                {"status": {"phase": "Running"}},
                {"status": {"phase": "Running"}},
            ]
        })
        mock_run.side_effect = [
            self._make_result(0, pods_json),               # CoreDNS
            self._make_result(0, "pod/calico-node-abc\npod/calico-node-xyz"),  # CNI
        ]
        with patch.dict("os.environ", {"HPC_CLUSTER_TYPE": "kubernetes"}):
            from checks.adapters import check_network_connectivity
            title, items = check_network_connectivity()
        assert title == "Network Connectivity"
        assert items[0]["name"] == "CoreDNS"
        assert items[0]["status"] == "pass"
        assert "2/2" in items[0]["detail"]
        assert items[1]["name"] == "CNI"
        assert items[1]["status"] == "pass"

    @patch("checks.adapters.subprocess.run")
    def test_k8s_coredns_not_running(self, mock_run):
        pods_json = json.dumps({
            "items": [
                {"status": {"phase": "Pending"}},
            ]
        })
        mock_run.side_effect = [
            self._make_result(0, pods_json),
            self._make_result(0, "pod/something-else"),
        ]
        with patch.dict("os.environ", {"HPC_CLUSTER_TYPE": "k8s"}):
            from checks.adapters import check_network_connectivity
            _, items = check_network_connectivity()
        assert items[0]["status"] == "warn"
        assert "0/1" in items[0]["detail"]

    @patch("checks.adapters.subprocess.run")
    def test_k8s_coredns_fail(self, mock_run):
        mock_run.side_effect = [
            self._make_result(1, "", "error"),
            self._make_result(0, ""),
        ]
        with patch.dict("os.environ", {"HPC_CLUSTER_TYPE": "kubernetes"}):
            from checks.adapters import check_network_connectivity
            _, items = check_network_connectivity()
        assert items[0]["status"] == "warn"

    @patch("checks.adapters.subprocess.run")
    def test_k8s_coredns_exception(self, mock_run):
        mock_run.side_effect = [
            Exception("kubectl missing"),
            self._make_result(0, ""),
        ]
        with patch.dict("os.environ", {"HPC_CLUSTER_TYPE": "kubernetes"}):
            from checks.adapters import check_network_connectivity
            _, items = check_network_connectivity()
        assert items[0]["name"] == "CoreDNS"
        assert items[0]["status"] == "skip"

    @patch("checks.adapters.subprocess.run")
    def test_k8s_no_cni_pods(self, mock_run):
        mock_run.side_effect = [
            self._make_result(0, json.dumps({"items": [{"status": {"phase": "Running"}}]})),
            self._make_result(0, "pod/etcd-master\npod/kube-proxy-abc"),
        ]
        with patch.dict("os.environ", {"HPC_CLUSTER_TYPE": "kubernetes"}):
            from checks.adapters import check_network_connectivity
            _, items = check_network_connectivity()
        assert any(i["name"] == "CNI" and i["status"] == "warn" for i in items)

    @patch("checks.adapters.run_check_command")
    def test_generic_dns_pass(self, mock_run):
        mock_run.return_value = (0, "google.com has address 142.250.80.46", "")
        with patch.dict("os.environ", {"HPC_CLUSTER_TYPE": "slurm"}):
            from checks.adapters import check_network_connectivity
            title, items = check_network_connectivity()
        assert title == "Network Connectivity"
        assert items[0]["name"] == "DNS Resolution"
        assert items[0]["status"] == "pass"

    @patch("checks.adapters.run_check_command")
    def test_generic_dns_fail(self, mock_run):
        mock_run.return_value = (1, "", "not found")
        with patch.dict("os.environ", {"HPC_CLUSTER_TYPE": "slurm"}):
            from checks.adapters import check_network_connectivity
            _, items = check_network_connectivity()
        assert items[0]["status"] == "warn"

    @patch("checks.adapters.run_check_command")
    def test_standalone_uses_generic(self, mock_run):
        mock_run.return_value = (0, "resolved", "")
        with patch.dict("os.environ", {"HPC_CLUSTER_TYPE": "standalone"}):
            from checks.adapters import check_network_connectivity
            _, items = check_network_connectivity()
        assert items[0]["name"] == "DNS Resolution"

    @patch("checks.adapters.subprocess.run")
    def test_k8s_flannel_detected(self, mock_run):
        mock_run.side_effect = [
            self._make_result(0, json.dumps({"items": [{"status": {"phase": "Running"}}]})),
            self._make_result(0, "pod/flannel-abc"),
        ]
        with patch.dict("os.environ", {"HPC_CLUSTER_TYPE": "kubernetes"}):
            from checks.adapters import check_network_connectivity
            _, items = check_network_connectivity()
        cni = [i for i in items if i["name"] == "CNI"]
        assert cni[0]["status"] == "pass"
        assert "1 CNI" in cni[0]["detail"]

    @patch("checks.adapters.subprocess.run")
    def test_k8s_cilium_detected(self, mock_run):
        mock_run.side_effect = [
            self._make_result(0, json.dumps({"items": [{"status": {"phase": "Running"}}]})),
            self._make_result(0, "pod/cilium-operator\npod/cilium-agent"),
        ]
        with patch.dict("os.environ", {"HPC_CLUSTER_TYPE": "kubernetes"}):
            from checks.adapters import check_network_connectivity
            _, items = check_network_connectivity()
        cni = [i for i in items if i["name"] == "CNI"]
        assert cni[0]["status"] == "pass"
        assert "2 CNI" in cni[0]["detail"]
