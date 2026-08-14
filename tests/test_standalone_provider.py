"""Tests for the Standalone provider (``providers/standalone.py``).

The standalone provider is a no-op backend that should work without
any cluster connectivity and return empty/graceful defaults.
"""
from __future__ import annotations

import pytest

from providers.base import (
    ClusterType,
    CommandResult,
    NodeState,
)
from providers.standalone import StandaloneProvider


@pytest.fixture
def provider():
    return StandaloneProvider()


class TestStandaloneIdentity:
    def test_cluster_type(self, provider):
        assert provider.cluster_type == ClusterType.STANDALONE

    def test_name(self, provider):
        assert isinstance(provider.name, str)
        assert len(provider.name) > 0


class TestStandaloneNodes:
    def test_get_nodes_empty(self, provider):
        assert provider.get_nodes() == []

    def test_get_nodes_with_partition(self, provider):
        assert provider.get_nodes(partition="gpu") == []

    def test_get_node_returns_none(self, provider):
        assert provider.get_node("any-node") is None

    def test_get_idle_nodes_empty(self, provider):
        assert provider.get_idle_nodes() == []

    def test_get_node_count_zero(self, provider):
        assert provider.get_node_count() == 0

    def test_get_node_count_with_state(self, provider):
        assert provider.get_node_count(state=NodeState.IDLE) == 0


class TestStandaloneResourcePools:
    def test_get_resource_pools_empty(self, provider):
        assert provider.get_resource_pools() == []

    def test_get_default_pool_none(self, provider):
        assert provider.get_default_pool() is None


class TestStandaloneJobs:
    def test_submit_job_raises(self, provider):
        with pytest.raises(NotImplementedError, match="not supported"):
            provider.submit_job("echo hello")

    def test_get_job_none(self, provider):
        assert provider.get_job("12345") is None

    def test_cancel_job_false(self, provider):
        assert provider.cancel_job("12345") is False

    def test_wait_for_job_raises(self, provider):
        with pytest.raises(NotImplementedError, match="not supported"):
            provider.wait_for_job("12345")

    def test_get_job_output_empty(self, provider):
        stdout, stderr = provider.get_job_output("12345")
        assert stdout == ""
        assert stderr == ""


class TestStandaloneExecution:
    def test_run_command_returns_result(self, provider):
        result = provider.run_command("echo hello")
        assert isinstance(result, CommandResult)
        assert result.exit_code == -1
        assert "standalone" in result.stderr.lower() or "Standalone" in result.stderr

    def test_run_command_on_nodes(self, provider):
        nodes = ["n1", "n2"]
        results = provider.run_command_on_nodes("hostname", nodes)
        assert set(results.keys()) == {"n1", "n2"}
        for r in results.values():
            assert isinstance(r, CommandResult)
            assert r.exit_code == -1


class TestStandaloneFileOps:
    def test_upload_false(self, provider):
        assert provider.upload_file("/local/file", "/remote/file") is False

    def test_download_false(self, provider):
        assert provider.download_file("/remote/file", "/local/file") is False


class TestStandaloneHealth:
    def test_is_healthy(self, provider):
        assert provider.is_healthy() is True

    def test_get_cluster_info(self, provider):
        info = provider.get_cluster_info()
        assert info["type"] == "standalone"
        assert "name" in info
        assert isinstance(info, dict)

    def test_cluster_info_has_scheduler(self, provider):
        info = provider.get_cluster_info()
        assert info.get("scheduler") == "none"
