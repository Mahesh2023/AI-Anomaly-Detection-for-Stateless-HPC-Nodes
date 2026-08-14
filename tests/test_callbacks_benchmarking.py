"""
Tests for callbacks/benchmarking.py — STREAM, HPL, and FIO benchmark helpers.

Tests focus on the pure helper functions:
  _safe_load_json, _node_table_row, _render_stream, _render_hpl, _render_fio,
  _load_latest, and module-level colour constants.
"""

import json

import plotly.graph_objs as go
import pytest
from dash import html

from callbacks.benchmarking import (
    _BLUE,
    _COLORS,
    _GREEN,
    _ORANGE,
    _PURPLE,
    _RED,
    _TEAL,
    _node_table_row,
    _render_fio,
    _render_hpl,
    _render_stream,
    _safe_load_json,
)

# ── Colour constants ─────────────────────────────────────────────────────

class TestColourConstants:
    def test_blue_is_hex(self):
        assert _BLUE.startswith("#")

    def test_orange_is_hex(self):
        assert _ORANGE.startswith("#")

    def test_green_is_hex(self):
        assert _GREEN.startswith("#")

    def test_purple_is_hex(self):
        assert _PURPLE.startswith("#")

    def test_teal_is_hex(self):
        assert _TEAL.startswith("#")

    def test_red_is_hex(self):
        assert _RED.startswith("#")

    def test_colors_list_has_six(self):
        assert len(_COLORS) == 6

    def test_colors_contains_blue(self):
        assert _BLUE in _COLORS


# ── _safe_load_json ──────────────────────────────────────────────────────

class TestSafeLoadJson:
    def test_loads_valid_json(self, tmp_path):
        from unittest.mock import patch

        f = tmp_path / "outputs" / "test.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text('{"key": "value"}')
        with patch("callbacks.benchmarking._SAFE_OUTPUT_DIR", tmp_path / "outputs"):
            result = _safe_load_json(str(f))
        assert result == {"key": "value"}

    def test_rejects_path_outside_outputs(self, tmp_path):
        from unittest.mock import patch

        safe_dir = tmp_path / "outputs"
        safe_dir.mkdir()
        outside = tmp_path / "evil" / "steal.json"
        outside.parent.mkdir(parents=True, exist_ok=True)
        outside.write_text('{"bad": true}')
        with patch("callbacks.benchmarking._SAFE_OUTPUT_DIR", safe_dir):
            with pytest.raises(ValueError, match="Path outside"):
                _safe_load_json(str(outside))

    def test_raises_on_invalid_json(self, tmp_path):
        from unittest.mock import patch

        f = tmp_path / "outputs" / "bad.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("NOT JSON")
        with patch("callbacks.benchmarking._SAFE_OUTPUT_DIR", tmp_path / "outputs"):
            with pytest.raises(json.JSONDecodeError):
                _safe_load_json(str(f))

    def test_raises_on_missing_file(self, tmp_path):
        from unittest.mock import patch

        safe_dir = tmp_path / "outputs"
        safe_dir.mkdir()
        with patch("callbacks.benchmarking._SAFE_OUTPUT_DIR", safe_dir):
            with pytest.raises(FileNotFoundError):
                _safe_load_json(str(safe_dir / "nope.json"))


# ── _node_table_row ──────────────────────────────────────────────────────

class TestNodeTableRow:
    def test_returns_tr(self):
        row = _node_table_row("node001", "#ff0000", ["10", "20"])
        assert isinstance(row, html.Tr)

    def test_first_td_is_node_name(self):
        row = _node_table_row("mynode", "#fff", ["A", "B"])
        tds = row.children
        assert tds[0].children == "mynode"

    def test_cell_count(self):
        row = _node_table_row("n01", "#000", ["1", "2", "3"])
        # 1 node cell + 3 data cells
        assert len(row.children) == 4

    def test_empty_cells(self):
        row = _node_table_row("n01", "#000", [])
        assert len(row.children) == 1

    def test_colour_in_style(self):
        row = _node_table_row("n01", "#abcdef", ["x"])
        style = row.children[0].style
        assert style["color"] == "#abcdef"


# ── _render_stream ───────────────────────────────────────────────────────

def _make_stream_data(nodes=None):
    """Create a minimal stream benchmark result dict."""
    if nodes is None:
        nodes = {
            "node001": {
                "cpu": {"copy_mbs": 100000, "scale_mbs": 95000,
                        "add_mbs": 105000, "triad_mbs": 110000, "threads": 64},
                "gpus": [{"name": "H100", "triad_gbps": 3200.5}],
            },
            "node002": {
                "cpu": {"copy_mbs": 98000, "scale_mbs": 93000,
                        "add_mbs": 102000, "triad_mbs": 108000, "threads": 64},
                "gpus": [],
            },
        }
    return {"nodes": nodes, "timestamp": "2025-01-15T10:30:00Z", "job_id": "12345"}


