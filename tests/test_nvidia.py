"""
Tests for NVIDIA GPU monitoring helpers.

Covers:
- data/gpu_info.py   — get_gpu_summary(), _query_nvidia_smi()
- data/nvidia_history.py — get_benchmark_history(), get_latest_per_type()
"""

import json
import os
import time
from unittest.mock import patch

import pytest

# =====================================================================
# data/gpu_info.py tests
# =====================================================================


class TestQueryViaProvider:
    """Tests for the provider-based GPU query."""

    def test_returns_provider_gpu_summary(self):
        """Successful provider query returns nvidia-smi data."""
        from unittest.mock import MagicMock

        from data.gpu_info import _query_via_provider

        fake_provider = MagicMock()
        fake_provider.name = "SLURM (test)"
        fake_provider.get_gpu_summary.return_value = {
            "gpu_model": "NVIDIA H100 80GB HBM3",
            "gpu_count": 1,
            "gpu_memory": "80 GiB",
            "driver_version": "550.54.15",
            "source": "nvidia-smi",
        }

        with patch("providers.factory.get_provider", return_value=fake_provider):
            result = _query_via_provider()

        assert result["gpu_model"] == "NVIDIA H100 80GB HBM3"
        assert result["gpu_count"] == 1
        assert "GiB" in result["gpu_memory"]
        assert result["driver_version"] == "550.54.15"
        assert result["source"] == "nvidia-smi"
        fake_provider.get_gpu_summary.assert_called_once()

    def test_multi_gpu_provider(self):
        """Provider returning multi-GPU data."""
        from unittest.mock import MagicMock

        from data.gpu_info import _query_via_provider

        fake_provider = MagicMock()
        fake_provider.name = "SLURM (test)"
        fake_provider.get_gpu_summary.return_value = {
            "gpu_model": "NVIDIA A100-SXM4-80GB",
            "gpu_count": 4,
            "gpu_memory": "80 GiB",
            "driver_version": "535.129.03",
            "source": "nvidia-smi",
        }

        with patch("providers.factory.get_provider", return_value=fake_provider):
            result = _query_via_provider()

        assert result["gpu_model"] == "NVIDIA A100-SXM4-80GB"
        assert result["gpu_count"] == 4
        assert result["driver_version"] == "535.129.03"

    def test_unavailable_source_raises(self):
        """Provider returning 'unavailable' source raises RuntimeError."""
        from unittest.mock import MagicMock

        from data.gpu_info import _query_via_provider

        fake_provider = MagicMock()
        fake_provider.name = "Standalone"
        fake_provider.get_gpu_summary.return_value = {
            "gpu_model": "Unknown",
            "gpu_count": 0,
            "gpu_memory": "N/A",
            "driver_version": "N/A",
            "source": "unavailable",
        }

        with patch("providers.factory.get_provider", return_value=fake_provider), \
                pytest.raises(RuntimeError, match="no GPU data"):
            _query_via_provider()

    def test_zero_count_raises(self):
        """Provider returning zero GPU count raises RuntimeError."""
        from unittest.mock import MagicMock

        from data.gpu_info import _query_via_provider

        fake_provider = MagicMock()
        fake_provider.name = "Test"
        fake_provider.get_gpu_summary.return_value = {
            "gpu_model": "NVIDIA H100",
            "gpu_count": 0,
            "gpu_memory": "N/A",
            "driver_version": "N/A",
            "source": "nvidia-smi",
        }

        with patch("providers.factory.get_provider", return_value=fake_provider), \
                pytest.raises(RuntimeError, match="no GPU data"):
            _query_via_provider()


class TestGetGpuSummary:
    """Tests for the cached get_gpu_summary() wrapper."""

    def test_returns_valid_data_on_ssh_success(self):
        """Successful provider → returns nvidia-smi data with source='nvidia-smi'."""
        from data.gpu_info import get_gpu_summary

        with patch("data.gpu_info._query_via_provider",
                    return_value={
                        "gpu_model": "NVIDIA H100",
                        "gpu_count": 8,
                        "gpu_memory": "80 GiB",
                        "driver_version": "550.54.15",
                        "source": "nvidia-smi",
                    }):
            # Clear any existing cache
            if hasattr(get_gpu_summary, 'cache_clear'):
                get_gpu_summary.cache_clear()
            result = get_gpu_summary()

        assert result["source"] == "nvidia-smi"
        assert result["gpu_model"] == "NVIDIA H100"
        assert result["gpu_count"] == 8

    def test_returns_stub_on_ssh_failure(self):
        """Failed provider → falls back to stub data."""
        from data.gpu_info import get_gpu_summary

        with patch("data.gpu_info._query_via_provider",
                    side_effect=RuntimeError("Provider unreachable")):
            if hasattr(get_gpu_summary, 'cache_clear'):
                get_gpu_summary.cache_clear()
            result = get_gpu_summary()

        assert result["source"] == "stub"
        assert result["gpu_count"] == 0

    def test_stub_keys_match_normal_keys(self):
        """Stub data has the same keys as real data."""
        from data.gpu_info import _STUB_GPU_INFO

        expected_keys = {"gpu_model", "gpu_count", "gpu_memory",
                         "driver_version", "source"}
        assert set(_STUB_GPU_INFO.keys()) == expected_keys


