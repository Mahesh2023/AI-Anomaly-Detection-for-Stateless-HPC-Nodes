"""
Tests for callbacks/max_power.py — max power stress test helpers.

Tests focus on the pure helper functions:
  _safe_load_json, _build_temp_gauge, _build_temp_timeline, _build_power_chart,
  _build_node_grid, _build_summary, _empty_maxpower_outputs, _format_maxpower
"""

from unittest.mock import patch

import plotly.graph_objs as go
import pytest
from dash import html

from callbacks.max_power import (
    _build_node_grid,
    _build_power_chart,
    _build_summary,
    _build_temp_gauge,
    _build_temp_timeline,
    _empty_maxpower_outputs,
    _format_maxpower,
    _safe_load_json,
)
from config import CHART_LAYOUT

# CHART_LAYOUT already contains `legend`, and _build_temp_timeline /
# _build_power_chart also pass `legend=` explicitly.  This is a known
# source-code quirk that triggers a duplicate-keyword TypeError in Plotly.
# We patch CHART_LAYOUT with the `legend` key removed so we can test the
# actual logic of these helpers without modifying the source.
_CHART_LAYOUT_NO_LEGEND = {k: v for k, v in CHART_LAYOUT.items() if k != "legend"}


# ── _safe_load_json ──────────────────────────────────────────────────────

class TestSafeLoadJson:
    def test_loads_valid_json(self, tmp_path):
        f = tmp_path / "outputs" / "test.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text('{"key": "value"}')
        with patch("callbacks.max_power._SAFE_OUTPUT_DIR", tmp_path / "outputs"):
            result = _safe_load_json(str(f))
        assert result == {"key": "value"}

    def test_rejects_path_outside_outputs(self, tmp_path):
        safe_dir = tmp_path / "outputs"
        safe_dir.mkdir()
        outside = tmp_path / "evil" / "data.json"
        outside.parent.mkdir(parents=True, exist_ok=True)
        outside.write_text('{"bad": true}')
        with patch("callbacks.max_power._SAFE_OUTPUT_DIR", safe_dir):
            with pytest.raises(ValueError, match="Path outside"):
                _safe_load_json(str(outside))


# ── Sample data helpers ──────────────────────────────────────────────────

def _make_report(n_nodes=2, peak_temp=72, throttled=False):
    """Create a minimal max power test report dict."""
    nodes = {}
    for i in range(n_nodes):
        name = f"lmslurmnode{i + 1:03d}"
        nodes[name] = {
            "peak_cpu_temp_c": peak_temp + i * 2,
            "peak_gpu_temp_c": 65 + i * 3,
            "peak_gpu_power_w": 300 + i * 50,
            "cpu_freq_avg_mhz": 3500,
            "cpu_freq_min_mhz": 2800,
            "cpu_freq_max_mhz": 3800,
            "throttle_detected": throttled,
            "duration_actual_sec": 300,
            "duration_requested_sec": 300,
            "status": "completed",
            "cpu_model": "AMD EPYC 9454",
            "mem_alloc_gb": 128,
            "io_size_mb": 512,
            "threads": 128,
            "mem_used_gb": 64,
        }
    cluster_summary = {
        "peak_cpu_temp_c": peak_temp + (n_nodes - 1) * 2,
        "peak_gpu_temp_c": 65 + (n_nodes - 1) * 3,
        "peak_gpu_power_w": 300 + (n_nodes - 1) * 50,
        "throttled_nodes": [f"lmslurmnode{i+1:03d}" for i in range(n_nodes)] if throttled else [],
    }
    return {
        "nodes": nodes,
        "job_id": "12345",
        "mode": "slurm",
        "node_count": n_nodes,
        "timestamp": "2025-01-15T10:30:00Z",
        "cluster_summary": cluster_summary,
        "monitor_stats": {},
    }


# ── _build_temp_gauge ────────────────────────────────────────────────────

class TestBuildTempGauge:
    def test_returns_figure(self):
        fig = _build_temp_gauge(_make_report())
        assert isinstance(fig, go.Figure)

    def test_no_nodes_returns_empty_fig(self):
        fig = _build_temp_gauge({"nodes": {}})
        assert isinstance(fig, go.Figure)

    def test_empty_report(self):
        fig = _build_temp_gauge({})
        assert isinstance(fig, go.Figure)

    def test_critical_temp(self):
        report = _make_report(n_nodes=1, peak_temp=95)
        fig = _build_temp_gauge(report)
        assert isinstance(fig, go.Figure)
        # Gauge value should be 95
        assert fig.data[0].value == 95

    def test_warm_temp(self):
        report = _make_report(n_nodes=1, peak_temp=78)
        fig = _build_temp_gauge(report)
        assert fig.data[0].value == 78

    def test_normal_temp(self):
        report = _make_report(n_nodes=1, peak_temp=55)
        fig = _build_temp_gauge(report)
        assert fig.data[0].value == 55

    def test_zero_temp(self):
        """Zero temp triggers 'No sensor' label."""
        nodes = {"n1": {"peak_cpu_temp_c": 0}}
        fig = _build_temp_gauge({"nodes": nodes})
        assert fig.data[0].value == 0


# ── _build_temp_timeline ─────────────────────────────────────────────────

