"""
tests/test_performance.py — Performance and optimization tests.

Covers:
  - The ``@timed`` decorator from utils.timing
  - Lazy-import sanity (callback modules still load without error)
  - Cluster status assembly completes within a reasonable time budget
"""

import logging
import sys
import time
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


# =====================================================================
# @timed decorator
# =====================================================================

class TestTimedDecorator:
    """Verify that the ``@timed`` decorator works correctly."""

    def test_timed_returns_result(self):
        """Decorated function should still return its normal value."""
        from utils.timing import timed

        @timed
        def add(a, b):
            return a + b

        assert add(2, 3) == 5

    def test_timed_logs_debug(self, caplog):
        """Decorator should emit a DEBUG-level log with function name and elapsed time."""
        from utils.timing import timed

        @timed
        def slow():
            time.sleep(0.05)
            return "done"

        with caplog.at_level(logging.DEBUG):
            result = slow()

        assert result == "done"
        assert any("slow" in rec.message and "completed in" in rec.message
                    for rec in caplog.records)

    def test_timed_preserves_metadata(self):
        """Decorated function should preserve __name__ and __doc__."""
        from utils.timing import timed

        @timed
        def my_func():
            """Docstring."""
            pass

        assert my_func.__name__ == "my_func"
        assert my_func.__doc__ == "Docstring."


# =====================================================================
# Lazy imports — callback modules still load
# =====================================================================

class TestLazyImports:
    """Ensure callback modules load successfully after lazy-import refactor."""

    def test_overview_module_loads(self):
        """callbacks.overview should be importable without pandas at top level."""
        import callbacks.overview as mod
        assert hasattr(mod, "update_all")

    def test_comparison_module_loads(self):
        """callbacks.comparison should be importable without pandas at top level."""
        import callbacks.comparison as mod
        assert hasattr(mod, "run_comparison")

    def test_stress_test_module_loads(self):
        """callbacks.stress_test should be importable without pandas at top level."""
        import callbacks.stress_test as mod
        assert hasattr(mod, "confirm_and_submit_stress_test")

    def test_benchmarking_module_loads(self):
        """callbacks.benchmarking should be importable."""
        import callbacks.benchmarking as mod
        assert hasattr(mod, "start_stream")


# =====================================================================
# Cluster status assembly performance
# =====================================================================

class TestClusterAssemblyPerformance:
    """Verify that cluster status assembly runs within time budget."""

    @pytest.fixture(autouse=True)
    def _clear_cache(self):
        from data.cache import clear_all
        clear_all()
        yield
        clear_all()

    def test_assembly_under_1s(self, sample_health_json):
        """get_full_cluster_status with mock data should complete in < 1s."""
        from data.cluster import get_full_cluster_status

        with patch("data.cluster.get_latest_health", return_value=sample_health_json), \
             patch("data.cluster._live_slurm_nodes", return_value=[]):
            start = time.monotonic()
            result = get_full_cluster_status()
            elapsed = time.monotonic() - start

        assert result is not None
        assert elapsed < 1.0, f"Cluster assembly took {elapsed:.3f}s (budget: 1.0s)"
        assert len(result["nodes"]) == 2

    def test_assembly_with_many_nodes(self):
        """Assembly should handle 50+ nodes within time budget."""
        from data.cluster import get_full_cluster_status

        # Build synthetic health data with 50 nodes
        nodes_list = []
        for i in range(50):
            name = f"node{i:03d}"
            nodes_list.append({
                "node": name,
                "sections": {
                    "BASIC": {
                        "parsed": {
                            "node": name,
                            "timestamp": "2025-01-15 10:30:00",
                            "kernel": "5.15.0-91-generic",
                            "os": "Ubuntu 22.04",
                            "uptime": "up 3 days",
                            "loadavg": "2.15 1.98 1.75",
                            "slurmd_active": "active",
                        },
                        "raw": f"node={name}\nslurmd_active=active\n",
                    },
                },
            })

        health_data = {
            "job_id": "99999",
            "batch_host": "node000",
            "timestamp": "2025-01-15 10:30:00",
            "totals": {"total_nodes": 50},
            "nodes": nodes_list,
        }

        with patch("data.cluster.get_latest_health", return_value=health_data), \
             patch("data.cluster._live_slurm_nodes", return_value=[]):
            start = time.monotonic()
            result = get_full_cluster_status()
            elapsed = time.monotonic() - start

        assert result is not None
        assert len(result["nodes"]) == 50
        assert elapsed < 1.0, f"50-node assembly took {elapsed:.3f}s (budget: 1.0s)"
