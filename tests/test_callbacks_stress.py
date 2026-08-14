"""
Tests for callbacks/stress_test.py — stress test helpers.

Tests focus on the pure helper functions:
  _safe_load_json, get_stress_history, _build_stress_charts
"""

import json
from unittest.mock import patch

import plotly.graph_objs as go
import pytest
from dash import html

from callbacks.stress_test import (
    _build_stress_charts,
    _safe_load_json,
    get_stress_history,
)

# ── _safe_load_json ──────────────────────────────────────────────────────

class TestSafeLoadJson:
    def test_loads_valid_json(self, tmp_path):
        f = tmp_path / "outputs" / "test.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text('{"key": "value"}')
        with patch("callbacks.stress_test._SAFE_OUTPUT_DIR", tmp_path / "outputs"):
            result = _safe_load_json(str(f))
        assert result == {"key": "value"}

    def test_rejects_path_outside_outputs(self, tmp_path):
        safe_dir = tmp_path / "outputs"
        safe_dir.mkdir()
        outside = tmp_path / "evil" / "data.json"
        outside.parent.mkdir(parents=True, exist_ok=True)
        outside.write_text('{"bad": true}')
        with patch("callbacks.stress_test._SAFE_OUTPUT_DIR", safe_dir):
            with pytest.raises(ValueError, match="Path outside"):
                _safe_load_json(str(outside))

    def test_raises_on_invalid_json(self, tmp_path):
        f = tmp_path / "outputs" / "bad.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("NOTJSON")
        with patch("callbacks.stress_test._SAFE_OUTPUT_DIR", tmp_path / "outputs"):
            with pytest.raises(json.JSONDecodeError):
                _safe_load_json(str(f))


# ── get_stress_history ───────────────────────────────────────────────────

class TestGetStressHistory:
    def test_returns_list(self, tmp_path):
        with patch("callbacks.stress_test.OUTPUTS_DIR", tmp_path):
            result = get_stress_history()
        assert isinstance(result, list)

    def test_empty_dir_returns_empty(self, tmp_path):
        with patch("callbacks.stress_test.OUTPUTS_DIR", tmp_path):
            result = get_stress_history()
        assert result == []

    def test_finds_stress_files(self, tmp_path):
        data = {"job_id": "111", "timestamp": "2025-01-15 10:00:00", "node_count": 3}
        (tmp_path / "stress_111.json").write_text(json.dumps(data))
        with patch("callbacks.stress_test.OUTPUTS_DIR", tmp_path):
            result = get_stress_history()
        assert len(result) == 1
        assert "Job 111" in result[0]["label"]

    def test_skips_stress_raw_files(self, tmp_path):
        data = {"job_id": "222", "timestamp": "2025-01-15T10:00:00Z", "node_count": 2}
        (tmp_path / "stress_raw_222.json").write_text(json.dumps(data))
        (tmp_path / "stress_222.json").write_text(json.dumps(data))
        with patch("callbacks.stress_test.OUTPUTS_DIR", tmp_path):
            result = get_stress_history()
        assert len(result) == 1

    def test_skips_latest_stress_file(self, tmp_path):
        data = {"job_id": "333", "timestamp": "2025-01-15T10:00:00Z", "node_count": 1}
        (tmp_path / "latest_stress.json").write_text(json.dumps(data))
        with patch("callbacks.stress_test.OUTPUTS_DIR", tmp_path):
            result = get_stress_history()
        assert result == []

    def test_skips_corrupt_json(self, tmp_path):
        (tmp_path / "stress_bad.json").write_text("NOT JSON")
        data = {"job_id": "444", "timestamp": "2025-01-15T10:00:00Z", "node_count": 2}
        (tmp_path / "stress_444.json").write_text(json.dumps(data))
        with patch("callbacks.stress_test.OUTPUTS_DIR", tmp_path):
            result = get_stress_history()
        assert len(result) == 1


# ── _build_stress_charts ─────────────────────────────────────────────────

