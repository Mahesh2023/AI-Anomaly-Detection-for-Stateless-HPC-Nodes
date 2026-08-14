"""
tests/test_integration.py — Integration tests with mocked subprocess.

Covers: run_local, run_ssh (with mocked subprocess.run), parse_job_id
edge cases, save_result_json, data/baselines check_stress_results,
format_baseline_report, and data/cluster assembly.
"""

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


# =====================================================================
# run_local
# =====================================================================

class TestRunLocal:
    """Tests for benchmarks._slurm.run_local with mocked subprocess."""

    def test_successful_command(self):
        from benchmarks._slurm import run_local
        with patch("benchmarks._slurm.subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="output", stderr="")
            rc, out, err = run_local(["echo", "hello"])
            assert rc == 0
            assert out == "output"
            assert err == ""

    def test_failed_command(self):
        from benchmarks._slurm import run_local
        with patch("benchmarks._slurm.subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=1, stdout="", stderr="error msg")
            rc, out, err = run_local(["false"])
            assert rc == 1
            assert "error" in err

    def test_timeout(self):
        from benchmarks._slurm import run_local
        with patch("benchmarks._slurm.subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired(cmd="test", timeout=5)
            rc, out, err = run_local(["sleep", "999"], timeout=5)
            assert rc == -1
            assert "timed out" in err.lower()

    def test_string_command(self):
        """run_local should accept string commands (split via shlex)."""
        from benchmarks._slurm import run_local
        with patch("benchmarks._slurm.subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="ok", stderr="")
            rc, out, err = run_local("echo hello world")
            assert rc == 0
            assert out == "ok"
            # Verify shlex.split was used (list, not string)
            call_args = mock_run.call_args[0][0]
            assert isinstance(call_args, list)

    def test_captures_both_streams(self):
        """Both stdout and stderr should be returned."""
        from benchmarks._slurm import run_local
        with patch("benchmarks._slurm.subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(
                returncode=0,
                stdout="standard output",
                stderr="warning: something"
            )
            rc, out, err = run_local(["cmd"])
            assert "standard output" in out
            assert "warning" in err


# =====================================================================
# run_ssh
# =====================================================================

class TestRunSsh:
    """Tests for benchmarks._slurm.run_ssh with mocked subprocess."""

    def test_successful_ssh(self):
        from benchmarks._slurm import run_ssh
        with patch("benchmarks._slurm.subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="remote output", stderr="")
            rc, out, err = run_ssh("hostname")
            assert rc == 0
            assert out == "remote output"

    def test_ssh_failure(self):
        from benchmarks._slurm import run_ssh
        with patch("benchmarks._slurm.subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=255, stdout="", stderr="Connection refused")
            rc, out, err = run_ssh("hostname")
            assert rc == 255

    def test_ssh_retry_on_failure(self):
        """run_ssh should retry on non-zero return codes."""
        from benchmarks._slurm import run_ssh
        with patch("benchmarks._slurm.subprocess.run") as mock_run, \
             patch("benchmarks._slurm.time.sleep"):
            # First call fails, second succeeds
            mock_run.side_effect = [
                MagicMock(returncode=1, stdout="", stderr="Network error"),
                MagicMock(returncode=0, stdout="success", stderr=""),
            ]
            rc, out, err = run_ssh("hostname", retries=1)
            assert rc == 0
            assert out == "success"
            assert mock_run.call_count == 2

    def test_ssh_timeout(self):
        """run_ssh should handle TimeoutExpired."""
        from benchmarks._slurm import run_ssh
        with patch("benchmarks._slurm.subprocess.run") as mock_run, \
             patch("benchmarks._slurm.time.sleep"):
            mock_run.side_effect = subprocess.TimeoutExpired(cmd="ssh", timeout=60)
            rc, out, err = run_ssh("hostname", retries=0)
            assert rc == -1
            assert "timed out" in err.lower()

    def test_ssh_custom_host(self):
        """run_ssh should pass the custom host to the ssh command."""
        from benchmarks._slurm import run_ssh
        with patch("benchmarks._slurm.subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="ok", stderr="")
            run_ssh("hostname", host="user@custom-host")
            call_args = mock_run.call_args[0][0]
            assert "user@custom-host" in call_args

    def test_ssh_exhausts_retries(self):
        """run_ssh should return last error after all retries exhausted."""
        from benchmarks._slurm import run_ssh
        with patch("benchmarks._slurm.subprocess.run") as mock_run, \
             patch("benchmarks._slurm.time.sleep"):
            mock_run.return_value = MagicMock(
                returncode=1, stdout="", stderr="persistent error"
            )
            rc, out, err = run_ssh("hostname", retries=2)
            # After all retries, returns last result
            assert rc == 1
            assert mock_run.call_count == 3  # initial + 2 retries


# =====================================================================
# parse_job_id edge cases
# =====================================================================

class TestParseJobIdEdgeCases:
    """Additional edge case tests for parse_job_id."""

    def test_whitespace_around(self):
        from benchmarks._slurm import parse_job_id
        assert parse_job_id("  Submitted batch job 12345  \n") == "12345"

    def test_multiple_jobs(self):
        """Only the first job ID should be returned."""
        from benchmarks._slurm import parse_job_id
        result = parse_job_id("Submitted batch job 111\nSubmitted batch job 222\n")
        assert result == "111"

    def test_tabs_in_output(self):
        """Should handle tabs in the output."""
        from benchmarks._slurm import parse_job_id
        assert parse_job_id("\tSubmitted batch job 99999\t\n") == "99999"


# =====================================================================
# save_result_json
# =====================================================================

class TestSaveResultJson:
    """Test the save_result_json helper."""

    def test_saves_and_creates_latest(self, tmp_path):
        """save_result_json should write JSON and copy to latest."""
        from benchmarks._slurm import save_result_json

        data = {"nodes": {"n1": {"score": 100}}, "job_id": "999"}

        # Mock the settings.OUTPUTS_DIR import inside save_result_json
        with patch.dict("sys.modules", {"settings": MagicMock(OUTPUTS_DIR=tmp_path)}):
            filepath = save_result_json("test", "999", data, outputs_dir=tmp_path)

        assert filepath.exists()
        assert filepath.name == "test_999.json"
        assert (tmp_path / "latest_test.json").exists()

        loaded = json.loads(filepath.read_text())
        assert loaded["job_id"] == "999"
        assert loaded["nodes"]["n1"]["score"] == 100

    def test_latest_matches_file(self, tmp_path):
        """latest_<type>.json should have same content as the timestamped file."""
        from benchmarks._slurm import save_result_json

        data = {"result": "ok", "job_id": "42"}
        with patch.dict("sys.modules", {"settings": MagicMock(OUTPUTS_DIR=tmp_path)}):
            filepath = save_result_json("bench", "42", data, outputs_dir=tmp_path)

        latest = tmp_path / "latest_bench.json"
        assert json.loads(latest.read_text()) == json.loads(filepath.read_text())

    def test_creates_output_dir(self, tmp_path):
        """Should create the outputs directory if it doesn't exist."""
        from benchmarks._slurm import save_result_json

        new_dir = tmp_path / "new_outputs"
        data = {"test": True}
        with patch.dict("sys.modules", {"settings": MagicMock(OUTPUTS_DIR=new_dir)}):
            filepath = save_result_json("x", "1", data, outputs_dir=new_dir)

        assert new_dir.exists()
        assert filepath.exists()


# =====================================================================
# Baseline checker
# =====================================================================

class TestBaselineChecker:
    """Test the baseline validation system."""

    def test_check_returns_list(self):
        from data.baselines import check_stress_results
        result = check_stress_results({})
        assert isinstance(result, list)

    def test_check_with_no_baselines(self):
        """When no baselines loaded, should return empty list."""
        from data.baselines import check_stress_results
        with patch("data.baselines._load_baselines", return_value={}):
            result = check_stress_results({"n1": {"CPU_BENCH": {"parsed": {}}}})
            assert result == []

    def test_check_with_baselines(self):
        """With baselines configured, should return check results."""
        from data.baselines import check_stress_results
        baselines = {
            "stress": {
                "cpu_multicore_ms": {"max": 5000, "description": "Multi-core benchmark"},
                "disk_write_mbps": {"min": 1000, "description": "Disk write speed"},
            }
        }
        nodes_data = {
            "node1": {
                "CPU_BENCH": {"parsed": {"cpu_elapsed_ms": 4200}},
                "DISK_BENCH": {"parsed": {"seq_write_mbps": 1200}},
                "MEM_BENCH": {"parsed": {}},
            }
        }
        with patch("data.baselines._load_baselines", return_value=baselines):
            results = check_stress_results(nodes_data)
            assert isinstance(results, list)
            assert len(results) == 2
            # cpu_multicore_ms: 4200 <= 5000 → PASS
            cpu_result = next(r for r in results if r["metric"] == "cpu_multicore_ms")
            assert cpu_result["status"] == "PASS"
            # disk_write_mbps: 1200 >= 1000 → PASS
            disk_result = next(r for r in results if r["metric"] == "disk_write_mbps")
            assert disk_result["status"] == "PASS"

    def test_check_failing_baseline(self):
        """Should detect failing metrics."""
        from data.baselines import check_stress_results
        baselines = {
            "stress": {
                "disk_write_mbps": {"min": 2000, "description": "Disk write speed"},
            }
        }
        nodes_data = {
            "slow_node": {
                "CPU_BENCH": {"parsed": {}},
                "DISK_BENCH": {"parsed": {"seq_write_mbps": 500}},
                "MEM_BENCH": {"parsed": {}},
            }
        }
        with patch("data.baselines._load_baselines", return_value=baselines):
            results = check_stress_results(nodes_data)
            assert len(results) == 1
            assert results[0]["status"] == "FAIL"
            assert results[0]["value"] == 500.0


class TestFormatBaselineReport:
    """Test the baseline report formatter."""

    def test_format_empty(self):
        from data.baselines import format_baseline_report
        report = format_baseline_report([])
        assert "No baselines" in report

    def test_format_all_pass(self):
        from data.baselines import format_baseline_report
        results = [
            {"node": "n1", "metric": "test", "value": 100,
             "threshold": ">= 50", "status": "PASS", "description": "test metric"},
        ]
        report = format_baseline_report(results)
        assert "1/1 passed" in report
        assert "0 failed" in report

    def test_format_with_failures(self):
        from data.baselines import format_baseline_report
        results = [
            {"node": "n1", "metric": "cpu_ms", "value": 10,
             "threshold": ">= 20", "status": "FAIL", "description": "cpu"},
            {"node": "n2", "metric": "disk_mbps", "value": 2000,
             "threshold": ">= 1000", "status": "PASS", "description": "disk"},
        ]
        report = format_baseline_report(results)
        assert "1 failed" in report
        assert "1/2 passed" in report
        assert "Failed checks:" in report
        assert "n1" in report
        assert "cpu_ms" in report


# =====================================================================
# data/cluster.py — cluster status assembly
# =====================================================================

class TestGetFullClusterStatus:
    """Tests for data/cluster.get_full_cluster_status with mocked dependencies."""

    @pytest.fixture(autouse=True)
    def _clear_cache(self):
        """Clear the data cache before each test to avoid stale cached results."""
        from data.cache import clear_all
        clear_all()
        yield
        clear_all()

    def test_returns_none_when_no_data(self):
        """Should return None when there's no health data and no live nodes."""
        from data.cluster import get_full_cluster_status
        with patch("data.cluster.get_latest_health", return_value=None), \
             patch("data.cluster._live_slurm_nodes", return_value=[]):
            result = get_full_cluster_status()
            assert result is None

    def test_returns_health_data(self, sample_health_json):
        """Should return assembled cluster status from health data."""
        from data.cluster import get_full_cluster_status
        with patch("data.cluster.get_latest_health", return_value=sample_health_json), \
             patch("data.cluster._live_slurm_nodes", return_value=[]):
            result = get_full_cluster_status()
            assert result is not None
            assert "job" in result
            assert "nodes" in result
            assert result["job"]["job_id"] == "12345"

    def test_includes_all_health_nodes(self, sample_health_json):
        """All nodes from health data should appear."""
        from data.cluster import get_full_cluster_status
        with patch("data.cluster.get_latest_health", return_value=sample_health_json), \
             patch("data.cluster._live_slurm_nodes", return_value=[]):
            result = get_full_cluster_status()
            nodes = result["nodes"]
            assert "lmslurmnode001" in nodes
            assert "lmslurmnode002" in nodes

    def test_node_info_has_all_sections(self, sample_health_json):
        """Each assembled node should have all extracted info sections."""
        from data.cluster import get_full_cluster_status
        with patch("data.cluster.get_latest_health", return_value=sample_health_json), \
             patch("data.cluster._live_slurm_nodes", return_value=[]):
            result = get_full_cluster_status()
            node = result["nodes"]["lmslurmnode001"]
            assert "basic" in node
            assert "cpu" in node
            assert "memory" in node
            assert "network" in node
            assert "storage" in node
            assert "time_sync" in node
            assert "dmesg_errors" in node
            assert "flags" in node
            assert "state" in node

    def test_flagged_node_has_warn_state(self, sample_health_json):
        """Nodes with flags should have state='WARN'."""
        from data.cluster import get_full_cluster_status
        with patch("data.cluster.get_latest_health", return_value=sample_health_json), \
             patch("data.cluster._live_slurm_nodes", return_value=[]):
            result = get_full_cluster_status()
            node002 = result["nodes"]["lmslurmnode002"]
            assert node002["state"] == "WARN"
            assert len(node002["flags"]) > 0

    def test_clean_node_has_ok_state(self, sample_health_json):
        """Nodes without flags should have state='OK'."""
        from data.cluster import get_full_cluster_status
        with patch("data.cluster.get_latest_health", return_value=sample_health_json), \
             patch("data.cluster._live_slurm_nodes", return_value=[]):
            result = get_full_cluster_status()
            node001 = result["nodes"]["lmslurmnode001"]
            assert node001["state"] == "OK"

    def test_live_nodes_add_stubs(self, sample_health_json):
        """New nodes in SLURM but not in health data get stub entries."""
        from data.cluster import get_full_cluster_status
        live = ["lmslurmnode001", "lmslurmnode002", "lmslurmnode003"]
        with patch("data.cluster.get_latest_health", return_value=sample_health_json), \
             patch("data.cluster._live_slurm_nodes", return_value=live):
            result = get_full_cluster_status()
            assert "lmslurmnode003" in result["nodes"]
            stub = result["nodes"]["lmslurmnode003"]
            assert stub.get("_no_health_data") is True

    def test_live_nodes_remove_phantom(self, sample_health_json):
        """Nodes in health but not in live SLURM topology should be removed."""
        from data.cluster import get_full_cluster_status
        live = ["lmslurmnode001"]  # node002 is not in live list
        with patch("data.cluster.get_latest_health", return_value=sample_health_json), \
             patch("data.cluster._live_slurm_nodes", return_value=live):
            result = get_full_cluster_status()
            assert "lmslurmnode001" in result["nodes"]
            assert "lmslurmnode002" not in result["nodes"]


class TestGetHistoricalJobs:
    """Tests for data/cluster.get_historical_jobs."""

    def test_returns_list(self, tmp_outputs_dir):
        """Should return a list of job summaries."""
        from data.cluster import get_historical_jobs
        with patch("data.health.OUTPUTS_DIR", tmp_outputs_dir):
            jobs = get_historical_jobs()
            assert isinstance(jobs, list)
            assert len(jobs) == 2  # health_10001.json and health_10002.json

    def test_job_summaries_have_fields(self, tmp_outputs_dir):
        """Each job summary should have required fields."""
        from data.cluster import get_historical_jobs
        with patch("data.health.OUTPUTS_DIR", tmp_outputs_dir):
            jobs = get_historical_jobs()
            for job in jobs:
                assert "job_id" in job
                assert "timestamp" in job
                assert "totals" in job
                assert "file" in job

    def test_empty_dir_returns_empty(self, tmp_path):
        """Empty outputs dir should return empty list."""
        empty = tmp_path / "empty"
        empty.mkdir()
        from data.cluster import get_historical_jobs
        with patch("data.health.OUTPUTS_DIR", empty):
            assert get_historical_jobs() == []


# =====================================================================
# data/cluster._stub_node
# =====================================================================

class TestStubNode:
    """Tests for the _stub_node helper."""

    def test_stub_structure(self):
        from data.cluster import _stub_node
        stub = _stub_node("testnode")
        assert stub["basic"]["node"] == "testnode"
        assert stub["basic"]["slurmd_active"] == "unknown"
        assert stub["flags"] == []
        assert stub["state"] == "OK"
        assert stub["_no_health_data"] is True

    def test_stub_has_all_sections(self):
        from data.cluster import _stub_node
        stub = _stub_node("n1")
        for key in ("basic", "cpu", "memory", "network", "storage",
                     "time_sync", "dmesg_errors", "flags"):
            assert key in stub


# =====================================================================
# scp_from_node
# =====================================================================

class TestScpFromNode:
    """Tests for benchmarks._slurm.scp_from_node with mocked subprocess."""

    def test_successful_scp(self, tmp_path):
        from benchmarks._slurm import scp_from_node
        target = tmp_path / "subdir" / "file.txt"
        with patch("benchmarks._slurm.run_local") as mock_local:
            mock_local.return_value = (0, "", "")
            scp_from_node("node01", "/remote/file.txt", target)
            assert target.parent.exists()

    def test_scp_failure_raises(self, tmp_path):
        from benchmarks._slurm import scp_from_node
        target = tmp_path / "file.txt"
        with patch("benchmarks._slurm.run_local") as mock_local:
            mock_local.return_value = (1, "", "Permission denied")
            with pytest.raises(RuntimeError, match="SCP failed"):
                scp_from_node("node01", "/remote/file.txt", target)
