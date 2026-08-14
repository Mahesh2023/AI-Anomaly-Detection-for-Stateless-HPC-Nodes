"""Tests for grafana/collectors/cluster.py — provider-aware cluster metrics."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from grafana.collectors.cluster import collect_cluster_metrics


class TestCollectClusterMetrics:
    """Core tests for collect_cluster_metrics()."""

    def test_returns_tuple(self):
        """Always returns (lines, errors) tuple."""
        with patch("providers.factory.get_provider", side_effect=RuntimeError):
            lines, errors = collect_cluster_metrics()
        assert isinstance(lines, list)
        assert isinstance(errors, int)

    def test_provider_unavailable_returns_errors(self):
        """When no provider is available, errors > 0."""
        with patch("providers.factory.get_provider", side_effect=RuntimeError):
            lines, errors = collect_cluster_metrics()
        assert errors >= 1

    def test_cluster_type_metric(self):
        """Emits hpc_cluster_type gauge."""
        provider = MagicMock()
        provider.cluster_type = SimpleNamespace(value="slurm")
        provider.is_healthy.return_value = True
        provider.get_resource_pools.return_value = []
        provider.get_nodes.return_value = []

        with patch("providers.factory.get_provider", return_value=provider):
            lines, errors = collect_cluster_metrics()

        type_lines = [l for l in lines if "hpc_cluster_type" in l]
        assert len(type_lines) == 1
        assert 'type="slurm"' in type_lines[0]

    def test_cluster_healthy(self):
        """Emits hpc_cluster_healthy gauge."""
        provider = MagicMock()
        provider.cluster_type = SimpleNamespace(value="kubernetes")
        provider.is_healthy.return_value = True
        provider.get_resource_pools.return_value = []
        provider.get_nodes.return_value = []

        with patch("providers.factory.get_provider", return_value=provider):
            lines, errors = collect_cluster_metrics()

        health_lines = [l for l in lines if "hpc_cluster_healthy" in l]
        assert len(health_lines) == 1
        assert "1" in health_lines[0]

    def test_cluster_unhealthy(self):
        """Emits hpc_cluster_healthy 0 when unhealthy."""
        provider = MagicMock()
        provider.cluster_type = SimpleNamespace(value="slurm")
        provider.is_healthy.return_value = False
        provider.get_resource_pools.return_value = []
        provider.get_nodes.return_value = []

        with patch("providers.factory.get_provider", return_value=provider):
            lines, errors = collect_cluster_metrics()

        health_lines = [l for l in lines if "hpc_cluster_healthy" in l]
        assert "0" in health_lines[0]

    def test_health_check_exception(self):
        """is_healthy raises — defaults to 0."""
        provider = MagicMock()
        provider.cluster_type = SimpleNamespace(value="slurm")
        provider.is_healthy.side_effect = RuntimeError("boom")
        provider.get_resource_pools.return_value = []
        provider.get_nodes.return_value = []

        with patch("providers.factory.get_provider", return_value=provider):
            lines, errors = collect_cluster_metrics()

        health_lines = [l for l in lines if "hpc_cluster_healthy" in l]
        assert "0" in health_lines[0]

    def test_resource_pools(self):
        """Emits pool-level metrics."""
        pool = SimpleNamespace(
            name="default", total_nodes=10, available_nodes=8,
            total_cpus=160, total_gpus=4,
        )
        provider = MagicMock()
        provider.cluster_type = SimpleNamespace(value="slurm")
        provider.is_healthy.return_value = True
        provider.get_resource_pools.return_value = [pool]
        provider.get_nodes.return_value = []

        with patch("providers.factory.get_provider", return_value=provider):
            lines, errors = collect_cluster_metrics()

        assert any('hpc_cluster_pools_total 1' in l for l in lines)
        assert any('hpc_cluster_nodes_total{pool="default"} 10' in l for l in lines)
        assert any('hpc_cluster_nodes_available{pool="default"} 8' in l for l in lines)
        assert any('hpc_cluster_cpus_total{pool="default"} 160' in l for l in lines)
        assert any('hpc_cluster_gpus_total{pool="default"} 4' in l for l in lines)

    def test_pool_without_gpus(self):
        """Pool with no GPUs omits hpc_cluster_gpus_total."""
        pool = SimpleNamespace(
            name="cpu-only", total_nodes=5, available_nodes=5,
            total_cpus=80, total_gpus=0,
        )
        provider = MagicMock()
        provider.cluster_type = SimpleNamespace(value="standalone")
        provider.is_healthy.return_value = True
        provider.get_resource_pools.return_value = [pool]
        provider.get_nodes.return_value = []

        with patch("providers.factory.get_provider", return_value=provider):
            lines, errors = collect_cluster_metrics()

        assert not any("hpc_cluster_gpus_total" in l for l in lines)

    def test_pool_without_cpus(self):
        """Pool with no CPUs omits hpc_cluster_cpus_total."""
        pool = SimpleNamespace(
            name="bare", total_nodes=2, available_nodes=1,
            total_cpus=0, total_gpus=0,
        )
        provider = MagicMock()
        provider.cluster_type = SimpleNamespace(value="slurm")
        provider.is_healthy.return_value = True
        provider.get_resource_pools.return_value = [pool]
        provider.get_nodes.return_value = []

        with patch("providers.factory.get_provider", return_value=provider):
            lines, errors = collect_cluster_metrics()

        assert not any("hpc_cluster_cpus_total" in l for l in lines)

    def test_multiple_pools(self):
        """Multiple pools each get their own metric lines."""
        pools = [
            SimpleNamespace(name="gpu", total_nodes=4, available_nodes=3, total_cpus=64, total_gpus=8),
            SimpleNamespace(name="cpu", total_nodes=20, available_nodes=18, total_cpus=640, total_gpus=0),
        ]
        provider = MagicMock()
        provider.cluster_type = SimpleNamespace(value="slurm")
        provider.is_healthy.return_value = True
        provider.get_resource_pools.return_value = pools
        provider.get_nodes.return_value = []

        with patch("providers.factory.get_provider", return_value=provider):
            lines, errors = collect_cluster_metrics()

        assert any('pool="gpu"' in l for l in lines)
        assert any('pool="cpu"' in l for l in lines)
        assert any("hpc_cluster_pools_total 2" in l for l in lines)

    def test_node_states(self):
        """Emits node-by-state metrics."""
        nodes = [
            SimpleNamespace(name="n1", state=SimpleNamespace(value="idle")),
            SimpleNamespace(name="n2", state=SimpleNamespace(value="idle")),
            SimpleNamespace(name="n3", state=SimpleNamespace(value="busy")),
        ]
        provider = MagicMock()
        provider.cluster_type = SimpleNamespace(value="slurm")
        provider.is_healthy.return_value = True
        provider.get_resource_pools.return_value = []
        provider.get_nodes.return_value = nodes

        with patch("providers.factory.get_provider", return_value=provider):
            lines, errors = collect_cluster_metrics()

        assert any('hpc_cluster_nodes_by_state{state="idle"} 2' in l for l in lines)
        assert any('hpc_cluster_nodes_by_state{state="busy"} 1' in l for l in lines)

    def test_pools_exception_increments_errors(self):
        """get_resource_pools raises → errors += 1."""
        provider = MagicMock()
        provider.cluster_type = SimpleNamespace(value="slurm")
        provider.is_healthy.return_value = True
        provider.get_resource_pools.side_effect = RuntimeError("oops")
        provider.get_nodes.return_value = []

        with patch("providers.factory.get_provider", return_value=provider):
            lines, errors = collect_cluster_metrics()

        assert errors >= 1

    def test_nodes_exception_increments_errors(self):
        """get_nodes raises → errors += 1."""
        provider = MagicMock()
        provider.cluster_type = SimpleNamespace(value="slurm")
        provider.is_healthy.return_value = True
        provider.get_resource_pools.return_value = []
        provider.get_nodes.side_effect = RuntimeError("oops")

        with patch("providers.factory.get_provider", return_value=provider):
            lines, errors = collect_cluster_metrics()

        assert errors >= 1

    def test_no_errors_on_success(self):
        """All calls succeed → errors == 0."""
        provider = MagicMock()
        provider.cluster_type = SimpleNamespace(value="slurm")
        provider.is_healthy.return_value = True
        provider.get_resource_pools.return_value = []
        provider.get_nodes.return_value = []

        with patch("providers.factory.get_provider", return_value=provider):
            lines, errors = collect_cluster_metrics()

        assert errors == 0

    def test_metric_names_follow_convention(self):
        """All metric names start with hpc_cluster_."""
        provider = MagicMock()
        provider.cluster_type = SimpleNamespace(value="slurm")
        provider.is_healthy.return_value = True
        pool = SimpleNamespace(name="p", total_nodes=1, available_nodes=1, total_cpus=4, total_gpus=1)
        provider.get_resource_pools.return_value = [pool]
        node = SimpleNamespace(name="n1", state=SimpleNamespace(value="idle"))
        provider.get_nodes.return_value = [node]

        with patch("providers.factory.get_provider", return_value=provider):
            lines, errors = collect_cluster_metrics()

        for line in lines:
            metric_name = line.split("{")[0].split(" ")[0]
            assert metric_name.startswith("hpc_cluster_"), f"Bad metric: {line}"

    def test_empty_cluster(self):
        """Empty cluster produces minimal metrics."""
        provider = MagicMock()
        provider.cluster_type = SimpleNamespace(value="standalone")
        provider.is_healthy.return_value = True
        provider.get_resource_pools.return_value = []
        provider.get_nodes.return_value = []

        with patch("providers.factory.get_provider", return_value=provider):
            lines, errors = collect_cluster_metrics()

        # At minimum: type + healthy + pools_total
        assert len(lines) >= 2
        assert errors == 0
