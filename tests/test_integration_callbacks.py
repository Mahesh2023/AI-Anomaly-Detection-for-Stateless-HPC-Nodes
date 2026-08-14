"""
tests/test_integration_callbacks.py — Callback chain integration tests.

Tests that callback helper functions compose correctly across the
overview, comparison, history, and node_compare modules.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

import plotly.graph_objs as go
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


# ─────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _clear_caches():
    """Clear data caches before and after each test."""
    from data.cache import clear_all
    clear_all()
    yield
    clear_all()


def _make_cluster_data(n_nodes: int = 3, warn_node: bool = False) -> dict[str, Any]:
    """Build a cluster status dict suitable for overview helpers."""
    nodes = {}
    for i in range(1, n_nodes + 1):
        name = f"node{i:03d}"
        is_warn = warn_node and i == n_nodes
        nodes[name] = {
            "basic": {
                "node": name,
                "timestamp": "2025-06-01 12:00:00",
                "kernel": "5.15.0-91-generic",
                "os": "Ubuntu 22.04.3 LTS",
                "uptime": "up 5 days",
                "loadavg": "80.0 75.0 70.0" if is_warn else "2.0 1.5 1.0",
                "slurmd_active": "inactive" if is_warn else "active",
            },
            "cpu": {"cpus": "64", "model": "AMD EPYC", "sockets": "2",
                    "cores_per_socket": "16", "threads_per_core": "2"},
            "memory": {"total_gb": 251.5, "free_gb": 200.0, "available_gb": 230.0,
                       "total": "252G"},
            "network": {"interfaces": [], "infiniband": {"present": True}},
            "storage": {"filesystems": [], "block_devices": []},
            "time_sync": {},
            "dmesg_errors": ["2025-06-01 some dmesg error"] if is_warn else [],
            "flags": ["slurmd!=active", "gpu_error"] if is_warn else [],
            "state": "WARN" if is_warn else "OK",
        }
    return {
        "job": {
            "job_id": "99999",
            "batch_host": "node001",
            "timestamp": "2025-06-01 12:00:00",
            "totals": {"total_nodes": n_nodes, "ok": n_nodes - (1 if warn_node else 0),
                       "warn": 1 if warn_node else 0, "partition": "compute"},
        },
        "nodes": nodes,
    }


# ═══════════════════════════════════════════════════════════════════
# 1) Overview helpers chain: _build_stat_cards → _build_charts → _build_event_log
# ═══════════════════════════════════════════════════════════════════

class TestOverviewHelperChain:
    """Test the overview callback helper chain end-to-end."""

    def test_stat_cards_to_info_panels_chain(self):
        """_build_stat_cards → _build_info_panels produces valid components."""
        from callbacks.overview import _build_info_panels, _build_stat_cards

        cluster = _make_cluster_data(3)
        nodes = cluster["nodes"]
        job = cluster["job"]
        node_names = sorted(nodes.keys())

        cards, ok_count, warn_count, all_flags = _build_stat_cards(nodes, node_names)
        assert len(cards) == 6
        assert ok_count == 3
        assert warn_count == 0

        with patch("callbacks.overview.get_historical_jobs", return_value=[]):
            job_body, pie_fig, history_body = _build_info_panels(job, ok_count, warn_count)

        assert job_body is not None
        assert isinstance(pie_fig, go.Figure)
        # Pie chart should have OK and WARN data
        assert len(pie_fig.data) == 1
        assert pie_fig.data[0].values is not None

    def test_stat_cards_to_charts_chain(self):
        """_build_stat_cards → _build_charts produces valid figures."""
        from callbacks.overview import _build_charts, _build_stat_cards

        cluster = _make_cluster_data(2)
        nodes = cluster["nodes"]
        node_names = sorted(nodes.keys())
        ts_store = {"timestamps": [], "cpu": {}, "mem": {}, "load": {}}

        _build_stat_cards(nodes, node_names)
        util_fig, mem_fig, la_fig, ts_store_out = _build_charts(
            nodes, node_names, ts_store, "12:00:00", False
        )

        assert isinstance(util_fig, go.Figure)
        assert isinstance(mem_fig, go.Figure)
        assert isinstance(la_fig, go.Figure)
        assert "timestamps" in ts_store_out
        assert len(ts_store_out["timestamps"]) == 1

    def test_full_overview_chain_with_warn_node(self):
        """Full chain: stat_cards → charts → event_log with a WARN node."""
        from callbacks.overview import _build_charts, _build_event_log, _build_stat_cards

        cluster = _make_cluster_data(3, warn_node=True)
        nodes = cluster["nodes"]
        node_names = sorted(nodes.keys())
        ts_store = {"timestamps": [], "cpu": {}, "mem": {}, "load": {}}

        cards, ok_count, warn_count, all_flags = _build_stat_cards(nodes, node_names)
        assert warn_count == 1
        assert len(all_flags) > 0

        util_fig, mem_fig, la_fig, ts_store = _build_charts(
            nodes, node_names, ts_store, "12:00:00", False
        )
        assert isinstance(util_fig, go.Figure)

        event_panel, event_log, issues = _build_event_log(
            nodes, node_names, [], False
        )
        assert event_panel is not None
        # issues_found should list the WARN node's flags
        assert len(issues) > 0

    def test_charts_accumulate_time_series(self):
        """Calling _build_charts multiple times should accumulate time-series."""
        from callbacks.overview import _build_charts

        cluster = _make_cluster_data(2)
        nodes = cluster["nodes"]
        node_names = sorted(nodes.keys())
        ts_store = {"timestamps": [], "cpu": {}, "mem": {}, "load": {}}

        for t in ["12:00:00", "12:00:10", "12:00:20"]:
            _, _, _, ts_store = _build_charts(nodes, node_names, ts_store, t, False)

        assert len(ts_store["timestamps"]) == 3
        for key in ["cpu", "mem", "load"]:
            for node_vals in ts_store[key].values():
                assert len(node_vals) == 3

    def test_event_log_trims_to_max_30(self):
        """Event log should keep at most 30 entries."""
        from callbacks.overview import _build_event_log

        cluster = _make_cluster_data(1)
        nodes = cluster["nodes"]
        node_names = sorted(nodes.keys())
        # Start with 35 existing events
        existing = [{"ts": f"12:00:{i:02d}", "level": "INFO", "msg": f"event-{i}"}
                    for i in range(35)]

        _, trimmed_log, _ = _build_event_log(nodes, node_names, existing, False)
        assert len(trimmed_log) <= 30

    def test_node_details_builds_table_and_grid(self):
        """_build_node_details should produce summary table, grid, and health panel."""
        from callbacks.overview import _build_node_details

        cluster = _make_cluster_data(2, warn_node=True)
        nodes = cluster["nodes"]
        node_names = sorted(nodes.keys())

        summary_table, node_status, health_checks = _build_node_details(nodes, node_names)
        assert summary_table is not None
        assert node_status is not None
        assert health_checks is not None


# ═══════════════════════════════════════════════════════════════════
# 2) Comparison helpers chain: _load_run → _extract_metrics → _compute_deltas
# ═══════════════════════════════════════════════════════════════════

class TestComparisonHelperChain:
    """Test the comparison callback helper chain end-to-end."""

    def _make_stress_run(self, job_id: str, cpu_ms: float = 4200) -> dict[str, Any]:
        return {
            "job_id": job_id,
            "timestamp": "2025-06-01 12:00:00",
            "node_count": 2,
            "nodes": {
                "node001": {
                    "CPU_BENCH": {"parsed": {"cpu_elapsed_ms": cpu_ms, "single_core_ms": 850}},
                    "DISK_BENCH": {"parsed": {"seq_write_mbps": 1200, "seq_read_mbps": 2400,
                                              "random_4k_iops": 85000}},
                    "MEM_BENCH": {"parsed": {"mem_512mb_throughput_ms": 320}},
                },
                "node002": {
                    "CPU_BENCH": {"parsed": {"cpu_elapsed_ms": cpu_ms + 500, "single_core_ms": 900}},
                    "DISK_BENCH": {"parsed": {"seq_write_mbps": 1100, "seq_read_mbps": 2200,
                                              "random_4k_iops": 78000}},
                    "MEM_BENCH": {"parsed": {"mem_512mb_throughput_ms": 350}},
                },
            },
        }

    def test_extract_metrics_stress(self):
        """_extract_metrics('stress') should return per-node metric dicts."""
        from callbacks.comparison import _extract_metrics

        data = self._make_stress_run("1001")
        metrics = _extract_metrics(data, "stress")
        assert "node001" in metrics
        assert "node002" in metrics
        assert "CPU Multi-core (ms)" in metrics["node001"]
        assert metrics["node001"]["CPU Multi-core (ms)"] == 4200.0

    def test_extract_metrics_to_compute_deltas(self):
        """_extract_metrics → _compute_deltas should produce delta rows."""
        from callbacks.comparison import _compute_deltas, _extract_metrics

        run_a = self._make_stress_run("1001", cpu_ms=4200)
        run_b = self._make_stress_run("1002", cpu_ms=3800)

        metrics_a = _extract_metrics(run_a, "stress")
        metrics_b = _extract_metrics(run_b, "stress")
        deltas = _compute_deltas(metrics_a, metrics_b)

        assert len(deltas) > 0
        # Each delta should have required keys
        for d in deltas:
            assert "Node" in d
            assert "Metric" in d
            assert "Run A" in d
            assert "Run B" in d
            assert "Delta" in d
            assert "% Change" in d

    def test_compute_deltas_detects_improvement(self):
        """Lower CPU ms in run B should show negative delta (improvement for latency)."""
        from callbacks.comparison import _compute_deltas, _extract_metrics

        run_a = self._make_stress_run("1001", cpu_ms=5000)
        run_b = self._make_stress_run("1002", cpu_ms=4000)

        metrics_a = _extract_metrics(run_a, "stress")
        metrics_b = _extract_metrics(run_b, "stress")
        deltas = _compute_deltas(metrics_a, metrics_b)

        cpu_deltas = [d for d in deltas if d["Metric"] == "CPU Multi-core (ms)" and d["Node"] == "node001"]
        assert len(cpu_deltas) == 1
        assert cpu_deltas[0]["Delta"] == -1000.0
        assert cpu_deltas[0]["% Change"] == -20.0

    def test_load_run_with_path_traversal_blocked(self, tmp_path):
        """_load_run should block path traversal attempts."""
        from callbacks.comparison import _load_run

        # Create a file outside the safe directory
        outside = tmp_path / "outside.json"
        outside.write_text(json.dumps({"secret": True}))

        result = _load_run(str(outside))
        assert result is None

    def test_extract_metrics_stream_type(self):
        """_extract_metrics('stream') should extract STREAM benchmark metrics."""
        from callbacks.comparison import _extract_metrics

        data = {
            "nodes": {
                "node001": {
                    "cpu_kernels": {"Copy": 12000.5, "Scale": 11500.0,
                                    "Add": 13000.0, "Triad": 12800.0},
                    "gpu_triad_gbs": 1800.5,
                },
            },
        }
        metrics = _extract_metrics(data, "stream")
        assert "node001" in metrics
        assert metrics["node001"]["Copy (MB/s)"] == 12000.5
        assert metrics["node001"]["GPU Triad (GB/s)"] == 1800.5

    def test_extract_metrics_hpl_type(self):
        """_extract_metrics('hpl') should extract HPL benchmark metrics."""
        from callbacks.comparison import _extract_metrics

        data = {
            "nodes": {
                "node001": {"gflops": 1250.5, "n": 100000, "elapsed_sec": 85.3},
            },
        }
        metrics = _extract_metrics(data, "hpl")
        assert metrics["node001"]["GFlops"] == 1250.5
        assert metrics["node001"]["N (problem size)"] == 100000.0

    def test_compute_deltas_with_mismatched_nodes(self):
        """_compute_deltas should handle nodes appearing in only one run."""
        from callbacks.comparison import _compute_deltas

        metrics_a = {"node001": {"score": 100.0}}
        metrics_b = {"node001": {"score": 120.0}, "node002": {"score": 90.0}}
        deltas = _compute_deltas(metrics_a, metrics_b)

        nodes_in_deltas = {d["Node"] for d in deltas}
        assert "node001" in nodes_in_deltas
        assert "node002" in nodes_in_deltas


# ═══════════════════════════════════════════════════════════════════
# 3) History helpers: filter_jobs_by_date → build_timeline_figure
# ═══════════════════════════════════════════════════════════════════

class TestHistoryHelperChain:
    """Test the history callback helper chain end-to-end."""

    def _make_jobs(self) -> list[dict[str, Any]]:
        return [
            {"job_id": "1001", "timestamp": "2025-01-10 10:00:00",
             "batch_host": "n1", "totals": {"total_nodes": 4, "ok": 4, "warn": 0}},
            {"job_id": "1002", "timestamp": "2025-02-15 14:00:00",
             "batch_host": "n1", "totals": {"total_nodes": 4, "ok": 3, "warn": 1}},
            {"job_id": "1003", "timestamp": "2025-03-20 09:00:00",
             "batch_host": "n1", "totals": {"total_nodes": 4, "ok": 2, "warn": 2}},
        ]

    def test_filter_then_build_timeline(self):
        """filter_jobs_by_date → build_timeline_figure produces a valid figure."""
        from callbacks.history import build_timeline_figure, filter_jobs_by_date

        jobs = self._make_jobs()
        filtered = filter_jobs_by_date(jobs, "2025-02-01", "2025-03-31")
        assert len(filtered) == 2

        fig = build_timeline_figure(filtered)
        assert isinstance(fig, go.Figure)
        assert len(fig.data) == 1  # single Bar trace
        assert len(fig.data[0].y) == 2

    def test_filter_then_build_summary_table(self):
        """filter_jobs_by_date → build_summary_table produces valid HTML."""
        from callbacks.history import build_summary_table, filter_jobs_by_date

        jobs = self._make_jobs()
        filtered = filter_jobs_by_date(jobs, None, None)
        assert len(filtered) == 3

        table = build_summary_table(filtered)
        assert table is not None

    def test_empty_filter_returns_all(self):
        """No date filters should return all jobs."""
        from callbacks.history import filter_jobs_by_date

        jobs = self._make_jobs()
        assert len(filter_jobs_by_date(jobs, None, None)) == 3

    def test_start_date_only_filter(self):
        """Start date only should filter out earlier jobs."""
        from callbacks.history import filter_jobs_by_date

        jobs = self._make_jobs()
        filtered = filter_jobs_by_date(jobs, "2025-02-01", None)
        assert len(filtered) == 2
        assert all(j["job_id"] in ("1002", "1003") for j in filtered)

    def test_end_date_only_filter(self):
        """End date only should filter out later jobs."""
        from callbacks.history import filter_jobs_by_date

        jobs = self._make_jobs()
        filtered = filter_jobs_by_date(jobs, None, "2025-02-28")
        assert len(filtered) == 2
        assert all(j["job_id"] in ("1001", "1002") for j in filtered)

    def test_timeline_empty_jobs(self):
        """build_timeline_figure with empty list should produce annotated figure."""
        from callbacks.history import build_timeline_figure

        fig = build_timeline_figure([])
        assert isinstance(fig, go.Figure)
        # Should have "No historical jobs found" annotation
        assert len(fig.layout.annotations) > 0

    def test_job_color_classification(self):
        """_job_color should classify correctly."""
        from callbacks.history import _job_color

        assert _job_color({"ok": 4, "warn": 0, "total_nodes": 4}) == "#2ecc71"  # green
        assert _job_color({"ok": 3, "warn": 1, "total_nodes": 4}) == "#f1c40f"  # yellow
        assert _job_color({"ok": 2, "warn": 1, "total_nodes": 4}) == "#e74c3c"  # red


# ═══════════════════════════════════════════════════════════════════
# 4) Node compare: _extract_flat_fields → build_radar_figure chain
# ═══════════════════════════════════════════════════════════════════

class TestNodeCompareHelperChain:
    """Test the node comparison callback helper chain."""

    def _make_node(self, name: str, cpus: int = 64, mem_gb: float = 251.5,
                   loadavg: str = "2.0 1.5 1.0") -> dict[str, Any]:
        return {
            "basic": {"node": name, "kernel": "5.15.0", "os": "Ubuntu 22.04",
                      "uptime": "5 days", "loadavg": loadavg, "slurmd_active": "active"},
            "cpu": {"cpu_count": str(cpus), "model_name": "AMD EPYC", "sockets": "2",
                    "cores_per_socket": str(cpus // 2), "threads_per_core": "1",
                    "max_mhz": "3800", "l3_cache": "256M", "numa_nodes": "2"},
            "memory": {"total_gb": mem_gb, "free_gb": 200.0, "available_gb": 230.0,
                       "used_pct": 20.5},
            "network": {"ib_detected": True, "ib_state": "PORT_ACTIVE",
                        "ib_fw_ver": "28.39", "interfaces": ["eth0", "ib0"]},
            "storage": {"total_disks": 2, "filesystems": ["/dev/sda1"],
                        "total_capacity": "4T", "used_pct": 35},
            "time_sync": {"stratum": "3", "system_time": "0.000012",
                          "last_offset": "+0.000003", "rms_offset": "0.000004",
                          "leap_status": "Normal"},
            "flags": [],
            "state": "OK",
        }

    def test_extract_flat_fields_to_diff_table(self):
        """_extract_flat_fields → build_diff_table produces a table."""
        from callbacks.node_compare import _extract_flat_fields, build_diff_table

        node_a = self._make_node("node001", cpus=64)
        node_b = self._make_node("node002", cpus=128)

        fields_a = _extract_flat_fields(node_a)
        fields_b = _extract_flat_fields(node_b)

        assert "basic.node" in fields_a
        assert fields_a["cpu.cpu_count"] == "64"
        assert fields_b["cpu.cpu_count"] == "128"

        table = build_diff_table(fields_a, fields_b, "n1", "n2")
        assert table is not None

    def test_extract_radar_metrics_to_radar_figure(self):
        """_extract_radar_metrics → build_radar_figure produces a valid figure."""
        from callbacks.node_compare import _extract_radar_metrics, build_radar_figure

        node_a = self._make_node("node001", cpus=64, mem_gb=251.5)
        node_b = self._make_node("node002", cpus=128, mem_gb=503.0)

        metrics_a = _extract_radar_metrics(node_a)
        metrics_b = _extract_radar_metrics(node_b)

        assert "CPU Count" in metrics_a
        assert metrics_a["CPU Count"] == 64.0
        assert metrics_b["CPU Count"] == 128.0

        fig = build_radar_figure(metrics_a, metrics_b, "n1", "n2")
        assert isinstance(fig, go.Figure)
        assert len(fig.data) == 2  # two traces for two nodes

    def test_full_node_compare_chain(self):
        """Full chain: flat_fields + radar_metrics → diff_table + radar_figure."""
        from callbacks.node_compare import (
            _extract_flat_fields,
            _extract_radar_metrics,
            build_diff_table,
            build_radar_figure,
        )

        node_a = self._make_node("node001", cpus=64, mem_gb=251.5, loadavg="2.0 1.5 1.0")
        node_b = self._make_node("node002", cpus=64, mem_gb=251.5, loadavg="10.0 8.0 6.0")

        # Build flat fields and diff table
        fields_a = _extract_flat_fields(node_a)
        fields_b = _extract_flat_fields(node_b)
        diff = build_diff_table(fields_a, fields_b, "n1", "n2")
        assert diff is not None

        # Build radar metrics and figure
        radar_a = _extract_radar_metrics(node_a)
        radar_b = _extract_radar_metrics(node_b)
        fig = build_radar_figure(radar_a, radar_b, "n1", "n2")
        assert isinstance(fig, go.Figure)

        # Node A has loadavg=2.0, B has loadavg=10.0
        assert radar_a["Load Avg"] == 2.0
        assert radar_b["Load Avg"] == 10.0

    def test_radar_figure_normalizes_to_100(self):
        """Radar figure should normalize values to 0-100 scale."""
        from callbacks.node_compare import build_radar_figure

        metrics_a = {"CPU Count": 64, "Memory (GB)": 256, "Load Avg": 2.0,
                     "Storage Used %": 30, "IB Active": 1.0}
        metrics_b = {"CPU Count": 128, "Memory (GB)": 512, "Load Avg": 4.0,
                     "Storage Used %": 60, "IB Active": 1.0}

        fig = build_radar_figure(metrics_a, metrics_b, "A", "B")
        # Node A CPU = 64/128 * 100 = 50
        # Node B CPU = 128/128 * 100 = 100
        assert fig.data[0].r[0] == 50.0  # CPU Count normalized for node A
        assert fig.data[1].r[0] == 100.0  # CPU Count normalized for node B