class TestRenderStream:
    def test_returns_four_items(self):
        result = _render_stream(_make_stream_data())
        assert len(result) == 4

    def test_cpu_fig_is_figure(self):
        cpu_fig, _, _, _ = _render_stream(_make_stream_data())
        assert isinstance(cpu_fig, go.Figure)

    def test_gpu_fig_is_figure(self):
        _, gpu_fig, _, _ = _render_stream(_make_stream_data())
        assert isinstance(gpu_fig, go.Figure)

    def test_kernels_fig_is_figure(self):
        _, _, kfig, _ = _render_stream(_make_stream_data())
        assert isinstance(kfig, go.Figure)

    def test_table_is_div(self):
        _, _, _, table = _render_stream(_make_stream_data())
        assert isinstance(table, html.Div)

    def test_none_data_returns_empty_figs(self):
        cpu, gpu, kern, table = _render_stream(None)
        assert isinstance(cpu, go.Figure)
        assert isinstance(gpu, go.Figure)
        assert isinstance(kern, go.Figure)
        assert isinstance(table, html.Div)

    def test_empty_dict_returns_empty_figs(self):
        cpu, gpu, kern, table = _render_stream({})
        assert isinstance(cpu, go.Figure)

    def test_no_gpu_data(self):
        data = _make_stream_data(nodes={
            "n1": {"cpu": {"triad_mbs": 100}, "gpus": []},
        })
        _, gpu_fig, _, _ = _render_stream(data)
        assert isinstance(gpu_fig, go.Figure)

    def test_kernels_fig_has_four_traces(self):
        _, _, kfig, _ = _render_stream(_make_stream_data())
        assert len(kfig.data) == 4  # Copy, Scale, Add, Triad

    def test_cpu_fig_has_bar_trace(self):
        cpu_fig, _, _, _ = _render_stream(_make_stream_data())
        assert len(cpu_fig.data) == 1
        assert isinstance(cpu_fig.data[0], go.Bar)

    def test_single_node(self):
        data = _make_stream_data(nodes={
            "solo": {"cpu": {"triad_mbs": 50000}, "gpus": []}
        })
        cpu, gpu, kern, table = _render_stream(data)
        assert isinstance(cpu, go.Figure)

    def test_legacy_format_without_nodes_key(self):
        """Old format: top-level is the nodes dict directly."""
        data = {
            "n1": {"cpu": {"triad_mbs": 100}, "gpus": []},
        }
        cpu, gpu, kern, table = _render_stream(data)
        assert isinstance(cpu, go.Figure)

    def test_missing_cpu_keys_default_to_zero(self):
        data = _make_stream_data(nodes={
            "n1": {"cpu": {}, "gpus": []},
        })
        cpu, _, _, _ = _render_stream(data)
        assert isinstance(cpu, go.Figure)
        # Bar values should be 0
        assert list(cpu.data[0].y) == [0]


# ── _render_hpl ──────────────────────────────────────────────────────────

def _make_hpl_data(nodes=None):
    """Create a minimal HPL benchmark result dict."""
    if nodes is None:
        nodes = {
            "node001": {"gflops": 1200.5, "n": 80000, "mem_gb": 256,
                        "elapsed_sec": 120.5, "error": ""},
            "node002": {"gflops": 1150.0, "n": 80000, "mem_gb": 256,
                        "elapsed_sec": 125.3, "error": ""},
        }
    return {"nodes": nodes, "timestamp": "2025-01-15T10:30:00Z",
            "job_id": "67890", "partition": "gpu"}


class TestRenderHpl:
    def test_returns_three_items(self):
        result = _render_hpl(_make_hpl_data())
        assert len(result) == 3

    def test_gflops_fig_is_figure(self):
        gflops_fig, _, _ = _render_hpl(_make_hpl_data())
        assert isinstance(gflops_fig, go.Figure)

    def test_summary_is_div(self):
        _, summary, _ = _render_hpl(_make_hpl_data())
        assert isinstance(summary, html.Div)

    def test_table_is_div(self):
        _, _, table = _render_hpl(_make_hpl_data())
        assert isinstance(table, html.Div)

    def test_none_data_returns_empty(self):
        gfig, summary, table = _render_hpl(None)
        assert isinstance(gfig, go.Figure)
        assert isinstance(summary, html.Div)
        assert isinstance(table, html.Div)

    def test_no_nodes_returns_message(self):
        gfig, summary, table = _render_hpl({"nodes": {}})
        assert isinstance(gfig, go.Figure)

    def test_gflops_bar_chart_has_data(self):
        gfig, _, _ = _render_hpl(_make_hpl_data())
        assert len(gfig.data) == 1
        assert isinstance(gfig.data[0], go.Bar)

    def test_single_node(self):
        data = _make_hpl_data(nodes={
            "solo": {"gflops": 500.0, "n": 40000, "mem_gb": 128, "elapsed_sec": 60}
        })
        gfig, summary, table = _render_hpl(data)
        assert list(gfig.data[0].y) == [500.0]

    def test_error_field_displayed(self):
        data = _make_hpl_data(nodes={
            "n1": {"gflops": 0, "n": 100, "mem_gb": 1, "elapsed_sec": 0,
                   "error": "Out of memory"}
        })
        _, _, table = _render_hpl(data)
        assert isinstance(table, html.Div)