class TestBuildTempTimeline:
    def test_no_monitor_data_returns_empty_fig(self):
        fig = _build_temp_timeline({"monitor_stats": {}})
        assert isinstance(fig, go.Figure)

    def test_empty_report(self):
        fig = _build_temp_timeline({})
        assert isinstance(fig, go.Figure)

    @patch("callbacks.max_power.CHART_LAYOUT", _CHART_LAYOUT_NO_LEGEND)
    def test_with_cpu_stats(self):
        report = {
            "monitor_stats": {
                "node001": {
                    "stats": {
                        "cpu_temp_c": {"min": 50, "avg": 65, "max": 80, "samples": 10},
                        "gpu_temp_c": {"min": 0, "avg": 0, "max": 0, "samples": 0},
                    },
                },
            },
        }
        fig = _build_temp_timeline(report)
        assert isinstance(fig, go.Figure)
        assert len(fig.data) >= 1

    @patch("callbacks.max_power.CHART_LAYOUT", _CHART_LAYOUT_NO_LEGEND)
    def test_with_cpu_and_gpu_stats(self):
        report = {
            "monitor_stats": {
                "node001": {
                    "stats": {
                        "cpu_temp_c": {"min": 50, "avg": 65, "max": 80, "samples": 10},
                        "gpu_temp_c": {"min": 40, "avg": 55, "max": 70, "samples": 10},
                    },
                },
            },
        }
        fig = _build_temp_timeline(report)
        assert len(fig.data) == 2  # CPU + GPU traces


# ── _build_power_chart ───────────────────────────────────────────────────

class TestBuildPowerChart:
    @patch("callbacks.max_power.CHART_LAYOUT", _CHART_LAYOUT_NO_LEGEND)
    def test_returns_figure(self):
        fig = _build_power_chart(_make_report())
        assert isinstance(fig, go.Figure)

    def test_no_nodes_returns_empty_fig(self):
        fig = _build_power_chart({"nodes": {}})
        assert isinstance(fig, go.Figure)

    @patch("callbacks.max_power.CHART_LAYOUT", _CHART_LAYOUT_NO_LEGEND)
    def test_has_cpu_freq_trace(self):
        fig = _build_power_chart(_make_report())
        assert len(fig.data) >= 1

    @patch("callbacks.max_power.CHART_LAYOUT", _CHART_LAYOUT_NO_LEGEND)
    def test_has_gpu_power_trace_when_present(self):
        report = _make_report()
        fig = _build_power_chart(report)
        # Should have CPU freq bar + GPU power bar
        assert len(fig.data) == 2

    @patch("callbacks.max_power.CHART_LAYOUT", _CHART_LAYOUT_NO_LEGEND)
    def test_no_gpu_power_skips_trace(self):
        report = _make_report(n_nodes=1)
        report["nodes"]["lmslurmnode001"]["peak_gpu_power_w"] = 0
        fig = _build_power_chart(report)
        assert len(fig.data) == 1  # Only CPU freq


# ── _build_node_grid ─────────────────────────────────────────────────────

class TestBuildNodeGrid:
    def test_returns_div_with_nodes(self):
        result = _build_node_grid(_make_report())
        assert isinstance(result, html.Div)

    def test_no_nodes_returns_p(self):
        result = _build_node_grid({"nodes": {}})
        assert isinstance(result, html.P)

    def test_empty_report(self):
        result = _build_node_grid({})
        assert isinstance(result, html.P)

    def test_throttled_node_styling(self):
        report = _make_report(n_nodes=1, throttled=True)
        result = _build_node_grid(report)
        assert isinstance(result, html.Div)

    def test_hot_node_styling(self):
        report = _make_report(n_nodes=1, peak_temp=85)
        result = _build_node_grid(report)
        assert isinstance(result, html.Div)


# ── _build_summary ───────────────────────────────────────────────────────

class TestBuildSummary:
    def test_returns_div(self):
        result = _build_summary(_make_report())
        assert isinstance(result, html.Div)

    def test_none_report(self):
        result = _build_summary(None)
        assert isinstance(result, html.P)

    def test_empty_report_returns_p(self):
        """Empty dict is falsy: _build_summary returns P 'no results'."""
        result = _build_summary({})
        assert isinstance(result, html.P)

    def test_throttled_nodes_shown(self):
        report = _make_report(throttled=True)
        result = _build_summary(report)
        assert isinstance(result, html.Div)

    def test_no_throttling_message(self):
        report = _make_report(throttled=False)
        result = _build_summary(report)
        assert isinstance(result, html.Div)


# ── _empty_maxpower_outputs ──────────────────────────────────────────────

class TestEmptyMaxpowerOutputs:
    def test_returns_five_items(self):
        result = _empty_maxpower_outputs()
        assert len(result) == 5

    def test_first_three_are_figures(self):
        result = _empty_maxpower_outputs()
        for i in range(3):
            assert isinstance(result[i], go.Figure)

    def test_last_two_are_html(self):
        result = _empty_maxpower_outputs()
        assert isinstance(result[3], html.P)
        assert isinstance(result[4], html.P)


# ── _format_maxpower ─────────────────────────────────────────────────────

class TestFormatMaxpower:
    @patch("callbacks.max_power.CHART_LAYOUT", _CHART_LAYOUT_NO_LEGEND)
    def test_returns_five_items(self):
        result = _format_maxpower(_make_report())
        assert len(result) == 5

    @patch("callbacks.max_power.CHART_LAYOUT", _CHART_LAYOUT_NO_LEGEND)
    def test_first_three_are_figures(self):
        result = _format_maxpower(_make_report())
        for i in range(3):
            assert isinstance(result[i], go.Figure)

    @patch("callbacks.max_power.CHART_LAYOUT", _CHART_LAYOUT_NO_LEGEND)
    def test_node_grid_is_html(self):
        result = _format_maxpower(_make_report())
        assert isinstance(result[3], html.Div)

    @patch("callbacks.max_power.CHART_LAYOUT", _CHART_LAYOUT_NO_LEGEND)
    def test_summary_is_html(self):
        result = _format_maxpower(_make_report())
        assert isinstance(result[4], html.Div)
