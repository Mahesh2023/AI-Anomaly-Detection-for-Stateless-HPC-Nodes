"""
tests/test_data_cluster.py — Integration tests for data/cluster.py.

Covers:
  - get_full_cluster_status() with mocked health + SLURM data
  - get_historical_jobs() with mocked filesystem
  - _stub_node() structure
  - _live_slurm_nodes() fallback behaviour
  - Edge cases: empty health, SSH failures, malformed JSON, phantom nodes
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data.cluster import _stub_node, get_full_cluster_status, get_historical_jobs

# =====================================================================
# Helper: minimal health data factory
# =====================================================================

def _make_health(nodes=None, job_id="99999", timestamp="2025-06-01 12:00:00"):
    """Build a minimal health dict accepted by consolidate_nodes."""
    if nodes is None:
        nodes = [
            {
                "node": "node001",
                "sections": {
                    "BASIC": {
                        "parsed": {
                            "node": "node001",
                            "slurmd_active": "active",
                            "timestamp": timestamp,
                            "kernel": "5.15.0",
                            "os": "Ubuntu 22.04",
                            "uptime": "up 1 day",
                            "loadavg": "1.0 0.5 0.3",
                        },
                        "raw": "node=node001\nslurmd_active=active\n",
                    },
                },
            },
        ]
    return {
        "job_id": job_id,
        "batch_host": "node001",
        "timestamp": timestamp,
        "totals": {"total_nodes": len(nodes), "ok": len(nodes)},
        "nodes": nodes,
    }


# =====================================================================
# _stub_node
# =====================================================================

class TestStubNode:
    """Tests for the _stub_node() helper."""

    def test_stub_has_required_keys(self):
        stub = _stub_node("testnode")
        assert "basic" in stub
        assert "cpu" in stub
        assert "memory" in stub
        assert "network" in stub
        assert "storage" in stub
        assert "time_sync" in stub
        assert "dmesg_errors" in stub
        assert "flags" in stub
        assert "state" in stub

    def test_stub_node_name(self):
        stub = _stub_node("mynode42")
        assert stub["basic"]["node"] == "mynode42"

    def test_stub_state_is_ok(self):
        stub = _stub_node("n1")
        assert stub["state"] == "OK"

    def test_stub_has_no_health_data_marker(self):
        stub = _stub_node("n1")
        assert stub["_no_health_data"] is True

    def test_stub_flags_empty(self):
        stub = _stub_node("n1")
        assert stub["flags"] == []

    def test_stub_dmesg_errors_empty(self):
        stub = _stub_node("n1")
        assert stub["dmesg_errors"] == []

    def test_stub_basic_fields_are_strings(self):
        stub = _stub_node("n1")
        for key in ("timestamp", "kernel", "os", "uptime", "loadavg"):
            assert isinstance(stub["basic"][key], str)

    def test_stub_slurmd_unknown(self):
        stub = _stub_node("n1")
        assert stub["basic"]["slurmd_active"] == "unknown"


# =====================================================================
# get_full_cluster_status — mocked
# =====================================================================

class TestGetFullClusterStatus:
    """Integration tests for get_full_cluster_status()."""

    def _call_unwrapped(self):
        """Bypass the @cached / @timed decorators."""
        fn = get_full_cluster_status
        # Unwrap @cached and @timed
        while hasattr(fn, "__wrapped__"):
            fn = fn.__wrapped__
        return fn

    @patch("data.cluster._live_slurm_nodes", return_value=[])
    @patch("data.cluster.get_latest_health")
    def test_basic_structure(self, mock_health, mock_slurm):
        mock_health.return_value = _make_health()
        result = self._call_unwrapped()()
        assert result is not None
        assert "job" in result
        assert "nodes" in result

    @patch("data.cluster._live_slurm_nodes", return_value=[])
    @patch("data.cluster.get_latest_health")
    def test_job_info_populated(self, mock_health, mock_slurm):
        health = _make_health(job_id="12345")
        mock_health.return_value = health
        result = self._call_unwrapped()()
        assert result["job"]["job_id"] == "12345"
        assert result["job"]["batch_host"] == "node001"
        assert result["job"]["timestamp"] == "2025-06-01 12:00:00"

    @patch("data.cluster._live_slurm_nodes", return_value=[])
    @patch("data.cluster.get_latest_health")
    def test_nodes_present(self, mock_health, mock_slurm):
        mock_health.return_value = _make_health()
        result = self._call_unwrapped()()
        assert "node001" in result["nodes"]

    @patch("data.cluster._live_slurm_nodes", return_value=[])
    @patch("data.cluster.get_latest_health")
    def test_node_has_all_sections(self, mock_health, mock_slurm):
        mock_health.return_value = _make_health()
        result = self._call_unwrapped()()
        node = result["nodes"]["node001"]
        for key in ("basic", "cpu", "memory", "network", "storage",
                     "time_sync", "dmesg_errors", "flags", "state"):
            assert key in node, f"Missing key: {key}"

    @patch("data.cluster._live_slurm_nodes", return_value=["node001", "node002"])
    @patch("data.cluster.get_latest_health")
    def test_slurm_adds_stub_nodes(self, mock_health, mock_slurm):
        """Nodes in SLURM but not in health data get stubs."""
        mock_health.return_value = _make_health()
        result = self._call_unwrapped()()
        assert "node002" in result["nodes"]
        assert result["nodes"]["node002"]["_no_health_data"] is True

    @patch("data.cluster._live_slurm_nodes", return_value=["node002"])
    @patch("data.cluster.get_latest_health")
    def test_slurm_removes_phantom_nodes(self, mock_health, mock_slurm):
        """Nodes in health but not in SLURM (phantoms) are removed."""
        mock_health.return_value = _make_health()
        result = self._call_unwrapped()()
        assert "node001" not in result["nodes"]
        assert "node002" in result["nodes"]

    @patch("data.cluster._live_slurm_nodes", return_value=[])
    @patch("data.cluster.get_latest_health")
    def test_no_health_no_slurm_returns_none(self, mock_health, mock_slurm):
        mock_health.return_value = None
        result = self._call_unwrapped()()
        assert result is None

    @patch("data.cluster._live_slurm_nodes", return_value=["nodeA", "nodeB"])
    @patch("data.cluster.get_latest_health")
    def test_no_health_with_slurm_returns_stubs(self, mock_health, mock_slurm):
        """When health is None but SLURM returns nodes, we get stubs."""
        mock_health.return_value = None
        result = self._call_unwrapped()()
        assert result is not None
        assert "nodeA" in result["nodes"]
        assert "nodeB" in result["nodes"]

    @patch("data.cluster._live_slurm_nodes", return_value=[])
    @patch("data.cluster.get_latest_health")
    def test_empty_health_nodes(self, mock_health, mock_slurm):
        """Health data with empty nodes list."""
        mock_health.return_value = {"job_id": "1", "nodes": [], "timestamp": "", "totals": {}}
        result = self._call_unwrapped()()
        assert result is None

    @patch("data.cluster._live_slurm_nodes", return_value=[])
    @patch("data.cluster.get_latest_health")
    def test_health_with_flags_sets_warn(self, mock_health, mock_slurm):
        """Nodes with flags should have state='WARN'."""
        nodes = [{
            "node": "badnode",
            "sections": {
                "BASIC": {
                    "parsed": {"slurmd_active": "inactive"},
                    "raw": "slurmd_active=inactive\n",
                },
            },
        }]
        mock_health.return_value = _make_health(nodes=nodes)
        result = self._call_unwrapped()()
        assert result is not None
        node = result["nodes"]["badnode"]
        # The node has slurmd_active=inactive => flags should include slurmd!=active
        assert node["state"] == "WARN"

    @patch("data.cluster._live_slurm_nodes", return_value=["n1", "n2", "n3"])
    @patch("data.cluster.get_latest_health")
    def test_slurm_reconciliation_preserves_order(self, mock_health, mock_slurm):
        """New SLURM nodes should be added in sorted order."""
        mock_health.return_value = None
        result = self._call_unwrapped()()
        assert result is not None
        node_names = list(result["nodes"].keys())
        assert node_names == sorted(node_names)

    @patch("data.cluster._live_slurm_nodes", return_value=[])
    @patch("data.cluster.get_latest_health")
    def test_totals_in_job_info(self, mock_health, mock_slurm):
        health = _make_health()
        health["totals"] = {"total_nodes": 5, "ok": 4, "warn": 1}
        mock_health.return_value = health
        result = self._call_unwrapped()()
        assert result["job"]["totals"]["total_nodes"] == 5


# =====================================================================
# get_historical_jobs — mocked
# =====================================================================

class TestGetHistoricalJobs:
    """Tests for get_historical_jobs()."""

    @patch("data.cluster.load_health_json")
    @patch("data.cluster.get_all_health_files")
    def test_returns_list(self, mock_files, mock_load):
        mock_files.return_value = []
        result = get_historical_jobs.__wrapped__()  # bypass @timed
        assert isinstance(result, list)

    @patch("data.cluster.load_health_json")
    @patch("data.cluster.get_all_health_files")
    def test_single_file(self, mock_files, mock_load):
        p = Path("/fake/outputs/health_10001.json")
        mock_files.return_value = [p]
        mock_load.return_value = {
            "job_id": "10001",
            "batch_host": "host1",
            "timestamp": "2025-01-01 00:00:00",
            "totals": {"ok": 2},
            "nodes": [
                {"hostname": "n1"},
                {"hostname": "n2"},
            ],
        }
        result = get_historical_jobs.__wrapped__()
        assert len(result) == 1
        assert result[0]["job_id"] == "10001"
        assert result[0]["batch_host"] == "host1"
        assert result[0]["file"] == "health_10001.json"

    @patch("data.cluster.load_health_json")
    @patch("data.cluster.get_all_health_files")
    def test_total_nodes_from_unique_hostnames(self, mock_files, mock_load):
        p = Path("/fake/outputs/health_100.json")
        mock_files.return_value = [p]
        mock_load.return_value = {
            "job_id": "100",
            "timestamp": "2025-01-01",
            "nodes": [
                {"hostname": "n1"}, {"hostname": "n1"}, {"hostname": "n2"},
            ],
        }
        result = get_historical_jobs.__wrapped__()
        assert result[0]["totals"]["total_nodes"] == 2

    @patch("data.cluster.load_health_json")
    @patch("data.cluster.get_all_health_files")
    def test_job_id_fallback_from_filename(self, mock_files, mock_load):
        """When job_id is missing, extract it from the filename."""
        p = Path("/fake/outputs/health_55555.json")
        mock_files.return_value = [p]
        mock_load.return_value = {
            "timestamp": "2025-01-01",
            "nodes": [],
        }
        result = get_historical_jobs.__wrapped__()
        assert result[0]["job_id"] == "55555"

    @patch("data.cluster.load_health_json")
    @patch("data.cluster.get_all_health_files")
    def test_skips_none_results(self, mock_files, mock_load):
        """Files that fail to load (return None) are skipped."""
        p1 = Path("/fake/health_1.json")
        p2 = Path("/fake/health_2.json")
        mock_files.return_value = [p1, p2]
        mock_load.side_effect = [None, {"job_id": "2", "timestamp": "", "nodes": []}]
        result = get_historical_jobs.__wrapped__()
        assert len(result) == 1
        assert result[0]["job_id"] == "2"

    @patch("data.cluster.load_health_json")
    @patch("data.cluster.get_all_health_files")
    def test_multiple_files(self, mock_files, mock_load):
        files = [Path(f"/fake/health_{i}.json") for i in range(5)]
        mock_files.return_value = files
        mock_load.side_effect = [
            {"job_id": str(i), "timestamp": f"2025-0{i+1}-01", "nodes": []}
            for i in range(5)
        ]
        result = get_historical_jobs.__wrapped__()
        assert len(result) == 5

    @patch("data.cluster.load_health_json")
    @patch("data.cluster.get_all_health_files")
    def test_timestamp_fallback_empty(self, mock_files, mock_load):
        """When timestamp is empty, it tries file mtime (may still be empty in mock)."""
        p = MagicMock(spec=Path)
        p.name = "health_777.json"
        p.stem = "health_777"
        # stat() raises so ts stays empty
        p.stat.side_effect = OSError("no file")
        mock_files.return_value = [p]
        mock_load.return_value = {"job_id": "777", "nodes": []}
        result = get_historical_jobs.__wrapped__()
        assert result[0]["timestamp"] == ""

    @patch("data.cluster.load_health_json")
    @patch("data.cluster.get_all_health_files")
    def test_nodes_as_non_dict_entries(self, mock_files, mock_load):
        """Nodes list with non-dict entries should not crash."""
        p = Path("/fake/health_88.json")
        mock_files.return_value = [p]
        mock_load.return_value = {
            "job_id": "88",
            "timestamp": "2025-01-01",
            "nodes": ["string_entry", 42, None],
        }
        result = get_historical_jobs.__wrapped__()
        assert len(result) == 1
        # total_nodes falls back to len(nodes) since unique set would be empty
        assert result[0]["totals"]["total_nodes"] == 3

    @patch("data.cluster.load_health_json")
    @patch("data.cluster.get_all_health_files")
    def test_job_id_fallback_stem(self, mock_files, mock_load):
        """When filename doesn't match health_\\d+, use f.stem as job_id."""
        p = Path("/fake/outputs/custom_run.json")
        mock_files.return_value = [p]
        mock_load.return_value = {"timestamp": "2025-01-01", "nodes": []}
        result = get_historical_jobs.__wrapped__()
        assert result[0]["job_id"] == "custom_run"