# ── _render_fio ──────────────────────────────────────────────────────────

def _make_fio_data(nodes=None):
    """Create a minimal FIO benchmark result dict."""
    if nodes is None:
        nodes = {
            "node001": {
                "SEQ_WRITE": {"parsed": {"bw_mbs": 1200.5, "iops": 300, "lat_mean_us": 4.5}},
                "SEQ_READ":  {"parsed": {"bw_mbs": 2400.3, "iops": 600, "lat_mean_us": 2.1}},
                "RAND_WRITE": {"parsed": {"bw_mbs": 80.0, "iops": 20000, "lat_mean_us": 50.0}},
                "RAND_READ":  {"parsed": {"bw_mbs": 120.0, "iops": 30000, "lat_mean_us": 33.0}},
            },
        }
    return {"nodes": nodes, "timestamp": "2025-01-15T10:30:00Z", "job_id": "99999"}


class TestRenderFio:
    def test_returns_five_items(self):
        result = _render_fio(_make_fio_data())
        assert len(result) == 5

    def test_seq_fig_is_figure(self):
        seq, _, _, _, _ = _render_fio(_make_fio_data())
        assert isinstance(seq, go.Figure)

    def test_iops_fig_is_figure(self):
        _, iops, _, _, _ = _render_fio(_make_fio_data())
        assert isinstance(iops, go.Figure)

    def test_latency_fig_is_figure(self):
        _, _, lat, _, _ = _render_fio(_make_fio_data())
        assert isinstance(lat, go.Figure)

    def test_summary_is_div(self):
        _, _, _, summary, _ = _render_fio(_make_fio_data())
        assert isinstance(summary, html.Div)

    def test_table_is_div(self):
        _, _, _, _, table = _render_fio(_make_fio_data())
        assert isinstance(table, html.Div)

    def test_none_data_returns_empty(self):
        result = _render_fio(None)
        assert len(result) == 5
        assert isinstance(result[0], go.Figure)

    def test_no_nodes_returns_empty(self):
        result = _render_fio({"nodes": {}})
        assert len(result) == 5

    def test_seq_fig_has_two_traces(self):
        """Should have Seq Write and Seq Read bars."""
        seq, _, _, _, _ = _render_fio(_make_fio_data())
        assert len(seq.data) == 2

    def test_iops_fig_has_two_traces(self):
        """Should have Rand Write and Rand Read IOPS bars."""
        _, iops, _, _, _ = _render_fio(_make_fio_data())
        assert len(iops.data) == 2

    def test_latency_fig_has_four_traces(self):
        """Should have latency bars for all 4 FIO modes."""
        _, _, lat, _, _ = _render_fio(_make_fio_data())
        assert len(lat.data) == 4

    def test_missing_parsed_keys_default_to_zero(self):
        data = _make_fio_data(nodes={"n1": {
            "SEQ_WRITE": {"parsed": {}},
            "SEQ_READ": {"parsed": {}},
            "RAND_WRITE": {"parsed": {}},
            "RAND_READ": {"parsed": {}},
        }})
        result = _render_fio(data)
        assert len(result) == 5

    def test_multiple_nodes(self):
        nodes = {}
        for i in range(5):
            nodes[f"node{i:03d}"] = {
                "SEQ_WRITE": {"parsed": {"bw_mbs": 1000 + i * 100}},
                "SEQ_READ": {"parsed": {"bw_mbs": 2000 + i * 100}},
                "RAND_WRITE": {"parsed": {"iops": 10000 + i * 1000}},
                "RAND_READ": {"parsed": {"iops": 20000 + i * 1000}},
            }
        data = _make_fio_data(nodes=nodes)
        seq, _, _, _, _ = _render_fio(data)
        assert len(seq.data[0].x) == 5


# ── _load_latest ─────────────────────────────────────────────────────────

class TestLoadLatest:
    def test_returns_none_when_no_files(self, tmp_path):
        from unittest.mock import patch
        with patch("callbacks.benchmarking.OUTPUTS_DIR", tmp_path):
            from callbacks.benchmarking import _load_latest
            result = _load_latest("stream")
        assert result is None

    def test_loads_most_recent(self, tmp_path):
        import time
        from unittest.mock import patch

        (tmp_path / "stream_old.json").write_text('{"version": "old"}')
        time.sleep(0.05)
        (tmp_path / "stream_new.json").write_text('{"version": "new"}')
        with patch("callbacks.benchmarking.OUTPUTS_DIR", tmp_path):
            from callbacks.benchmarking import _load_latest
            result = _load_latest("stream")
        assert result["version"] == "new"

    def test_skips_corrupt_files(self, tmp_path):
        import time
        from unittest.mock import patch

        (tmp_path / "hpl_good.json").write_text('{"ok": true}')
        time.sleep(0.05)
        (tmp_path / "hpl_bad.json").write_text("NOT JSON")
        with patch("callbacks.benchmarking.OUTPUTS_DIR", tmp_path):
            from callbacks.benchmarking import _load_latest
            result = _load_latest("hpl")
        # Should fall back to the good file
        assert result == {"ok": True}