# =====================================================================
# data/nvidia_history.py tests
# =====================================================================


@pytest.fixture
def nvidia_outputs_dir(tmp_path):
    """Create a temp outputs dir with sample nvidia_*.json benchmark files."""
    out = tmp_path / "outputs"
    out.mkdir()

    # HPL results (3 files)
    for i, gf in enumerate([1200.5, 1350.2, 1100.0]):
        data = {
            "benchmark": "nvidia_hpl",
            "gflops": gf,
            "job_id": str(10000 + i),
            "timestamp": f"2025-06-{10 + i}T12:00:00Z",
        }
        p = out / f"nvidia_hpl_job{10000 + i}.json"
        p.write_text(json.dumps(data))
        # Stagger mtimes so sorting is deterministic
        os.utime(p, (1749600000 + i * 100, 1749600000 + i * 100))

    # STREAM result (1 file)
    stream_data = {
        "benchmark": "nvidia_stream",
        "triad_mbps": 25000.0,
        "job_id": "20001",
    }
    p = out / "nvidia_stream_job20001.json"
    p.write_text(json.dumps(stream_data))
    os.utime(p, (1749700000, 1749700000))

    # NCCL results (2 files)
    for i in range(2):
        nccl_data = {
            "benchmark": "nvidia_nccl",
            "operation": "allreduce",
            "job_id": str(30000 + i),
        }
        p = out / f"nvidia_nccl_job{30000 + i}.json"
        p.write_text(json.dumps(nccl_data))
        os.utime(p, (1749800000 + i * 100, 1749800000 + i * 100))

    # latest_ symlink-style file (should be skipped)
    latest = out / "latest_nvidia_hpl.json"
    latest.write_text(json.dumps({"benchmark": "nvidia_hpl", "gflops": 1350.2}))

    # Non-nvidia JSON (should be ignored)
    other = out / "health_10001.json"
    other.write_text(json.dumps({"nodes": []}))

    return out


class TestGetBenchmarkHistory:
    """Tests for get_benchmark_history()."""

    def test_groups_by_type(self, nvidia_outputs_dir):
        from data.nvidia_history import get_benchmark_history

        result = get_benchmark_history(outputs_dir=nvidia_outputs_dir)

        assert "hpl" in result
        assert "stream" in result
        assert "nccl" in result
        # health file should NOT be included
        assert "health" not in result

    def test_correct_counts(self, nvidia_outputs_dir):
        from data.nvidia_history import get_benchmark_history

        result = get_benchmark_history(outputs_dir=nvidia_outputs_dir,
                                       max_per_type=10)

        assert len(result["hpl"]) == 3
        assert len(result["stream"]) == 1
        assert len(result["nccl"]) == 2

    def test_sorted_newest_first(self, nvidia_outputs_dir):
        from data.nvidia_history import get_benchmark_history

        result = get_benchmark_history(outputs_dir=nvidia_outputs_dir)

        hpl = result["hpl"]
        # mtimes should be descending
        for i in range(len(hpl) - 1):
            assert hpl[i]["_mtime"] >= hpl[i + 1]["_mtime"]

    def test_max_per_type_limit(self, nvidia_outputs_dir):
        from data.nvidia_history import get_benchmark_history

        result = get_benchmark_history(outputs_dir=nvidia_outputs_dir,
                                       max_per_type=2)

        assert len(result["hpl"]) == 2

    def test_skips_latest_files(self, nvidia_outputs_dir):
        from data.nvidia_history import get_benchmark_history

        result = get_benchmark_history(outputs_dir=nvidia_outputs_dir)

        # The latest_nvidia_hpl.json should not appear
        for entry in result.get("hpl", []):
            assert not entry["_filename"].startswith("latest_")

    def test_empty_dir(self, tmp_path):
        from data.nvidia_history import get_benchmark_history

        empty = tmp_path / "empty_outputs"
        empty.mkdir()
        result = get_benchmark_history(outputs_dir=empty)
        assert result == {}

    def test_nonexistent_dir(self, tmp_path):
        from data.nvidia_history import get_benchmark_history

        result = get_benchmark_history(outputs_dir=tmp_path / "no_such_dir")
        assert result == {}

    def test_augments_with_filename_and_mtime(self, nvidia_outputs_dir):
        from data.nvidia_history import get_benchmark_history

        result = get_benchmark_history(outputs_dir=nvidia_outputs_dir)

        for _bench_type, entries in result.items():
            for entry in entries:
                assert "_filename" in entry
                assert "_mtime" in entry
                assert isinstance(entry["_mtime"], float)

    def test_corrupt_json_skipped(self, nvidia_outputs_dir):
        """Malformed JSON files are silently skipped."""
        from data.nvidia_history import get_benchmark_history

        bad = nvidia_outputs_dir / "nvidia_hpl_bad.json"
        bad.write_text("{invalid json")

        result = get_benchmark_history(outputs_dir=nvidia_outputs_dir)
        # The 3 valid HPL files should still be there
        assert len(result["hpl"]) == 3