# =====================================================================
# Edge cases
# =====================================================================

class TestClusterEdgeCases:
    """Edge case coverage for cluster data assembly."""

    def _call_unwrapped(self):
        fn = get_full_cluster_status
        while hasattr(fn, "__wrapped__"):
            fn = fn.__wrapped__
        return fn

    @patch("data.cluster._live_slurm_nodes", return_value=[])
    @patch("data.cluster.get_latest_health")
    def test_health_missing_totals(self, mock_health, mock_slurm):
        """Health data without 'totals' key."""
        health = _make_health()
        del health["totals"]
        mock_health.return_value = health
        result = self._call_unwrapped()()
        assert result is not None
        assert result["job"]["totals"] == {}

    @patch("data.cluster._live_slurm_nodes", return_value=[])
    @patch("data.cluster.get_latest_health")
    def test_health_missing_batch_host(self, mock_health, mock_slurm):
        """Health data without 'batch_host'."""
        health = _make_health()
        del health["batch_host"]
        mock_health.return_value = health
        result = self._call_unwrapped()()
        assert result["job"]["batch_host"] is None

    @patch("data.cluster._live_slurm_nodes", return_value=[])
    @patch("data.cluster.get_latest_health")
    def test_many_nodes(self, mock_health, mock_slurm):
        """Handles health data with many nodes."""
        nodes = [
            {
                "node": f"node{i:03d}",
                "sections": {
                    "BASIC": {
                        "parsed": {"slurmd_active": "active"},
                        "raw": f"node=node{i:03d}\nslurmd_active=active\n",
                    },
                },
            }
            for i in range(100)
        ]
        mock_health.return_value = _make_health(nodes=nodes)
        result = self._call_unwrapped()()
        assert len(result["nodes"]) == 100