def _make_stress_data(node_count=2):
    """Create a minimal stress test result dict."""
    nodes = {}
    for i in range(node_count):
        name = f"node{i + 1:03d}"
        nodes[name] = {
            "CPU_BENCH": {
                "parsed": {"cpu_elapsed_ms": "4200", "single_core_ms": "850"},
            },
            "DISK_BENCH": {
                "parsed": {"seq_write_mbps": "1200.5", "seq_read_mbps": "2400.3",
                           "random_4k_iops": "85000"},
            },
            "MEM_BENCH": {
                "parsed": {"mem_512mb_throughput_ms": "320", "random_64mb_ms": "150"},
            },
            "STRESS_INFO": {
                "parsed": {"ncpu": "64"},
            },
        }
    return {
        "nodes": nodes,
        "job_id": "67890",
        "timestamp": "2025-01-15 10:30:00",
        "node_count": node_count,
    }


class TestBuildStressCharts:
    def test_returns_four_items(self):
        result = _build_stress_charts(_make_stress_data())
        assert len(result) == 4

    def test_cpu_fig_is_figure(self):
        cpu, _, _, _ = _build_stress_charts(_make_stress_data())
        assert isinstance(cpu, go.Figure)

    def test_disk_fig_is_figure(self):
        _, disk, _, _ = _build_stress_charts(_make_stress_data())
        assert isinstance(disk, go.Figure)

    def test_mem_fig_is_figure(self):
        _, _, mem, _ = _build_stress_charts(_make_stress_data())
        assert isinstance(mem, go.Figure)

    def test_summary_is_html(self):
        _, _, _, summary = _build_stress_charts(_make_stress_data())
        assert isinstance(summary, (html.Div, html.P))

    def test_none_data_returns_empty_figs(self):
        result = _build_stress_charts(None)
        assert len(result) == 4
        assert isinstance(result[0], go.Figure)

    def test_empty_nodes_returns_empty(self):
        result = _build_stress_charts({"nodes": {}})
        assert isinstance(result[3], html.P)

    def test_missing_nodes_key(self):
        result = _build_stress_charts({"job_id": "123"})
        assert len(result) == 4

    def test_cpu_fig_has_two_traces(self):
        """Multi-core and single-core bars."""
        cpu, _, _, _ = _build_stress_charts(_make_stress_data())
        assert len(cpu.data) == 2

    def test_disk_fig_has_two_traces(self):
        """Seq Write and Seq Read bars."""
        _, disk, _, _ = _build_stress_charts(_make_stress_data())
        assert len(disk.data) == 2

    def test_mem_fig_has_two_traces(self):
        """512MB and 64MB bars."""
        _, _, mem, _ = _build_stress_charts(_make_stress_data())
        assert len(mem.data) == 2

    def test_invalid_numeric_values(self):
        """Non-numeric values in parsed data should default to 0."""
        nodes = {
            "n1": {
                "CPU_BENCH": {"parsed": {"cpu_elapsed_ms": "bad", "single_core_ms": "nope"}},
                "DISK_BENCH": {"parsed": {"seq_write_mbps": "err", "seq_read_mbps": "err",
                                          "random_4k_iops": "err"}},
                "MEM_BENCH": {"parsed": {"mem_512mb_throughput_ms": "x", "random_64mb_ms": "y"}},
                "STRESS_INFO": {"parsed": {}},
            },
        }
        result = _build_stress_charts({"nodes": nodes, "job_id": "1",
                                        "timestamp": "t", "node_count": 1})
        assert len(result) == 4

    def test_single_node(self):
        result = _build_stress_charts(_make_stress_data(node_count=1))
        cpu, _, _, _ = result
        assert isinstance(cpu, go.Figure)

    def test_many_nodes(self):
        result = _build_stress_charts(_make_stress_data(node_count=10))
        cpu, _, _, summary = result
        assert isinstance(cpu, go.Figure)
        assert isinstance(summary, html.Div)