class TestGetLatestPerType:
    """Tests for get_latest_per_type()."""

    def test_returns_single_per_type(self, nvidia_outputs_dir):
        from data.nvidia_history import get_latest_per_type

        result = get_latest_per_type(outputs_dir=nvidia_outputs_dir)

        assert "hpl" in result
        assert "stream" in result
        assert "nccl" in result
        # Each value is a single dict, not a list
        assert isinstance(result["hpl"], dict)

    def test_returns_newest(self, nvidia_outputs_dir):
        from data.nvidia_history import get_latest_per_type

        result = get_latest_per_type(outputs_dir=nvidia_outputs_dir)

        # The newest HPL has gflops 1100.0 (job10002 — highest mtime)
        # Actually based on how we set mtimes, job10002 has the highest mtime
        hpl = result["hpl"]
        assert hpl["job_id"] == "10002"


class TestClassify:
    """Tests for the _classify helper."""

    def test_hpl_prefix(self):
        from data.nvidia_history import _classify
        assert _classify("nvidia_hpl_job123.json") == "hpl"

    def test_hpl_mxp_prefix(self):
        """nvidia_hpl_mxp should classify as hplmxp, not hpl."""
        from data.nvidia_history import _classify
        assert _classify("nvidia_hpl_mxp_job456.json") == "hplmxp"

    def test_stream_prefix(self):
        from data.nvidia_history import _classify
        assert _classify("nvidia_stream_job789.json") == "stream"

    def test_nccl_prefix(self):
        from data.nvidia_history import _classify
        assert _classify("nvidia_nccl_job100.json") == "nccl"

    def test_osu_prefix(self):
        from data.nvidia_history import _classify
        assert _classify("nvidia_osu_allreduce.json") == "osu"

    def test_hpcg_prefix(self):
        from data.nvidia_history import _classify
        assert _classify("nvidia_hpcg_20250611.json") == "hpcg"

    def test_non_nvidia_returns_none(self):
        from data.nvidia_history import _classify
        assert _classify("health_10001.json") is None

    def test_latest_file_classifies(self):
        """latest_ files should be caught by caller, but _classify itself
        should still identify the benchmark type."""
        from data.nvidia_history import _classify
        # latest_nvidia_hpl.json — stem is "latest_nvidia_hpl" which doesn't
        # start with nvidia_, so it should return None
        assert _classify("latest_nvidia_hpl.json") is None


# =====================================================================
# Callbacks module: helper function tests (no Dash app required)
# =====================================================================


class TestFormatElapsed:
    """Test the _format_elapsed helper from callbacks."""

    def test_recent_start(self):
        from callbacks.nvidia_benchmarks import _format_elapsed
        # 65 seconds ago
        started = time.monotonic() - 65
        result = _format_elapsed(started)
        assert result == "1:05"

    def test_none_input(self):
        from callbacks.nvidia_benchmarks import _format_elapsed
        assert _format_elapsed(None) == ""

    def test_hours(self):
        from callbacks.nvidia_benchmarks import _format_elapsed
        started = time.monotonic() - 3723  # 1h 2m 3s
        result = _format_elapsed(started)
        assert result == "1:02:03"

    def test_zero_seconds(self):
        from callbacks.nvidia_benchmarks import _format_elapsed
        result = _format_elapsed(time.monotonic())
        assert result == "0:00"
