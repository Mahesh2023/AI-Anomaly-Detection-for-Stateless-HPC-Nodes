"""
Tests for callbacks/comparison.py — pure helper functions for benchmark comparison.
"""

import json
from unittest.mock import patch

from callbacks.comparison import (
    _compute_deltas,
    _extract_metrics,
    _load_run,
    _safe_float,
)

# ── _safe_float tests ────────────────────────────────────────────────────

class TestSafeFloat:
    """Test the _safe_float helper for robust numeric conversion."""

    def test_int_value(self):
        assert _safe_float(42) == 42.0

    def test_float_value(self):
        assert _safe_float(3.14) == 3.14

    def test_string_numeric(self):
        assert _safe_float("99.5") == 99.5

    def test_string_integer(self):
        assert _safe_float("100") == 100.0

    def test_none_returns_zero(self):
        assert _safe_float(None) == 0.0

    def test_empty_string_returns_zero(self):
        assert _safe_float("") == 0.0

    def test_non_numeric_string_returns_zero(self):
        assert _safe_float("abc") == 0.0

    def test_negative_value(self):
        assert _safe_float(-5.5) == -5.5

    def test_zero(self):
        assert _safe_float(0) == 0.0

    def test_large_number(self):
        assert _safe_float(1e15) == 1e15

    def test_bool_true(self):
        # bool is subclass of int in Python
        assert _safe_float(True) == 1.0

    def test_list_returns_zero(self):
        assert _safe_float([1, 2]) == 0.0

    def test_dict_returns_zero(self):
        assert _safe_float({"a": 1}) == 0.0


# ── _extract_metrics tests ───────────────────────────────────────────────

class TestExtractMetrics:
    """Test per-node metric extraction for different benchmark types."""

    def test_stress_metrics(self):
        data = {
            "nodes": {
                "node1": {
                    "CPU_BENCH": {
                        "parsed": {"cpu_elapsed_ms": 4200, "single_core_ms": 850},
                    },
                    "DISK_BENCH": {
                        "parsed": {
                            "seq_write_mbps": 1200.5,
                            "seq_read_mbps": 2400.3,
                            "random_4k_iops": 85000,
                        },
                    },
                    "MEM_BENCH": {
                        "parsed": {"mem_512mb_throughput_ms": 320},
                    },
                },
            },
        }
        result = _extract_metrics(data, "stress")
        assert "node1" in result
        assert result["node1"]["CPU Multi-core (ms)"] == 4200.0
        assert result["node1"]["CPU Single-core (ms)"] == 850.0
        assert result["node1"]["Disk Write (MB/s)"] == 1200.5
        assert result["node1"]["Disk Read (MB/s)"] == 2400.3
        assert result["node1"]["Disk 4K IOPS"] == 85000.0
        assert result["node1"]["Memory 512MB (ms)"] == 320.0

    def test_stress_missing_sections(self):
        data = {"nodes": {"node1": {}}}
        result = _extract_metrics(data, "stress")
        assert "node1" in result
        # All metrics default to 0.0
        for val in result["node1"].values():
            assert val == 0.0

    def test_stream_metrics(self):
        data = {
            "nodes": {
                "node1": {
                    "cpu": {
                        "copy_mbs": 50000,
                        "scale_mbs": 48000,
                        "add_mbs": 52000,
                        "triad_mbs": 51000,
                    },
                    "gpu_triad_gbs": 1200,
                },
            },
        }
        result = _extract_metrics(data, "stream")
        assert result["node1"]["Copy (MB/s)"] == 50000.0
        assert result["node1"]["Scale (MB/s)"] == 48000.0
        assert result["node1"]["Add (MB/s)"] == 52000.0
        assert result["node1"]["Triad (MB/s)"] == 51000.0
        assert result["node1"]["GPU Triad (GB/s)"] == 1200.0

    def test_stream_cpu_kernels_override(self):
        """cpu_kernels keys take priority over nested cpu dict."""
        data = {
            "nodes": {
                "node1": {
                    "cpu": {"copy_mbs": 100},
                    "cpu_kernels": {"Copy": 9999},
                },
            },
        }
        result = _extract_metrics(data, "stream")
        assert result["node1"]["Copy (MB/s)"] == 9999.0

    def test_hpl_metrics(self):
        data = {
            "nodes": {
                "node1": {"gflops": 2500.0, "n": 40000, "elapsed_sec": 120.5},
            },
        }
        result = _extract_metrics(data, "hpl")
        assert result["node1"]["GFlops"] == 2500.0
        assert result["node1"]["N (problem size)"] == 40000.0
        assert result["node1"]["Elapsed (s)"] == 120.5

    def test_unknown_bench_type_returns_empty(self):
        data = {"nodes": {"node1": {"some_data": 42}}}
        result = _extract_metrics(data, "unknown_type")
        assert result == {}

    def test_empty_nodes_returns_empty(self):
        data = {"nodes": {}}
        result = _extract_metrics(data, "stress")
        assert result == {}

    def test_no_nodes_key_returns_empty(self):
        data = {}
        result = _extract_metrics(data, "stress")
        assert result == {}

    def test_multiple_nodes_stress(self):
        data = {
            "nodes": {
                "node1": {
                    "CPU_BENCH": {"parsed": {"cpu_elapsed_ms": 100}},
                    "DISK_BENCH": {},
                    "MEM_BENCH": {},
                },
                "node2": {
                    "CPU_BENCH": {"parsed": {"cpu_elapsed_ms": 200}},
                    "DISK_BENCH": {},
                    "MEM_BENCH": {},
                },
            },
        }
        result = _extract_metrics(data, "stress")
        assert len(result) == 2
        assert result["node1"]["CPU Multi-core (ms)"] == 100.0
        assert result["node2"]["CPU Multi-core (ms)"] == 200.0


