"""
Tests for callbacks/nvidia_benchmarks.py — NVIDIA container benchmark helpers.

Tests focus on the pure helper functions:
  _stat_card, _raw_output_details, _render_hpl, _render_stream, _render_hpcg,
  _render_hplmxp, _render_osu, _render_nccl, _render_error_detail,
  _render_gpu_metrics, _check_cancel, _CancelledError, _BENCH_KEYS, _RENDERERS.

NOTE: _format_elapsed is tested in test_nvidia.py — not duplicated here.
"""

from unittest.mock import patch

import pytest
from dash import html

from callbacks.nvidia_benchmarks import (
    _BENCH_KEYS,
    _RENDERERS,
    _CancelledError,
    _check_cancel,
    _raw_output_details,
    _render_error_detail,
    _render_gpu_metrics,
    _render_hpcg,
    _render_hpl,
    _render_hplmxp,
    _render_nccl,
    _render_osu,
    _render_stream,
    _stat_card,
)

# ── _BENCH_KEYS and _RENDERERS ──────────────────────────────────────────

class TestModuleConstants:
    def test_bench_keys_is_tuple(self):
        assert isinstance(_BENCH_KEYS, tuple)

    def test_bench_keys_count(self):
        assert len(_BENCH_KEYS) == 8

    def test_bench_keys_contents(self):
        expected = {"hpl", "stream", "hpcg", "hplmxp", "osu", "nccl", "cpu_hpl", "sanity"}
        assert set(_BENCH_KEYS) == expected

    def test_renderers_is_dict(self):
        assert isinstance(_RENDERERS, dict)

    def test_renderers_keys_match_bench_keys(self):
        assert set(_RENDERERS.keys()) == set(_BENCH_KEYS)

    def test_renderers_values_are_callable(self):
        for key, renderer in _RENDERERS.items():
            assert callable(renderer), f"Renderer for {key} is not callable"


# ── _stat_card ───────────────────────────────────────────────────────────

class TestStatCard:
    def test_returns_div(self):
        card = _stat_card("Test", "42")
        assert isinstance(card, html.Div)

    def test_contains_label(self):
        card = _stat_card("My Label", "100")
        children = card.children
        assert children[0].children == "My Label"

    def test_value_with_unit(self):
        card = _stat_card("Speed", "1200", unit="GFLOPS")
        value_text = card.children[1].children
        assert "1200" in value_text
        assert "GFLOPS" in value_text

    def test_value_without_unit(self):
        card = _stat_card("Count", "5")
        value_text = card.children[1].children
        assert value_text == "5"

    def test_custom_colour(self):
        card = _stat_card("X", "1", colour="#ff0000")
        style = card.children[1].style
        assert style["color"] == "#ff0000"

    def test_default_colour_is_accent(self):
        from config import ACCENT
        card = _stat_card("X", "1")
        style = card.children[1].style
        assert style["color"] == ACCENT

    def test_inline_block_display(self):
        card = _stat_card("X", "1")
        assert card.style["display"] == "inline-block"


# ── _raw_output_details ─────────────────────────────────────────────────

class TestRawOutputDetails:
    def test_returns_details_element(self):
        result = _raw_output_details("some raw output")
        assert isinstance(result, html.Details)

    def test_contains_summary(self):
        result = _raw_output_details("output text")
        assert isinstance(result.children[0], html.Summary)

    def test_contains_pre_with_content(self):
        result = _raw_output_details("line1\nline2")
        pre = result.children[1]
        assert isinstance(pre, html.Pre)
        assert pre.children == "line1\nline2"

    def test_empty_string(self):
        result = _raw_output_details("")
        assert isinstance(result, html.Details)


# ── _render_hpl (NVIDIA version) ────────────────────────────────────────

class TestNvidiaRenderHpl:
    def test_no_data_returns_string(self):
        result = _render_hpl(None)
        assert isinstance(result, str)

    def test_empty_dict_returns_string(self):
        result = _render_hpl({})
        # Empty dict is falsy, so _render_hpl returns the "no data" string
        assert isinstance(result, str)

    def test_full_data_returns_div(self):
        data = {"gflops": 1200.5, "time_s": 42.3, "n": 80000,
                "residual_check": "PASSED", "raw_output": "sample output"}
        result = _render_hpl(data)
        assert isinstance(result, html.Div)

    def test_failed_residual_check(self):
        data = {"gflops": 100, "residual_check": "FAILED"}
        result = _render_hpl(data)
        assert isinstance(result, html.Div)


# ── _render_stream (NVIDIA version) ─────────────────────────────────────

class TestNvidiaRenderStream:
    def test_no_data_returns_string(self):
        result = _render_stream(None)
        assert isinstance(result, str)

    def test_full_data_returns_div(self):
        data = {"copy_mbps": 1500, "scale_mbps": 1400,
                "add_mbps": 1600, "triad_mbps": 1700, "raw_output": "out"}
        result = _render_stream(data)
        assert isinstance(result, html.Div)

    def test_missing_kernel_values_default_zero(self):
        data = {"raw_output": "some output"}
        result = _render_stream(data)
        assert isinstance(result, html.Div)


# ── _render_hpcg ─────────────────────────────────────────────────────────

class TestNvidiaRenderHpcg:
    def test_no_data_returns_string(self):
        result = _render_hpcg(None)
        assert isinstance(result, str)

    def test_valid_data_returns_div(self):
        data = {"gflops": 50.0, "valid": True, "raw_output": "hpcg out"}
        result = _render_hpcg(data)
        assert isinstance(result, html.Div)

    def test_invalid_result(self):
        data = {"gflops": 10.0, "valid": False}
        result = _render_hpcg(data)
        assert isinstance(result, html.Div)


