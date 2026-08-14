"""
tests/test_api.py — Tests for the HPC Dashboard REST API.

Uses the Flask test client (``app.server.test_client()``) to exercise
every endpoint, including error handling, rate limiting, and API key auth.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

import api.middleware  # noqa: F401 — ensure middleware is registered
import api.routes  # noqa: F401 — ensure routes are registered

# Import the Dash app; this also triggers route registration via api.routes
from app import app


@pytest.fixture
def client():
    """Provide a Flask test client with testing mode enabled."""
    from dash import html
    # Set a minimal layout to satisfy Dash validation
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


# ── Health endpoint ──────────────────────────────────────────────────────

class TestHealth:
    def test_health_returns_ok(self, client):
        resp = client.get("/api/v1/health")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["status"] in ("ok", "degraded")
        assert "timestamp" in data

    def test_health_has_cors_headers(self, client):
        resp = client.get("/api/v1/health")
        assert resp.headers.get("Access-Control-Allow-Origin") == "*"

    def test_health_returns_version(self, client):
        resp = client.get("/api/v1/health")
        data = resp.get_json()
        assert "version" in data
        assert isinstance(data["version"], str)

    def test_health_returns_uptime(self, client):
        resp = client.get("/api/v1/health")
        data = resp.get_json()
        assert "uptime_seconds" in data
        assert isinstance(data["uptime_seconds"], (int, float))
        assert data["uptime_seconds"] >= 0

    def test_health_returns_started_at(self, client):
        resp = client.get("/api/v1/health")
        data = resp.get_json()
        assert "started_at" in data

    def test_health_returns_checks(self, client):
        resp = client.get("/api/v1/health")
        data = resp.get_json()
        assert "checks" in data
        assert "data_layer" in data["checks"]


# ── Cluster status ───────────────────────────────────────────────────────

class TestClusterStatus:
    def test_cluster_status_no_data(self, client):
        with patch("api.routes._get_cluster_status", return_value=None):
            resp = client.get("/api/v1/cluster/status")
            assert resp.status_code == 200
            data = resp.get_json()
            assert "error" in data or "nodes" in data

    def test_cluster_status_with_data(self, client):
        mock_status = {
            "job": {"job_id": "123", "batch_host": "node01", "timestamp": "2025-01-15", "totals": {}},
            "nodes": {
                "node01": {
                    "basic": {"slurmd_active": "active", "uptime": "1 day"},
                    "state": "OK",
                },
            },
        }
        with patch("api.routes._get_cluster_status", return_value=mock_status):
            resp = client.get("/api/v1/cluster/status")
            assert resp.status_code == 200
            data = resp.get_json()
            assert "nodes" in data
            assert "node01" in data["nodes"]


# ── Cluster nodes list ───────────────────────────────────────────────────

class TestClusterNodes:
    def test_nodes_empty(self, client):
        with patch("api.routes._get_cluster_status", return_value=None):
            resp = client.get("/api/v1/cluster/nodes")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["nodes"] == []

    def test_nodes_list(self, client):
        mock_status = {
            "job": {},
            "nodes": {
                "node01": {
                    "basic": {"slurmd_active": "active", "uptime": "up 2d", "loadavg": "1.0"},
                    "state": "OK",
                },
                "node02": {
                    "basic": {"slurmd_active": "inactive", "uptime": "", "loadavg": ""},
                    "state": "WARN",
                },
            },
        }
        with patch("api.routes._get_cluster_status", return_value=mock_status):
            resp = client.get("/api/v1/cluster/nodes")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["count"] == 2
            names = [n["name"] for n in data["nodes"]]
            assert "node01" in names
            assert "node02" in names


# ── Single node detail ───────────────────────────────────────────────────

class TestClusterNodeDetail:
    _mock_status = {
        "job": {},
        "nodes": {
            "node01": {
                "basic": {"slurmd_active": "active"},
                "cpu": {"cores": 128},
                "state": "OK",
            },
        },
    }

    def test_node_found(self, client):
        with patch("api.routes._get_cluster_status", return_value=self._mock_status):
            resp = client.get("/api/v1/cluster/nodes/node01")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["name"] == "node01"
            assert data["state"] == "OK"

    def test_node_not_found(self, client):
        with patch("api.routes._get_cluster_status", return_value=self._mock_status):
            resp = client.get("/api/v1/cluster/nodes/nonexistent")
            assert resp.status_code == 404
            data = resp.get_json()
            assert "error" in data
            assert "nonexistent" in data["error"]

    def test_node_no_cluster_data(self, client):
        with patch("api.routes._get_cluster_status", return_value=None):
            resp = client.get("/api/v1/cluster/nodes/node01")
            assert resp.status_code == 404


# ── Historical jobs ──────────────────────────────────────────────────────

class TestClusterJobs:
    def test_jobs_empty(self, client):
        with patch("api.routes._get_historical_jobs", return_value=[]):
            resp = client.get("/api/v1/cluster/jobs")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["jobs"] == []
            assert data["count"] == 0

    def test_jobs_with_data(self, client):
        mock_jobs = [
            {"job_id": "100", "timestamp": "2025-01-15", "batch_host": "node01", "totals": {}, "file": "h.json"},
        ]
        with patch("api.routes._get_historical_jobs", return_value=mock_jobs):
            resp = client.get("/api/v1/cluster/jobs")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["count"] == 1


# ── Benchmarks history ───────────────────────────────────────────────────

class TestBenchmarksHistory:
    def test_benchmarks_history(self, client):
        mock_history = {"stress": [{"file": "stress_1.json", "run_id": "1"}]}
        with patch("api.routes._scan_benchmark_files", return_value=mock_history):
            resp = client.get("/api/v1/benchmarks/history")
            assert resp.status_code == 200
            data = resp.get_json()
            assert "benchmarks" in data
            assert "types" in data
            assert "total_files" in data


# ── Benchmarks compare ───────────────────────────────────────────────────

class TestBenchmarksCompare:
    def test_compare_missing_params(self, client):
        resp = client.get("/api/v1/benchmarks/compare")
        assert resp.status_code == 400
        data = resp.get_json()
        assert "error" in data

    def test_compare_invalid_type(self, client):
        resp = client.get("/api/v1/benchmarks/compare?type=unknown&run_a=1&run_b=2")
        assert resp.status_code == 400

    def test_compare_run_not_found(self, client):
        with patch("api.routes._load_benchmark_file", return_value=(None, None)):
            resp = client.get("/api/v1/benchmarks/compare?type=stress&run_a=1&run_b=2")
            assert resp.status_code == 404

    def test_compare_success(self, client):
        def _mock_load(bench_type, run_id):
            return ({"result": f"data_{run_id}"}, f"{bench_type}_{run_id}.json")

        with patch("api.routes._load_benchmark_file", side_effect=_mock_load):
            resp = client.get("/api/v1/benchmarks/compare?type=stress&run_a=1&run_b=2")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["type"] == "stress"
            assert data["run_a"]["id"] == "1"
            assert data["run_b"]["id"] == "2"


# ── Alerts ───────────────────────────────────────────────────────────────

class TestAlerts:
    def test_alerts_empty(self, client):
        with patch("api.routes._get_alerts", return_value=[]):
            resp = client.get("/api/v1/alerts")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["alerts"] == []
            assert data["count"] == 0

    def test_alerts_with_data(self, client):
        mock_alerts = [{"level": "warning", "message": "High load on node01"}]
        with patch("api.routes._get_alerts", return_value=mock_alerts):
            resp = client.get("/api/v1/alerts")
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["count"] == 1


# ── Rate limiting ────────────────────────────────────────────────────────

class TestRateLimiting:
    def test_rate_limit_exceeded(self, client):
        import time

        import api.middleware as mw

        # Pre-fill rate limit counter for 127.0.0.1
        now = time.time()
        mw._request_counts["127.0.0.1"] = [now] * 100

        resp = client.get("/api/v1/health")
        assert resp.status_code == 429
        data = resp.get_json()
        assert "Rate limit" in data["error"]

    def test_rate_limit_allows_normal_traffic(self, client):
        # Make several requests — should all succeed
        for _ in range(5):
            resp = client.get("/api/v1/health")
            assert resp.status_code == 200


# ── API key authentication ───────────────────────────────────────────────

class TestAPIKeyAuth:
    def test_auth_rejected_without_key(self, client, monkeypatch):
        import api.middleware as mw
        monkeypatch.setattr(mw, "HPC_API_KEY", "secret-key-123")

        resp = client.get("/api/v1/health")
        assert resp.status_code == 401
        data = resp.get_json()
        assert "Unauthorized" in data["error"]

    def test_auth_rejected_wrong_key(self, client, monkeypatch):
        import api.middleware as mw
        monkeypatch.setattr(mw, "HPC_API_KEY", "secret-key-123")

        resp = client.get("/api/v1/health", headers={"X-API-Key": "wrong-key"})
        assert resp.status_code == 401

    def test_auth_accepted_with_header(self, client, monkeypatch):
        import api.middleware as mw
        monkeypatch.setattr(mw, "HPC_API_KEY", "secret-key-123")

        resp = client.get("/api/v1/health", headers={"X-API-Key": "secret-key-123"})
        assert resp.status_code == 200

    def test_auth_accepted_with_query_param(self, client, monkeypatch):
        import api.middleware as mw
        monkeypatch.setattr(mw, "HPC_API_KEY", "secret-key-123")

        resp = client.get("/api/v1/health?api_key=secret-key-123")
        assert resp.status_code == 200

    def test_no_auth_when_key_empty(self, client, monkeypatch):
        import api.middleware as mw
        monkeypatch.setattr(mw, "HPC_API_KEY", "")

        resp = client.get("/api/v1/health")
        assert resp.status_code == 200


# ── JSON response format ────────────────────────────────────────────────

class TestJSONFormat:
    """Verify all endpoints return valid JSON with correct content type."""

    endpoints = [
        "/api/v1/health",
        "/api/v1/cluster/status",
        "/api/v1/cluster/nodes",
        "/api/v1/cluster/jobs",
        "/api/v1/benchmarks/history",
        "/api/v1/alerts",
    ]

    def test_all_endpoints_return_json(self, client):
        for endpoint in self.endpoints:
            with patch("api.routes._get_cluster_status", return_value=None), \
                 patch("api.routes._get_historical_jobs", return_value=[]), \
                 patch("api.routes._get_alerts", return_value=[]), \
                 patch("api.routes._scan_benchmark_files", return_value={}):
                resp = client.get(endpoint)
                assert resp.content_type.startswith("application/json"), (
                    f"{endpoint} returned {resp.content_type}"
                )
                # Verify it's parseable JSON
                data = resp.get_json()
                assert data is not None, f"{endpoint} returned non-JSON body"
