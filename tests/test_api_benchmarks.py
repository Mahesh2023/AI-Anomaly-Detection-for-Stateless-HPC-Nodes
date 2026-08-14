"""
tests/test_api_benchmarks.py — Tests for the new benchmark and agent API endpoints.

Covers:
    /api/v1/benchmarks
    /api/v1/agents/health
    /api/v1/agents/method
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

import api.middleware  # noqa: F401 — ensure middleware is registered
import api.routes  # noqa: F401 — ensure routes are registered
from app import app


@pytest.fixture
def client():
    """Provide a Flask test client with testing mode enabled."""
    from dash import html
    if app.layout is None:
        app.layout = html.Div("test")
    server = app.server
    server.config["TESTING"] = True
    with server.test_client() as c:
        yield c


@pytest.fixture(autouse=True)
def _clear_rate_limits():
    """Clear rate-limit counters before each test."""
    import api.middleware as mw
    mw._request_counts.clear()
    yield
    mw._request_counts.clear()


@pytest.fixture(autouse=True)
def _no_api_key(monkeypatch):
    """Disable API key auth by default in tests."""
    import api.middleware as mw
    monkeypatch.setattr(mw, "HPC_API_KEY", "")


# ═════════════════════════════════════════════════════════════════════════
# /api/v1/benchmarks
# ═════════════════════════════════════════════════════════════════════════

class TestBenchmarksEndpoint:
    """Tests for GET /api/v1/benchmarks."""

    def test_benchmarks_returns_200(self, client):
        resp = client.get("/api/v1/benchmarks")
        assert resp.status_code == 200

    def test_benchmarks_has_benchmark_types_key(self, client):
        resp = client.get("/api/v1/benchmarks")
        data = resp.get_json()
        assert "benchmark_types" in data

    def test_benchmarks_has_recent_results_key(self, client):
        resp = client.get("/api/v1/benchmarks")
        data = resp.get_json()
        assert "recent_results" in data

    def test_benchmark_types_is_list(self, client):
        resp = client.get("/api/v1/benchmarks")
        data = resp.get_json()
        assert isinstance(data["benchmark_types"], list)

    def test_recent_results_is_list(self, client):
        resp = client.get("/api/v1/benchmarks")
        data = resp.get_json()
        assert isinstance(data["recent_results"], list)

    def test_benchmark_types_not_empty(self, client):
        resp = client.get("/api/v1/benchmarks")
        data = resp.get_json()
        assert len(data["benchmark_types"]) > 0

    def test_all_benchmark_type_values_present(self, client):
        from benchmarks.runner import BenchmarkType
        resp = client.get("/api/v1/benchmarks")
        data = resp.get_json()
        names = {bt["name"] for bt in data["benchmark_types"]}
        for bt in BenchmarkType:
            assert bt.value in names, f"Missing benchmark type: {bt.value}"

    def test_benchmark_type_entry_has_name_and_label(self, client):
        resp = client.get("/api/v1/benchmarks")
        data = resp.get_json()
        for bt in data["benchmark_types"]:
            assert "name" in bt
            assert "label" in bt

    def test_benchmark_type_label_is_title_case(self, client):
        resp = client.get("/api/v1/benchmarks")
        data = resp.get_json()
        for bt in data["benchmark_types"]:
            expected = bt["name"].replace("_", " ").title()
            assert bt["label"] == expected

    def test_benchmark_types_count_matches_enum(self, client):
        from benchmarks.runner import BenchmarkType
        resp = client.get("/api/v1/benchmarks")
        data = resp.get_json()
        assert len(data["benchmark_types"]) == len(BenchmarkType)

    def test_benchmarks_has_cors_headers(self, client):
        resp = client.get("/api/v1/benchmarks")
        assert resp.headers.get("Access-Control-Allow-Origin") == "*"

    def test_benchmarks_recent_results_with_files(self, client, tmp_path):
        """When matching files exist in OUTPUTS_DIR, recent_results shows them."""
        from benchmarks.runner import BenchmarkType
        bt_val = list(BenchmarkType)[0].value
        (tmp_path / f"{bt_val}_20250101.json").write_text("{}")
        (tmp_path / f"{bt_val}_20250102.json").write_text("{}")
        with patch("api.routes.OUTPUTS_DIR", tmp_path):
            resp = client.get("/api/v1/benchmarks")
            data = resp.get_json()
            found = [r for r in data["recent_results"] if r["type"] == bt_val]
            assert len(found) == 1
            assert found[0]["count"] == 2

    def test_benchmarks_recent_results_latest_file(self, client, tmp_path):
        """latest_file should be the most recent (sorted reverse)."""
        from benchmarks.runner import BenchmarkType
        bt_val = list(BenchmarkType)[0].value
        (tmp_path / f"{bt_val}_20250101.json").write_text("{}")
        (tmp_path / f"{bt_val}_20250102.json").write_text("{}")
        with patch("api.routes.OUTPUTS_DIR", tmp_path):
            resp = client.get("/api/v1/benchmarks")
            data = resp.get_json()
            found = [r for r in data["recent_results"] if r["type"] == bt_val]
            assert found[0]["latest_file"] == f"{bt_val}_20250102.json"

    def test_benchmarks_recent_results_empty_when_no_files(self, client, tmp_path):
        """When no matching files, recent_results should be empty."""
        with patch("api.routes.OUTPUTS_DIR", tmp_path):
            resp = client.get("/api/v1/benchmarks")
            data = resp.get_json()
            assert data["recent_results"] == []


# ═════════════════════════════════════════════════════════════════════════
# /api/v1/agents/health
# ═════════════════════════════════════════════════════════════════════════

class TestAgentsHealthEndpoint:
    """Tests for GET /api/v1/agents/health."""

    def _mock_collector(self, method_value="ssh"):
        """Build a mock HealthCollector."""
        mock = MagicMock()
        mock.method.value = method_value
        return mock

    def _mock_node(self, name):
        node = MagicMock()
        node.name = name
        return node

    def test_agents_health_returns_200_no_nodes(self, client):
        mock_collector = self._mock_collector()
        with patch("api.routes.HealthCollector", return_value=mock_collector, create=True), \
             patch("api.routes.get_provider", side_effect=Exception("no provider"), create=True):
            # The route imports locally, so we patch in the routes module's namespace
            with patch.dict("sys.modules", {}):
                resp = client.get("/api/v1/agents/health")
                assert resp.status_code == 200

    def test_agents_health_no_nodes_discovered(self, client):
        mock_collector = self._mock_collector()
        with patch("agents.collector.HealthCollector", return_value=mock_collector):
            with patch("providers.factory.get_provider", side_effect=Exception("no provider")):
                resp = client.get("/api/v1/agents/health")
                data = resp.get_json()
                assert data.get("error") == "No nodes discovered"

    def test_agents_health_reports_method(self, client):
        mock_collector = self._mock_collector("local")
        with patch("agents.collector.HealthCollector", return_value=mock_collector):
            with patch("providers.factory.get_provider", side_effect=Exception("no")):
                resp = client.get("/api/v1/agents/health")
                data = resp.get_json()
                assert data["method"] == "local"

    def test_agents_health_with_nodes(self, client):
        from agents.collector import NodeHealth
        mock_collector = self._mock_collector("ssh")
        nh = NodeHealth(hostname="node01", status="ok")
        mock_collector.collect_all.return_value = {"node01": nh}

        mock_provider = MagicMock()
        mock_provider.get_nodes.return_value = [self._mock_node("node01")]

        with patch("agents.collector.HealthCollector", return_value=mock_collector):
            with patch("providers.factory.get_provider", return_value=mock_provider):
                resp = client.get("/api/v1/agents/health")
                data = resp.get_json()
                assert resp.status_code == 200
                assert data["node_count"] == 1
                assert "node01" in data["nodes"]
                assert data["nodes"]["node01"]["hostname"] == "node01"

    def test_agents_health_node_count(self, client):
        from agents.collector import NodeHealth
        mock_collector = self._mock_collector("ssh")
        nh1 = NodeHealth(hostname="n1", status="ok")
        nh2 = NodeHealth(hostname="n2", status="warning")
        mock_collector.collect_all.return_value = {"n1": nh1, "n2": nh2}

        mock_provider = MagicMock()
        mock_provider.get_nodes.return_value = [self._mock_node("n1"), self._mock_node("n2")]

        with patch("agents.collector.HealthCollector", return_value=mock_collector):
            with patch("providers.factory.get_provider", return_value=mock_provider):
                resp = client.get("/api/v1/agents/health")
                data = resp.get_json()
                assert data["node_count"] == 2

    def test_agents_health_error_handling(self, client):
        with patch("agents.collector.HealthCollector", side_effect=RuntimeError("collector broken")):
            resp = client.get("/api/v1/agents/health")
            assert resp.status_code == 500
            data = resp.get_json()
            assert "error" in data
            assert "collector broken" in data["error"]

    def test_agents_health_has_cors(self, client):
        mock_collector = self._mock_collector()
        with patch("agents.collector.HealthCollector", return_value=mock_collector):
            with patch("providers.factory.get_provider", side_effect=Exception("no")):
                resp = client.get("/api/v1/agents/health")
                assert resp.headers.get("Access-Control-Allow-Origin") == "*"


# ═════════════════════════════════════════════════════════════════════════
# /api/v1/agents/method
# ═════════════════════════════════════════════════════════════════════════

class TestAgentsMethodEndpoint:
    """Tests for GET /api/v1/agents/method."""

    def test_agents_method_returns_200(self, client):
        mock_collector = MagicMock()
        mock_collector.method.value = "ssh"
        with patch("agents.collector.HealthCollector", return_value=mock_collector):
            resp = client.get("/api/v1/agents/method")
            assert resp.status_code == 200

    def test_agents_method_returns_method_name(self, client):
        mock_collector = MagicMock()
        mock_collector.method.value = "kubectl"
        with patch("agents.collector.HealthCollector", return_value=mock_collector):
            resp = client.get("/api/v1/agents/method")
            data = resp.get_json()
            assert data["method"] == "kubectl"

    def test_agents_method_has_supported_methods(self, client):
        mock_collector = MagicMock()
        mock_collector.method.value = "ssh"
        with patch("agents.collector.HealthCollector", return_value=mock_collector):
            resp = client.get("/api/v1/agents/method")
            data = resp.get_json()
            assert "supported_methods" in data
            assert "ssh" in data["supported_methods"]
            assert "http" in data["supported_methods"]
            assert "kubectl" in data["supported_methods"]
            assert "daemonset" in data["supported_methods"]
            assert "local" in data["supported_methods"]

    def test_agents_method_error_handling(self, client):
        with patch("agents.collector.HealthCollector", side_effect=RuntimeError("config error")):
            resp = client.get("/api/v1/agents/method")
            assert resp.status_code == 500
            data = resp.get_json()
            assert "error" in data
            assert "config error" in data["error"]

    def test_agents_method_has_cors(self, client):
        mock_collector = MagicMock()
        mock_collector.method.value = "ssh"
        with patch("agents.collector.HealthCollector", return_value=mock_collector):
            resp = client.get("/api/v1/agents/method")
            assert resp.headers.get("Access-Control-Allow-Origin") == "*"

    def test_agents_method_supported_methods_count(self, client):
        mock_collector = MagicMock()
        mock_collector.method.value = "ssh"
        with patch("agents.collector.HealthCollector", return_value=mock_collector):
            resp = client.get("/api/v1/agents/method")
            data = resp.get_json()
            assert len(data["supported_methods"]) == 5