# ── _compute_deltas tests ────────────────────────────────────────────────

class TestComputeDeltas:
    """Test delta computation between two benchmark runs."""

    def test_basic_deltas(self):
        ma = {"node1": {"CPU (ms)": 100.0, "Mem (MB/s)": 200.0}}
        mb = {"node1": {"CPU (ms)": 110.0, "Mem (MB/s)": 180.0}}
        rows = _compute_deltas(ma, mb)
        assert len(rows) == 2

        cpu_row = next(r for r in rows if r["Metric"] == "CPU (ms)")
        assert cpu_row["Run A"] == 100.0
        assert cpu_row["Run B"] == 110.0
        assert cpu_row["Delta"] == 10.0
        assert cpu_row["% Change"] == 10.0

        mem_row = next(r for r in rows if r["Metric"] == "Mem (MB/s)")
        assert mem_row["Delta"] == -20.0
        assert mem_row["% Change"] == -10.0

    def test_zero_base_no_division_error(self):
        ma = {"node1": {"Metric A": 0.0}}
        mb = {"node1": {"Metric A": 50.0}}
        rows = _compute_deltas(ma, mb)
        assert len(rows) == 1
        assert rows[0]["% Change"] == 0  # 0 / 0 → 0

    def test_empty_inputs(self):
        rows = _compute_deltas({}, {})
        assert rows == []

    def test_node_in_a_not_in_b(self):
        ma = {"node1": {"Metric": 100.0}}
        mb = {}
        rows = _compute_deltas(ma, mb)
        assert len(rows) == 1
        assert rows[0]["Run A"] == 100.0
        assert rows[0]["Run B"] == 0  # missing → 0

    def test_node_in_b_not_in_a(self):
        ma = {}
        mb = {"node1": {"Metric": 50.0}}
        rows = _compute_deltas(ma, mb)
        assert len(rows) == 1
        assert rows[0]["Run A"] == 0
        assert rows[0]["Run B"] == 50.0

    def test_multi_node_multi_metric(self):
        ma = {
            "node1": {"M1": 10.0, "M2": 20.0},
            "node2": {"M1": 30.0},
        }
        mb = {
            "node1": {"M1": 15.0, "M2": 25.0},
            "node2": {"M1": 27.0},
        }
        rows = _compute_deltas(ma, mb)
        assert len(rows) == 3
        # Rows should be sorted by node then metric
        nodes = [r["Node"] for r in rows]
        assert nodes == sorted(nodes)

    def test_identical_runs_zero_delta(self):
        ma = {"node1": {"Metric": 100.0}}
        mb = {"node1": {"Metric": 100.0}}
        rows = _compute_deltas(ma, mb)
        assert rows[0]["Delta"] == 0.0
        assert rows[0]["% Change"] == 0.0

    def test_delta_values_are_rounded(self):
        ma = {"node1": {"Metric": 3.0}}
        mb = {"node1": {"Metric": 4.0}}
        rows = _compute_deltas(ma, mb)
        assert rows[0]["Delta"] == 1.0
        assert rows[0]["% Change"] == 33.3  # 1/3*100 rounded to 1 decimal


# ── _load_run tests ──────────────────────────────────────────────────────

class TestLoadRun:
    """Test _load_run with filesystem and path traversal checks."""

    def test_load_valid_file(self, tmp_path):
        data = {"job_id": "999", "nodes": {}}
        fpath = tmp_path / "test_run.json"
        fpath.write_text(json.dumps(data))

        with patch("callbacks.comparison._SAFE_OUTPUT_DIR", str(tmp_path)):
            result = _load_run(str(fpath))
        assert result == data

    def test_load_nonexistent_file(self):
        result = _load_run("/nonexistent/path/file.json")
        assert result is None

    def test_path_traversal_blocked(self, tmp_path):
        """Paths outside OUTPUTS_DIR should be blocked."""
        safe_dir = tmp_path / "safe"
        safe_dir.mkdir()
        evil_file = tmp_path / "evil.json"
        evil_file.write_text('{"pwned": true}')

        with patch("callbacks.comparison._SAFE_OUTPUT_DIR", str(safe_dir)):
            result = _load_run(str(evil_file))
        assert result is None

    def test_load_invalid_json(self, tmp_path):
        fpath = tmp_path / "bad.json"
        fpath.write_text("not valid json {{{")

        with patch("callbacks.comparison._SAFE_OUTPUT_DIR", str(tmp_path)):
            result = _load_run(str(fpath))
        assert result is None