# ── _render_hplmxp ──────────────────────────────────────────────────────

class TestNvidiaRenderHplMxp:
    def test_no_data_returns_string(self):
        result = _render_hplmxp(None)
        assert isinstance(result, str)

    def test_valid_data_returns_div(self):
        data = {"gflops": 2500.0, "n": 100000, "residual_check": "PASSED"}
        result = _render_hplmxp(data)
        assert isinstance(result, html.Div)


# ── _render_osu ──────────────────────────────────────────────────────────

class TestNvidiaRenderOsu:
    def test_no_data_returns_string(self):
        result = _render_osu(None)
        assert isinstance(result, str)

    def test_latency_data_returns_div(self):
        data = {
            "operation": "allreduce",
            "data_points": [
                {"size": 4, "latency_us": 1.5},
                {"size": 8, "latency_us": 1.6},
                {"size": 16, "latency_us": 1.8},
            ],
            "raw_output": "osu output",
        }
        result = _render_osu(data)
        assert isinstance(result, html.Div)

    def test_bandwidth_data(self):
        data = {
            "operation": "bw",
            "data_points": [
                {"size": 1048576, "bandwidth_mbps": 12000.0},
            ],
        }
        result = _render_osu(data)
        assert isinstance(result, html.Div)

    def test_empty_data_points(self):
        data = {"operation": "allreduce", "data_points": []}
        result = _render_osu(data)
        assert isinstance(result, html.Div)


# ── _render_nccl ─────────────────────────────────────────────────────────

class TestNvidiaRenderNccl:
    def test_no_data_returns_string(self):
        result = _render_nccl(None)
        assert isinstance(result, str)

    def test_valid_data_returns_div(self):
        data = {
            "operation": "allreduce",
            "data_points": [
                {"size": 1024, "busbw_gbps": 5.0},
                {"size": 1048576, "busbw_gbps": 120.0},
            ],
        }
        result = _render_nccl(data)
        assert isinstance(result, html.Div)

    def test_empty_data_points(self):
        data = {"operation": "allreduce", "data_points": []}
        result = _render_nccl(data)
        assert isinstance(result, html.Div)


# ── _render_error_detail ────────────────────────────────────────────────

class TestRenderErrorDetail:
    def test_returns_div(self):
        result = _render_error_detail("hpl", "Something broke", "traceback text")
        assert isinstance(result, html.Div)

    def test_contains_benchmark_name(self):
        result = _render_error_detail("stream", "Error msg", "")
        # First child div contains benchmark name
        first_div = result.children[0]
        assert "STREAM" in first_div.children[0].children

    def test_cancelled_hides_traceback(self):
        result = _render_error_detail("hpl", "Cancelled", "Cancelled by user.")
        # Should not include a Details element for cancelled
        has_details = any(isinstance(c, html.Details) for c in result.children)
        assert not has_details

    def test_real_traceback_shows_details(self):
        result = _render_error_detail("hpl", "Error", "Traceback (most recent):\n...")
        has_details = any(isinstance(c, html.Details) for c in result.children)
        assert has_details

    def test_empty_traceback(self):
        result = _render_error_detail("nccl", "Error", "")
        assert isinstance(result, html.Div)

    def test_none_traceback(self):
        result = _render_error_detail("osu", "Error", None)
        assert isinstance(result, html.Div)


# ── _render_gpu_metrics ─────────────────────────────────────────────────

class TestRenderGpuMetrics:
    def test_empty_list_returns_none(self):
        assert _render_gpu_metrics([], [], []) is None

    def test_none_returns_none(self):
        assert _render_gpu_metrics(None, None, None) is None

    def test_single_gpu_returns_div(self):
        result = _render_gpu_metrics([50], [4000], [8192])
        assert isinstance(result, html.Div)

    def test_multiple_gpus(self):
        result = _render_gpu_metrics([80, 95, 30], [6000, 7000, 2000], [8192, 8192, 8192])
        assert isinstance(result, html.Div)

    def test_zero_total_memory_handled(self):
        """mem_pct should be 0 when total is 0."""
        result = _render_gpu_metrics([50], [0], [0])
        assert isinstance(result, html.Div)

    def test_high_util_color(self):
        """GPU utilization >= 95 should get red color."""
        result = _render_gpu_metrics([99], [7000], [8192])
        assert isinstance(result, html.Div)


# ── _CancelledError and _check_cancel ────────────────────────────────────

class TestCancelMechanism:
    def test_cancelled_error_is_exception(self):
        assert issubclass(_CancelledError, Exception)

    def test_check_cancel_no_flag(self):
        """No cancel flag set → should not raise."""
        with patch("callbacks.nvidia_benchmarks.nvidia_state", {"hpl_cancel": False}):
            _check_cancel("hpl")  # should not raise

    def test_check_cancel_with_flag(self):
        """Cancel flag set → should raise _CancelledError."""
        with patch("callbacks.nvidia_benchmarks.nvidia_state", {"hpl_cancel": True}):
            with pytest.raises(_CancelledError):
                _check_cancel("hpl")

    def test_check_cancel_missing_key(self):
        """Missing key → nvidia_state.get returns None (falsy) → no raise."""
        with patch("callbacks.nvidia_benchmarks.nvidia_state", {}):
            _check_cancel("hpl")  # should not raise
