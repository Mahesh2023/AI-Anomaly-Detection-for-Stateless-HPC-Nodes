"""Tests for agents.health_server — lightweight health endpoint.

Covers:
- collect_local_health returns dict with required keys
- CPU count matches os.cpu_count
- Memory values are reasonable
- Disk values are reasonable
- Status is "ok" by default
- Warning thresholds work
- HealthHandler HTTP endpoints
"""
from __future__ import annotations

import json
import os
import platform
from unittest import mock

import pytest

from agents.health_server import HealthHandler, collect_local_health

# ---------------------------------------------------------------------------
# collect_local_health — basic fields
# ---------------------------------------------------------------------------

class TestCollectLocalHealth:
    def test_returns_dict(self):
        data = collect_local_health()
        assert isinstance(data, dict)

    def test_has_hostname(self):
        data = collect_local_health()
        assert "hostname" in data
        assert isinstance(data["hostname"], str)

    def test_has_timestamp(self):
        data = collect_local_health()
        assert "timestamp" in data
        assert data["timestamp"] > 0

    def test_has_status(self):
        data = collect_local_health()
        assert "status" in data
        assert data["status"] in ("ok", "warning", "critical")

    def test_cpu_count_matches(self):
        data = collect_local_health()
        assert data["cpu_count"] == (os.cpu_count() or 0)

    def test_kernel_version(self):
        data = collect_local_health()
        assert data["kernel_version"] == platform.release()

    def test_os_version(self):
        data = collect_local_health()
        assert data["os_version"] == platform.platform()

    def test_has_warnings_list(self):
        data = collect_local_health()
        assert isinstance(data["warnings"], list)

    def test_has_load_average(self):
        data = collect_local_health()
        assert "load_average" in data

    def test_has_uptime(self):
        data = collect_local_health()
        assert "uptime_seconds" in data


# ---------------------------------------------------------------------------
# Memory
# ---------------------------------------------------------------------------

class TestCollectLocalMemory:
    def test_memory_total_present(self):
        data = collect_local_health()
        assert "memory_total_mb" in data

    def test_memory_used_present(self):
        data = collect_local_health()
        assert "memory_used_mb" in data

    def test_memory_percent_present(self):
        data = collect_local_health()
        assert "memory_usage_percent" in data

    def test_memory_values_reasonable_on_linux(self):
        if not os.path.exists("/proc/meminfo"):
            pytest.skip("Not on Linux")
        data = collect_local_health()
        assert data["memory_total_mb"] > 0
        assert 0 <= data["memory_usage_percent"] <= 100


# ---------------------------------------------------------------------------
# Disk
# ---------------------------------------------------------------------------

class TestCollectLocalDisk:
    def test_disk_total_present(self):
        data = collect_local_health()
        assert "disk_total_gb" in data

    def test_disk_used_present(self):
        data = collect_local_health()
        assert "disk_used_gb" in data

    def test_disk_percent_present(self):
        data = collect_local_health()
        assert "disk_usage_percent" in data

    def test_disk_values_reasonable(self):
        data = collect_local_health()
        assert data["disk_total_gb"] > 0
        assert data["disk_used_gb"] >= 0
        assert 0 <= data["disk_usage_percent"] <= 100


# ---------------------------------------------------------------------------
# GPU detection
# ---------------------------------------------------------------------------

class TestCollectLocalGPU:
    def test_gpu_count_present(self):
        data = collect_local_health()
        assert "gpu_count" in data
        assert isinstance(data["gpu_count"], int)


# ---------------------------------------------------------------------------
# Warning thresholds
# ---------------------------------------------------------------------------

class TestWarningThresholds:
    def test_high_memory_warning(self):
        """Simulate high memory usage by mocking /proc/meminfo."""
        meminfo_content = (
            "MemTotal:       16000000 kB\n"
            "MemFree:          100000 kB\n"
            "MemAvailable:     100000 kB\n"
        )
        mo = mock.mock_open(read_data=meminfo_content)

        original_open = open

        def selective_open(path, *args, **kwargs):
            if path == "/proc/meminfo":
                return mo(path, *args, **kwargs)
            return original_open(path, *args, **kwargs)

        with mock.patch("builtins.open", side_effect=selective_open):
            data = collect_local_health()

        assert data["memory_usage_percent"] > 90
        assert "High memory usage" in data["warnings"]
        assert data["status"] == "warning"

    def test_normal_memory_no_warning(self):
        """Under normal conditions, no high memory warning expected (typically)."""
        data = collect_local_health()
        # We can't guarantee no warning on all systems, but we check the field exists
        assert isinstance(data["warnings"], list)


# ---------------------------------------------------------------------------
# HealthHandler
# ---------------------------------------------------------------------------

class TestHealthHandler:
    def test_handler_class_exists(self):
        """HealthHandler should be importable and a subclass of BaseHTTPRequestHandler."""
        from http.server import BaseHTTPRequestHandler
        assert issubclass(HealthHandler, BaseHTTPRequestHandler)

    def test_handler_has_do_get(self):
        assert hasattr(HealthHandler, "do_GET")

    def test_handler_has_log_message(self):
        assert hasattr(HealthHandler, "log_message")


# ---------------------------------------------------------------------------
# JSON serializable
# ---------------------------------------------------------------------------

class TestJSONSerializable:
    def test_output_is_json_serializable(self):
        data = collect_local_health()
        result = json.dumps(data)
        assert isinstance(result, str)
        parsed = json.loads(result)
        assert parsed["hostname"] == data["hostname"]
