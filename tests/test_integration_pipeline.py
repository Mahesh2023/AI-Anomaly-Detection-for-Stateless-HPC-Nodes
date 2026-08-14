"""
tests/test_integration_pipeline.py — Full data-pipeline integration tests.

Tests the complete chain: mock health JSON files on disk → data.health.load_health_json()
→ data.health.consolidate_nodes() → data.cluster.get_full_cluster_status()
→ data.alerts.check_cluster_alerts() → callback helpers that produce Dash components.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


# ─────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────

def _make_healthy_health_json(job_id: str = "50001", n_nodes: int = 4) -> dict[str, Any]:
    """Create a realistic health JSON for a fully healthy cluster."""
    nodes = []
    for i in range(1, n_nodes + 1):
        name = f"node{i:03d}"
        nodes.append({
            "node": name,
            "sections": {
                "BASIC": {
                    "parsed": {
                        "node": name,
                        "timestamp": "2025-06-01 12:00:00",
                        "kernel": "5.15.0-91-generic",
                        "os": "Ubuntu 22.04.3 LTS",
                        "uptime": "up 5 days, 3 hours",
                        "loadavg": "1.25 1.10 0.95",
                        "slurmd_active": "active",
                    },
                    "raw": (
                        f"node={name}\n"
                        "slurmd_active=active\n"
                        "loadavg=1.25 1.10 0.95\n"
                    ),
                },
            },
        })
        nodes.append({
            "node": name,
            "sections": {
                "MEMORY": {
                    "raw": (
                        "MemTotal:     527564800 kB\n"
                        "MemFree:      471859200 kB\n"
                        "MemAvailable: 503316480 kB\n"
                    ),
                },
            },
        })
        nodes.append({
            "node": name,
            "sections": {
                "CPU": {
                    "raw": (
                        "Architecture:          x86_64\n"
                        "CPU(s):                128\n"
                        "Thread(s) per core:    2\n"
                        "Core(s) per socket:    32\n"
                        "Socket(s):             2\n"
                        "Model name:            AMD EPYC 9454\n"
                    ),
                },
            },
        })
    return {
        "job_id": job_id,
        "batch_host": "node001",
        "timestamp": "2025-06-01 12:00:00",
        "totals": {"total_nodes": n_nodes, "ok": n_nodes, "warn": 0},
        "nodes": nodes,
    }


def _make_degraded_health_json() -> dict[str, Any]:
    """Health JSON with degraded nodes: GPU error, slurmd inactive, link down."""
    return {
        "job_id": "50002",
        "batch_host": "node001",
        "timestamp": "2025-06-02 08:00:00",
        "totals": {"total_nodes": 3, "ok": 1, "warn": 2},
        "nodes": [
            # Node 1: healthy
            {
                "node": "node001",
                "sections": {
                    "BASIC": {
                        "parsed": {"slurmd_active": "active", "loadavg": "1.0 0.8 0.7"},
                        "raw": "slurmd_active=active\nloadavg=1.0 0.8 0.7\n",
                    },
                },
            },
            {
                "node": "node001",
                "sections": {
                    "CPU": {"raw": "CPU(s):                64\n"},
                    "MEMORY": {"raw": "MemTotal: 263782400 kB\nMemFree: 200000000 kB\nMemAvailable: 240000000 kB\n"},
                },
            },
            # Node 2: slurmd inactive + GPU error
            {
                "node": "node002",
                "sections": {
                    "BASIC": {
                        "parsed": {"slurmd_active": "inactive", "loadavg": "80.0 75.0 70.0"},
                        "raw": "slurmd_active=inactive\nloadavg=80.0 75.0 70.0\n",
                    },
                },
            },
            {
                "node": "node002",
                "sections": {
                    "DMESG": {
                        "raw": "2025-06-02 GPU has fallen off the bus\n2025-06-02 Xid error\n",
                    },
                    "CPU": {"raw": "CPU(s):                64\n"},
                    "MEMORY": {"raw": "MemTotal: 263782400 kB\nMemFree: 10000000 kB\nMemAvailable: 15000000 kB\n"},
                },
            },
            # Node 3: network link down + NTP offset high
            {
                "node": "node003",
                "sections": {
                    "BASIC": {
                        "parsed": {"slurmd_active": "active", "loadavg": "2.0 1.5 1.2"},
                        "raw": "slurmd_active=active\nloadavg=2.0 1.5 1.2\n",
                    },
                },
            },
            {
                "node": "node003",
                "sections": {
                    "NETWORK": {
                        "raw": "eth0 DOWN\nWARNING: link down detected\n",
                    },
                    "CPU": {"raw": "CPU(s):                64\n"},
                    "MEMORY": {"raw": "MemTotal: 263782400 kB\nMemFree: 200000000 kB\nMemAvailable: 240000000 kB\n"},
                    "TIME_SYNC": {
                        "raw": "offset  12.345 seconds\n",
                    },
                },
            },
        ],
    }


@pytest.fixture
def healthy_cluster_dir(tmp_path):
    """Temp dir with a healthy cluster health file."""
    outputs = tmp_path / "outputs"
    outputs.mkdir()
    data = _make_healthy_health_json("50001", n_nodes=4)
    (outputs / "health_50001.json").write_text(json.dumps(data))
    (outputs / "latest.json").write_text(json.dumps(data))
    return outputs


@pytest.fixture
def degraded_cluster_dir(tmp_path):
    """Temp dir with a degraded cluster health file."""
    outputs = tmp_path / "outputs"
    outputs.mkdir()
    data = _make_degraded_health_json()
    (outputs / "health_50002.json").write_text(json.dumps(data))
    (outputs / "latest.json").write_text(json.dumps(data))
    return outputs


@pytest.fixture
def multi_snapshot_dir(tmp_path):
    """Temp dir with multiple health snapshots for historical tests."""
    outputs = tmp_path / "outputs"
    outputs.mkdir()
    for i, (jid, ts) in enumerate([
        ("60001", "2025-05-01 10:00:00"),
        ("60002", "2025-05-15 14:30:00"),
        ("60003", "2025-06-01 09:00:00"),
    ]):
        data = _make_healthy_health_json(jid, n_nodes=2 + i)
        data["timestamp"] = ts
        (outputs / f"health_{jid}.json").write_text(json.dumps(data))
    # latest points to the most recent
    data = _make_healthy_health_json("60003", n_nodes=4)
    data["timestamp"] = "2025-06-01 09:00:00"
    (outputs / "latest.json").write_text(json.dumps(data))
    return outputs


@pytest.fixture
def empty_outputs_dir(tmp_path):
    """Empty outputs directory."""
    outputs = tmp_path / "outputs"
    outputs.mkdir()
    return outputs


@pytest.fixture(autouse=True)
def _clear_caches():
    """Clear data caches before and after each test."""
    from data.cache import clear_all
    clear_all()
    yield
    clear_all()


# ═══════════════════════════════════════════════════════════════════
# 1) Health data → cluster status → overview cards
# ═══════════════════════════════════════════════════════════════════

class TestHealthToClusterPipeline:
    """Test the full chain: health JSON → consolidate → cluster status."""

    def test_healthy_cluster_produces_all_ok_nodes(self, healthy_cluster_dir):
        """A fully healthy cluster should have all nodes with state=OK."""
        from data.cluster import get_full_cluster_status
        from data.health import load_health_json

        raw = load_health_json(healthy_cluster_dir / "latest.json")
        assert raw is not None
        assert raw["job_id"] == "50001"

        with patch("data.health.OUTPUTS_DIR", healthy_cluster_dir), \
             patch("data.cluster._live_slurm_nodes", return_value=[]):
            result = get_full_cluster_status()

        assert result is not None
        assert len(result["nodes"]) == 4
        for name, nd in result["nodes"].items():
            assert nd["state"] == "OK", f"Node {name} should be OK"
            assert nd["flags"] == [] or nd["flags"] == set()

    def test_degraded_cluster_flags_bad_nodes(self, degraded_cluster_dir):
        """Degraded nodes should be flagged with state=WARN and proper flags."""
        from data.cluster import get_full_cluster_status

        with patch("data.health.OUTPUTS_DIR", degraded_cluster_dir), \
             patch("data.cluster._live_slurm_nodes", return_value=[]):
            result = get_full_cluster_status()

        assert result is not None
        nodes = result["nodes"]
        # Node 1 should be OK
        assert nodes["node001"]["state"] == "OK"
        # Node 2 should be WARN with gpu_error and slurmd flags
        assert nodes["node002"]["state"] == "WARN"
        assert "gpu_error" in nodes["node002"]["flags"]
        assert "slurmd!=active" in nodes["node002"]["flags"]
        # Node 3 should be WARN with net_link_down
        assert nodes["node003"]["state"] == "WARN"
        assert "net_link_down" in nodes["node003"]["flags"]

    def test_cluster_status_has_job_info(self, healthy_cluster_dir):
        """The cluster status should include job metadata."""
        from data.cluster import get_full_cluster_status

        with patch("data.health.OUTPUTS_DIR", healthy_cluster_dir), \
             patch("data.cluster._live_slurm_nodes", return_value=[]):
            result = get_full_cluster_status()

        assert result["job"]["job_id"] == "50001"
        assert result["job"]["batch_host"] == "node001"
        assert result["job"]["timestamp"] == "2025-06-01 12:00:00"

    def test_cluster_node_info_has_extracted_fields(self, healthy_cluster_dir):
        """Each node should have extracted CPU, memory, basic info."""
        from data.cluster import get_full_cluster_status

        with patch("data.health.OUTPUTS_DIR", healthy_cluster_dir), \
             patch("data.cluster._live_slurm_nodes", return_value=[]):
            result = get_full_cluster_status()

        nd = result["nodes"]["node001"]
        assert "basic" in nd and "cpu" in nd and "memory" in nd
        assert nd["basic"]["slurmd_active"] == "active"
        assert nd["cpu"]["cpus"] == "128"
        assert "total_gb" in nd["memory"]

    def test_healthy_cluster_to_stat_cards(self, healthy_cluster_dir):
        """The full chain through _build_stat_cards should produce 6 stat cards."""
        from callbacks.overview import _build_stat_cards
        from data.cluster import get_full_cluster_status

        with patch("data.health.OUTPUTS_DIR", healthy_cluster_dir), \
             patch("data.cluster._live_slurm_nodes", return_value=[]):
            result = get_full_cluster_status()

        nodes = result["nodes"]
        node_names = sorted(nodes.keys())
        cards, ok_count, warn_count, all_flags = _build_stat_cards(nodes, node_names)

        assert len(cards) == 6
        assert ok_count == 4
        assert warn_count == 0
        assert len(all_flags) == 0

    def test_degraded_cluster_to_stat_cards(self, degraded_cluster_dir):
        """Degraded cluster stat cards should report warn counts and flags."""
        from callbacks.overview import _build_stat_cards
        from data.cluster import get_full_cluster_status

        with patch("data.health.OUTPUTS_DIR", degraded_cluster_dir), \
             patch("data.cluster._live_slurm_nodes", return_value=[]):
            result = get_full_cluster_status()

        nodes = result["nodes"]
        node_names = sorted(nodes.keys())
        cards, ok_count, warn_count, all_flags = _build_stat_cards(nodes, node_names)

        assert len(cards) == 6
        assert ok_count == 1
        assert warn_count == 2
        assert len(all_flags) > 0


# ═══════════════════════════════════════════════════════════════════
# 2) Health data → alerts → alert banners
# ═══════════════════════════════════════════════════════════════════

class TestHealthToAlertsPipeline:
    """Test the chain: cluster status → check_cluster_alerts → alert store."""

    def _reset_alert_store(self):
        from data.alerts import alert_store
        alert_store.clear_all()

    def test_healthy_cluster_generates_no_critical_alerts(self, healthy_cluster_dir):
        """A healthy cluster should not generate CRITICAL alerts."""
        from data.alerts import AlertLevel, check_cluster_alerts
        from data.cluster import get_full_cluster_status

        self._reset_alert_store()

        with patch("data.health.OUTPUTS_DIR", healthy_cluster_dir), \
             patch("data.cluster._live_slurm_nodes", return_value=[]):
            status = get_full_cluster_status()

        alerts = check_cluster_alerts(status)
        critical = [a for a in alerts if a.level == AlertLevel.CRITICAL]
        assert len(critical) == 0

    def test_degraded_cluster_generates_gpu_alert(self, degraded_cluster_dir):
        """GPU error should generate a CRITICAL alert."""
        from data.alerts import AlertLevel, check_cluster_alerts
        from data.cluster import get_full_cluster_status

        self._reset_alert_store()

        with patch("data.health.OUTPUTS_DIR", degraded_cluster_dir), \
             patch("data.cluster._live_slurm_nodes", return_value=[]):
            status = get_full_cluster_status()

        alerts = check_cluster_alerts(status)
        gpu_alerts = [a for a in alerts if a.level == AlertLevel.CRITICAL and "GPU" in a.message]
        assert len(gpu_alerts) >= 1

    def test_degraded_cluster_generates_slurmd_alert(self, degraded_cluster_dir):
        """Inactive slurmd should generate a CRITICAL alert."""
        from data.alerts import AlertLevel, check_cluster_alerts
        from data.cluster import get_full_cluster_status

        self._reset_alert_store()

        with patch("data.health.OUTPUTS_DIR", degraded_cluster_dir), \
             patch("data.cluster._live_slurm_nodes", return_value=[]):
            status = get_full_cluster_status()

        alerts = check_cluster_alerts(status)
        slurmd_alerts = [a for a in alerts if a.level == AlertLevel.CRITICAL and "slurmd" in a.message]
        assert len(slurmd_alerts) >= 1

    def test_degraded_cluster_generates_network_alert(self, degraded_cluster_dir):
        """Network link down should generate a WARNING alert."""
        from data.alerts import AlertLevel, check_cluster_alerts
        from data.cluster import get_full_cluster_status

        self._reset_alert_store()

        with patch("data.health.OUTPUTS_DIR", degraded_cluster_dir), \
             patch("data.cluster._live_slurm_nodes", return_value=[]):
            status = get_full_cluster_status()

        alerts = check_cluster_alerts(status)
        net_alerts = [a for a in alerts if a.level == AlertLevel.WARNING and "Network" in a.message]
        assert len(net_alerts) >= 1

    def test_alert_banner_hidden_for_healthy_cluster(self, healthy_cluster_dir):
        """Alert banner should be hidden when cluster is healthy."""
        from callbacks.overview import _build_alert_banner

        _, banner_style = _build_alert_banner(
            anomaly_on=False, warn_count=0, issues_found=[]
        )
        assert banner_style.get("display") == "none"

    def test_alert_banner_shown_for_anomaly_with_warnings(self):
        """Alert banner should be shown when anomaly mode is on and there are warnings."""
        from callbacks.overview import _build_alert_banner

        banner_content, banner_style = _build_alert_banner(
            anomaly_on=True, warn_count=3, issues_found=["node1: gpu_error", "node2: net_link_down"]
        )
        assert banner_style.get("display") == "block"
        assert banner_content is not None

    def test_alert_store_counts_by_level(self, degraded_cluster_dir):
        """Alert store count_by_level should reflect generated alerts."""
        from data.alerts import alert_store, check_cluster_alerts
        from data.cluster import get_full_cluster_status

        self._reset_alert_store()

        with patch("data.health.OUTPUTS_DIR", degraded_cluster_dir), \
             patch("data.cluster._live_slurm_nodes", return_value=[]):
            status = get_full_cluster_status()

        check_cluster_alerts(status)
        counts = alert_store.count_by_level()
        assert isinstance(counts, dict)
        assert "CRITICAL" in counts
        assert "WARNING" in counts
        assert counts["CRITICAL"] >= 1  # at least GPU error and slurmd inactive


# ═══════════════════════════════════════════════════════════════════
# 3) Empty outputs → graceful fallbacks
# ═══════════════════════════════════════════════════════════════════

class TestEmptyOutputsFallbacks:
    """Verify the pipeline degrades gracefully with no data."""

    def test_empty_dir_returns_no_health_files(self, empty_outputs_dir):
        """get_all_health_files should return empty list for empty dir."""
        from data.health import get_all_health_files

        with patch("data.health.OUTPUTS_DIR", empty_outputs_dir):
            files = get_all_health_files()
        assert files == []

    def test_empty_dir_returns_none_latest_health(self, empty_outputs_dir):
        """get_latest_health should return None when no files exist."""
        from data.health import get_latest_health

        with patch("data.health.OUTPUTS_DIR", empty_outputs_dir):
            result = get_latest_health()
        assert result is None

    def test_empty_dir_cluster_status_is_none(self, empty_outputs_dir):
        """get_full_cluster_status should return None with no health data and no SLURM."""
        from data.cluster import get_full_cluster_status

        with patch("data.health.OUTPUTS_DIR", empty_outputs_dir), \
             patch("data.cluster._live_slurm_nodes", return_value=[]):
            result = get_full_cluster_status()
        assert result is None

    def test_empty_dir_historical_jobs_empty(self, empty_outputs_dir):
        """get_historical_jobs should return empty list for empty dir."""
        from data.cluster import get_historical_jobs

        with patch("data.health.OUTPUTS_DIR", empty_outputs_dir):
            jobs = get_historical_jobs()
        assert jobs == []

    def test_check_cluster_alerts_with_none(self):
        """check_cluster_alerts(None) should return empty list."""
        from data.alerts import check_cluster_alerts

        alerts = check_cluster_alerts(None)
        assert alerts == []

    def test_consolidate_nodes_with_empty_data(self):
        """consolidate_nodes with empty/missing 'nodes' key → empty dict."""
        from data.health import consolidate_nodes

        assert consolidate_nodes({}) == {}
        assert consolidate_nodes({"nodes": []}) == {}
        assert consolidate_nodes(None) == {}


# ═══════════════════════════════════════════════════════════════════
# 4) Multiple health snapshots → historical job list
# ═══════════════════════════════════════════════════════════════════

class TestMultiSnapshotPipeline:
    """Test the pipeline with multiple health check snapshots."""

    def test_historical_jobs_returns_all_snapshots(self, multi_snapshot_dir):
        """All health_*.json files should appear in historical jobs."""
        from data.cluster import get_historical_jobs

        with patch("data.health.OUTPUTS_DIR", multi_snapshot_dir):
            jobs = get_historical_jobs()

        assert len(jobs) == 3
        job_ids = {str(j["job_id"]) for j in jobs}
        assert job_ids == {"60001", "60002", "60003"}

    def test_historical_jobs_have_timestamps(self, multi_snapshot_dir):
        """Each historical job should have a timestamp."""
        from data.cluster import get_historical_jobs

        with patch("data.health.OUTPUTS_DIR", multi_snapshot_dir):
            jobs = get_historical_jobs()

        for job in jobs:
            assert job["timestamp"] != ""

    def test_historical_jobs_have_totals(self, multi_snapshot_dir):
        """Each historical job should include totals with total_nodes."""
        from data.cluster import get_historical_jobs

        with patch("data.health.OUTPUTS_DIR", multi_snapshot_dir):
            jobs = get_historical_jobs()

        for job in jobs:
            assert "totals" in job
            assert "total_nodes" in job["totals"]

    def test_health_file_ordering_newest_first(self, multi_snapshot_dir):
        """get_all_health_files should sort by job_id descending."""
        from data.health import get_all_health_files

        with patch("data.health.OUTPUTS_DIR", multi_snapshot_dir):
            files = get_all_health_files()

        assert len(files) == 3
        # Newest (highest job_id) first
        assert "60003" in files[0].name
        assert "60001" in files[2].name

    def test_load_and_consolidate_each_snapshot(self, multi_snapshot_dir):
        """Each snapshot should be loadable and consolidatable."""
        from data.health import consolidate_nodes, get_all_health_files, load_health_json

        with patch("data.health.OUTPUTS_DIR", multi_snapshot_dir):
            files = get_all_health_files()

        for f in files:
            data = load_health_json(f)
            assert data is not None
            consolidated = consolidate_nodes(data)
            assert len(consolidated) > 0

    def test_corrupted_json_returns_none(self, tmp_path):
        """load_health_json should return None for corrupted files."""
        from data.health import load_health_json

        bad_file = tmp_path / "health_bad.json"
        bad_file.write_text("{ this is not valid json !!!")
        result = load_health_json(bad_file)
        assert result is None

    def test_missing_file_returns_none(self, tmp_path):
        """load_health_json should return None for missing files."""
        from data.health import load_health_json

        result = load_health_json(tmp_path / "nonexistent.json")
        assert result is None
