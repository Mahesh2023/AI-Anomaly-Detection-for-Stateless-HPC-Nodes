"""Tests for ``data/gpu_info.py`` — GPU summary via provider abstraction.

Mocks the provider factory so no real cluster or SSH is needed.
"""
from __future__ import annotations

from unittest import mock

import pytest

# ── _query_via_provider ───────────────────────────────────────────────────


class TestQueryViaProvider:
    """Verify _query_via_provider delegates to the active provider."""

    def test_success(self):
        from data.gpu_info import _query_via_provider

        fake_summary = {
            "gpu_model": "NVIDIA H100",
            "gpu_count": 4,
            "gpu_memory": "80 GiB",
            "driver_version": "550.54.15",
            "source": "nvidia-smi",
        }
        fake_provider = mock.MagicMock()
        fake_provider.get_gpu_summary.return_value = fake_summary

        with mock.patch(
            "providers.factory.get_provider", return_value=fake_provider
        ):
            result = _query_via_provider()

        assert result == fake_summary
        fake_provider.get_gpu_summary.assert_called_once()

    def test_raises_on_unavailable_data(self):
        from data.gpu_info import _query_via_provider

        fake_provider = mock.MagicMock()
        fake_provider.name = "Standalone"
        fake_provider.get_gpu_summary.return_value = {
            "gpu_model": "Unknown",
            "gpu_count": 0,
            "gpu_memory": "N/A",
            "driver_version": "N/A",
            "source": "unavailable",
        }

        with mock.patch(
            "providers.factory.get_provider", return_value=fake_provider
        ), pytest.raises(RuntimeError, match="no GPU data"):
            _query_via_provider()

    def test_raises_on_zero_count(self):
        from data.gpu_info import _query_via_provider

        fake_provider = mock.MagicMock()
        fake_provider.name = "Test"
        fake_provider.get_gpu_summary.return_value = {
            "gpu_model": "NVIDIA H100",
            "gpu_count": 0,
            "gpu_memory": "N/A",
            "driver_version": "N/A",
            "source": "nvidia-smi",
        }

        with mock.patch(
            "providers.factory.get_provider", return_value=fake_provider
        ), pytest.raises(RuntimeError, match="no GPU data"):
            _query_via_provider()


# ── get_gpu_summary (cached entry-point) ──────────────────────────────────


class TestGetGpuSummary:
    """Verify the cached public API."""

    def setup_method(self):
        """Clear the cache before each test."""
        from data.gpu_info import get_gpu_summary
        if hasattr(get_gpu_summary, "cache_clear"):
            get_gpu_summary.cache_clear()

    def test_returns_provider_data(self):
        from data.gpu_info import get_gpu_summary

        expected = {
            "gpu_model": "NVIDIA A100 80GB",
            "gpu_count": 8,
            "gpu_memory": "80 GiB",
            "driver_version": "535.129.03",
            "source": "nvidia-smi",
        }
        with mock.patch(
            "data.gpu_info._query_via_provider", return_value=expected
        ):
            result = get_gpu_summary()

        assert result["gpu_model"] == "NVIDIA A100 80GB"
        assert result["gpu_count"] == 8
        assert result["source"] == "nvidia-smi"

    def test_falls_back_to_stub(self):
        from data.gpu_info import get_gpu_summary

        with mock.patch(
            "data.gpu_info._query_via_provider",
            side_effect=RuntimeError("no SSH"),
        ):
            result = get_gpu_summary()

        assert result["source"] == "stub"
        assert result["gpu_count"] == 0
        assert "provider unavailable" in result["gpu_model"].lower() or result["gpu_model"].startswith("Unknown")

    def test_stub_data_keys(self):
        from data.gpu_info import _STUB_GPU_INFO

        expected_keys = {"gpu_model", "gpu_count", "gpu_memory", "driver_version", "source"}
        assert set(_STUB_GPU_INFO.keys()) == expected_keys

    def test_no_old_slurm_import(self):
        """Ensure the refactored module no longer imports from benchmarks._slurm."""
        import importlib


        source = importlib.util.find_spec("data.gpu_info")
        assert source is not None
        # Read the actual source file
        with open(source.origin) as f:
            content = f.read()
        assert "from benchmarks._slurm" not in content
        assert "run_ssh" not in content
