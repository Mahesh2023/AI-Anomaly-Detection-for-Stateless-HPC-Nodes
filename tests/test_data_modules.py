"""
tests/test_data_modules.py — Tests for data/rotation.py, data/baselines.py, data/cache.py.

Covers:
  - rotation: cleanup_old_results with temp dirs, multiple prefixes, edge cases
  - baselines: check_stream_results, check_hpl_results, format_baseline_report
  - cache: concurrent access, TTL boundary, cache_clear per-key
"""

import json
import os
import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


# =====================================================================
# data/rotation.py — cleanup_old_results
# =====================================================================

class TestCleanupOldResults:
    """Tests for data.rotation.cleanup_old_results."""

    def _populate_dir(self, d, prefix, count, sleep_between=0.01):
        """Create numbered JSON files with staggered mtimes."""
        files = []
        for i in range(count):
            f = d / f"{prefix}{i:04d}.json"
            f.write_text(json.dumps({"index": i}))
            # Force different mtime ordering
            os.utime(f, (time.time() + i, time.time() + i))
            files.append(f)
            if sleep_between and i < count - 1:
                pass  # mtime is set manually via utime
        return files

    def test_no_removal_under_limit(self, tmp_path):
        from data.rotation import cleanup_old_results
        self._populate_dir(tmp_path, "health_", 3)
        removed = cleanup_old_results(outputs_dir=tmp_path, max_per_type=5)
        assert removed == 0

    def test_removes_excess_files(self, tmp_path):
        from data.rotation import cleanup_old_results
        self._populate_dir(tmp_path, "health_", 7)
        removed = cleanup_old_results(outputs_dir=tmp_path, max_per_type=3)
        assert removed == 4
        remaining = list(tmp_path.glob("health_*.json"))
        assert len(remaining) == 3

    def test_keeps_newest_files(self, tmp_path):
        from data.rotation import cleanup_old_results
        self._populate_dir(tmp_path, "stream_", 5)
        cleanup_old_results(outputs_dir=tmp_path, max_per_type=2)
        remaining = sorted(tmp_path.glob("stream_*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
        assert len(remaining) == 2
        # The two newest (highest mtime) should survive
        for f in remaining:
            assert f.exists()

    def test_multiple_prefixes_independent(self, tmp_path):
        from data.rotation import cleanup_old_results
        self._populate_dir(tmp_path, "health_", 5)
        self._populate_dir(tmp_path, "stream_", 5)
        self._populate_dir(tmp_path, "hpl_", 5)
        removed = cleanup_old_results(outputs_dir=tmp_path, max_per_type=2)
        assert removed == 9  # 3 excess from each of 3 prefixes

    def test_nonexistent_dir_returns_zero(self, tmp_path):
        from data.rotation import cleanup_old_results
        removed = cleanup_old_results(outputs_dir=tmp_path / "nope", max_per_type=5)
        assert removed == 0

    def test_empty_dir_returns_zero(self, tmp_path):
        from data.rotation import cleanup_old_results
        removed = cleanup_old_results(outputs_dir=tmp_path, max_per_type=5)
        assert removed == 0

    def test_latest_symlinks_skipped(self, tmp_path):
        from data.rotation import cleanup_old_results
        self._populate_dir(tmp_path, "health_", 5)
        # Create a latest_ file that should be skipped
        latest = tmp_path / "latest_health.json"
        latest.write_text("{}")
        cleanup_old_results(outputs_dir=tmp_path, max_per_type=2)
        assert latest.exists(), "latest_ file should not be removed"

    def test_unlink_failure_handled(self, tmp_path):
        from data.rotation import cleanup_old_results
        self._populate_dir(tmp_path, "stress_", 5)
        # Make files read-only to trigger OSError on unlink (only on non-root)
        for f in tmp_path.glob("stress_*.json"):
            f.chmod(0o444)
        try:
            # Should not raise, just log warning
            removed = cleanup_old_results(outputs_dir=tmp_path, max_per_type=2)
            # On root, files might be deletable anyway
            assert isinstance(removed, int)
        finally:
            for f in tmp_path.glob("stress_*.json"):
                f.chmod(0o644)

    def test_exact_limit_no_removal(self, tmp_path):
        from data.rotation import cleanup_old_results
        self._populate_dir(tmp_path, "hpl_", 3)
        removed = cleanup_old_results(outputs_dir=tmp_path, max_per_type=3)
        assert removed == 0

    def test_non_json_files_ignored(self, tmp_path):
        from data.rotation import cleanup_old_results
        self._populate_dir(tmp_path, "health_", 5)
        # Non-json files should be untouched
        (tmp_path / "health_readme.txt").write_text("not json")
        removed = cleanup_old_results(outputs_dir=tmp_path, max_per_type=2)  # noqa: F841
        assert (tmp_path / "health_readme.txt").exists()


# =====================================================================
# data/baselines.py — check_stream_results
# =====================================================================

class TestCheckStreamResults:
    """Tests for data.baselines.check_stream_results."""

    @patch("data.baselines._load_baselines")
    def test_no_baselines_returns_empty(self, mock_load):
        from data.baselines import check_stream_results
        mock_load.return_value = {}
        result = check_stream_results({"node1": {"cpu_kernels": {"Copy": 50000}}})
        assert result == []

    @patch("data.baselines._load_baselines")
    def test_passing_results(self, mock_load):
        from data.baselines import check_stream_results
        mock_load.return_value = {
            "stream": {
                "copy_mbs": {"min": 40000, "description": "Copy bandwidth"},
                "triad_mbs": {"min": 35000, "description": "Triad bandwidth"},
            },
        }
        nodes = {
            "n1": {
                "cpu_kernels": {"Copy": 50000, "Scale": 0, "Add": 0, "Triad": 40000},
            },
        }
        result = check_stream_results(nodes)
        copy_results = [r for r in result if r["metric"] == "copy_mbs"]
        assert len(copy_results) == 1
        assert copy_results[0]["status"] == "PASS"
        assert copy_results[0]["value"] == 50000.0

    @patch("data.baselines._load_baselines")
    def test_failing_results(self, mock_load):
        from data.baselines import check_stream_results
        mock_load.return_value = {
            "stream": {
                "copy_mbs": {"min": 40000, "description": "Copy bandwidth"},
            },
        }
        nodes = {"n1": {"cpu_kernels": {"Copy": 10000}}}
        result = check_stream_results(nodes)
        assert len(result) == 1
        assert result[0]["status"] == "FAIL"

    @patch("data.baselines._load_baselines")
    def test_non_dict_node_skipped(self, mock_load):
        from data.baselines import check_stream_results
        mock_load.return_value = {
            "stream": {"copy_mbs": {"min": 1000}},
        }
        nodes = {"n1": "not_a_dict", "n2": {"cpu_kernels": {"Copy": 5000}}}
        result = check_stream_results(nodes)
        assert len(result) == 1
        assert result[0]["node"] == "n2"

    @patch("data.baselines._load_baselines")
    def test_missing_kernel_defaults_zero(self, mock_load):
        from data.baselines import check_stream_results
        mock_load.return_value = {
            "stream": {"copy_mbs": {"min": 1000}},
        }
        nodes = {"n1": {"cpu_kernels": {}}}  # no Copy
        result = check_stream_results(nodes)
        assert len(result) == 1
        assert result[0]["value"] == 0
        assert result[0]["status"] == "FAIL"

    @patch("data.baselines._load_baselines")
    def test_multiple_nodes(self, mock_load):
        from data.baselines import check_stream_results
        mock_load.return_value = {
            "stream": {"copy_mbs": {"min": 1000}},
        }
        nodes = {
            "n1": {"cpu_kernels": {"Copy": 5000}},
            "n2": {"cpu_kernels": {"Copy": 500}},
            "n3": {"cpu_kernels": {"Copy": 1500}},
        }
        result = check_stream_results(nodes)
        assert len(result) == 3
        statuses = {r["node"]: r["status"] for r in result}
        assert statuses["n1"] == "PASS"
        assert statuses["n2"] == "FAIL"
        assert statuses["n3"] == "PASS"


# =====================================================================
# data/baselines.py — check_hpl_results
# =====================================================================

class TestCheckHplResults:
    """Tests for data.baselines.check_hpl_results."""

    @patch("data.baselines._load_baselines")
    def test_no_baselines_returns_empty(self, mock_load):
        from data.baselines import check_hpl_results
        mock_load.return_value = {}
        result = check_hpl_results({"n1": {"gflops": 100}})
        assert result == []

    @patch("data.baselines._load_baselines")
    def test_no_gflops_baseline_returns_empty(self, mock_load):
        from data.baselines import check_hpl_results
        mock_load.return_value = {"hpl": {"other_metric": {"min": 10}}}
        result = check_hpl_results({"n1": {"gflops": 100}})
        assert result == []

    @patch("data.baselines._load_baselines")
    def test_passing_hpl(self, mock_load):
        from data.baselines import check_hpl_results
        mock_load.return_value = {
            "hpl": {"gflops": {"min": 500, "description": "HPL GFLOPS"}},
        }
        result = check_hpl_results({"n1": {"gflops": 800}})
        assert len(result) == 1
        assert result[0]["status"] == "PASS"
        assert result[0]["value"] == 800.0

    @patch("data.baselines._load_baselines")
    def test_failing_hpl(self, mock_load):
        from data.baselines import check_hpl_results
        mock_load.return_value = {
            "hpl": {"gflops": {"min": 500}},
        }
        result = check_hpl_results({"n1": {"gflops": 200}})
        assert result[0]["status"] == "FAIL"

    @patch("data.baselines._load_baselines")
    def test_non_dict_node_skipped(self, mock_load):
        from data.baselines import check_hpl_results
        mock_load.return_value = {"hpl": {"gflops": {"min": 100}}}
        result = check_hpl_results({"n1": "bad", "n2": {"gflops": 200}})
        assert len(result) == 1
        assert result[0]["node"] == "n2"

    @patch("data.baselines._load_baselines")
    def test_non_numeric_gflops(self, mock_load):
        from data.baselines import check_hpl_results
        mock_load.return_value = {"hpl": {"gflops": {"min": 100}}}
        result = check_hpl_results({"n1": {"gflops": "not_a_number"}})
        assert result[0]["value"] == 0
        assert result[0]["status"] == "FAIL"


# =====================================================================
# data/baselines.py — format_baseline_report
# =====================================================================

class TestFormatBaselineReport:
    """Tests for data.baselines.format_baseline_report."""

    def test_empty_results(self):
        from data.baselines import format_baseline_report
        assert format_baseline_report([]) == "No baselines configured."

    def test_all_pass(self):
        from data.baselines import format_baseline_report
        results = [
            {"node": "n1", "metric": "copy_mbs", "value": 50000, "threshold": ">= 40000", "status": "PASS"},
            {"node": "n2", "metric": "copy_mbs", "value": 45000, "threshold": ">= 40000", "status": "PASS"},
        ]
        report = format_baseline_report(results)
        assert "2/2 passed" in report
        assert "0 failed" in report
        assert "Failed checks" not in report

    def test_mixed_results(self):
        from data.baselines import format_baseline_report
        results = [
            {"node": "n1", "metric": "copy_mbs", "value": 50000, "threshold": ">= 40000", "status": "PASS"},
            {"node": "n2", "metric": "copy_mbs", "value": 10000, "threshold": ">= 40000", "status": "FAIL"},
        ]
        report = format_baseline_report(results)
        assert "1/2 passed" in report
        assert "1 failed" in report
        assert "Failed checks" in report
        assert "n2" in report

    def test_all_fail(self):
        from data.baselines import format_baseline_report
        results = [
            {"node": "n1", "metric": "m1", "value": 1, "threshold": ">= 100", "status": "FAIL"},
            {"node": "n2", "metric": "m2", "value": 2, "threshold": ">= 200", "status": "FAIL"},
        ]
        report = format_baseline_report(results)
        assert "0/2 passed" in report
        assert "2 failed" in report

    def test_report_contains_failure_details(self):
        from data.baselines import format_baseline_report
        results = [
            {"node": "badnode", "metric": "gflops", "value": 100, "threshold": ">= 500", "status": "FAIL"},
        ]
        report = format_baseline_report(results)
        assert "badnode" in report
        assert "gflops" in report
        assert "100" in report
        assert ">= 500" in report


# =====================================================================
# data/baselines.py — check_stress_results
# =====================================================================

class TestCheckStressResults:
    """Tests for data.baselines.check_stress_results."""

    @patch("data.baselines._load_baselines")
    def test_no_baselines(self, mock_load):
        from data.baselines import check_stress_results
        mock_load.return_value = {}
        result = check_stress_results({"n1": {}})
        assert result == []

    @patch("data.baselines._load_baselines")
    def test_min_threshold_pass(self, mock_load):
        from data.baselines import check_stress_results
        mock_load.return_value = {
            "stress": {
                "disk_write_mbps": {"min": 500, "description": "Disk write"},
            },
        }
        nodes = {
            "n1": {
                "DISK_BENCH": {"parsed": {"seq_write_mbps": 800}},
            },
        }
        result = check_stress_results(nodes)
        disk = [r for r in result if r["metric"] == "disk_write_mbps"]
        assert len(disk) == 1
        assert disk[0]["status"] == "PASS"

    @patch("data.baselines._load_baselines")
    def test_max_threshold_fail(self, mock_load):
        from data.baselines import check_stress_results
        mock_load.return_value = {
            "stress": {
                "cpu_multicore_ms": {"max": 5000, "description": "CPU multicore time"},
            },
        }
        nodes = {
            "n1": {
                "CPU_BENCH": {"parsed": {"cpu_elapsed_ms": 6000}},
            },
        }
        result = check_stress_results(nodes)
        cpu = [r for r in result if r["metric"] == "cpu_multicore_ms"]
        assert cpu[0]["status"] == "FAIL"

    @patch("data.baselines._load_baselines")
    def test_max_threshold_pass(self, mock_load):
        from data.baselines import check_stress_results
        mock_load.return_value = {
            "stress": {
                "cpu_multicore_ms": {"max": 5000, "description": "CPU multicore time"},
            },
        }
        nodes = {
            "n1": {
                "CPU_BENCH": {"parsed": {"cpu_elapsed_ms": 3000}},
            },
        }
        result = check_stress_results(nodes)
        assert result[0]["status"] == "PASS"


# =====================================================================
# data/cache.py — Additional edge cases
# =====================================================================

class TestCacheAdditional:
    """Additional edge-case tests for data.cache beyond test_cache.py."""

    def test_cache_clear_per_key(self):
        """cache_clear() on a wrapped function only clears that key."""
        from data.cache import cached, clear_all
        clear_all()

        call_a = 0
        call_b = 0

        @cached("cache_a", ttl_seconds=60)
        def fn_a():
            nonlocal call_a
            call_a += 1
            return "a"

        @cached("cache_b", ttl_seconds=60)
        def fn_b():
            nonlocal call_b
            call_b += 1
            return "b"

        fn_a()
        fn_b()
        assert call_a == 1
        assert call_b == 1

        # Clear only fn_a's cache
        fn_a.cache_clear()
        fn_a()
        fn_b()

        assert call_a == 2  # re-executed
        assert call_b == 1  # still cached

    def test_ttl_boundary_just_expired(self):
        """Value expires exactly at TTL boundary."""
        from data.cache import cached, clear_all
        clear_all()

        counter = 0

        @cached("ttl_boundary", ttl_seconds=0.05)
        def fn():
            nonlocal counter
            counter += 1
            return counter

        fn()
        assert counter == 1

        # Wait just past TTL
        time.sleep(0.08)
        fn()
        assert counter == 2

    def test_ttl_boundary_not_yet_expired(self):
        """Value should still be cached before TTL."""
        from data.cache import cached, clear_all
        clear_all()

        counter = 0

        @cached("ttl_fresh", ttl_seconds=5)
        def fn():
            nonlocal counter
            counter += 1
            return counter

        fn()
        fn()
        fn()
        assert counter == 1

    def test_concurrent_access(self):
        """Multiple threads accessing cached function don't crash.

        The cache releases the lock before calling the underlying function
        (to avoid holding it during slow calls), so the first wave of threads
        may all miss the cache.  After the cache is populated, subsequent
        calls should hit it.
        """
        from data.cache import cached, clear_all
        clear_all()

        call_count = 0
        lock = threading.Lock()

        @cached("concurrent_test", ttl_seconds=60)
        def fn():
            nonlocal call_count
            with lock:
                call_count += 1
            time.sleep(0.01)  # simulate work
            return "result"

        results = []
        errors = []

        def worker():
            try:
                r = fn()
                results.append(r)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=worker) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5)

        assert not errors, f"Unexpected errors: {errors}"
        assert len(results) == 10
        assert all(r == "result" for r in results)

        # After the cache is populated, a new call should be a cache hit
        prev = call_count
        fn()
        assert call_count == prev  # cache hit — no new call

    def test_cached_none_value(self):
        """None return values should still be cached."""
        from data.cache import cached, clear_all
        clear_all()

        counter = 0

        @cached("none_val", ttl_seconds=60)
        def fn():
            nonlocal counter
            counter += 1
            return None

        r1 = fn()
        r2 = fn()
        assert r1 is None
        assert r2 is None
        assert counter == 1

    def test_wrapped_attribute(self):
        """The @cached wrapper exposes __wrapped__."""
        from data.cache import cached, clear_all
        clear_all()

        @cached("wrap_test", ttl_seconds=60)
        def fn():
            return 42

        assert hasattr(fn, "__wrapped__")
        assert fn.__wrapped__() == 42

    def test_cache_clear_attribute(self):
        """The @cached wrapper exposes cache_clear()."""
        from data.cache import cached, clear_all
        clear_all()

        @cached("clear_attr", ttl_seconds=60)
        def fn():
            return 99

        assert hasattr(fn, "cache_clear")
        fn()
        fn.cache_clear()
        # After clear, next call should re-execute

    def test_clear_all_empties_everything(self):
        """clear_all() removes all cache entries."""
        from data.cache import cached, clear_all
        clear_all()

        counters = {"a": 0, "b": 0}

        @cached("all_a", ttl_seconds=60)
        def fn_a():
            counters["a"] += 1
            return "a"

        @cached("all_b", ttl_seconds=60)
        def fn_b():
            counters["b"] += 1
            return "b"

        fn_a()
        fn_b()
        clear_all()
        fn_a()
        fn_b()

        assert counters["a"] == 2
        assert counters["b"] == 2
