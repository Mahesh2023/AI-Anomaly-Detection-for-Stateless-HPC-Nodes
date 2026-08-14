"""
tests/test_node_compare.py — Tests for node comparison logic.

Tests the helper functions used by the node comparison callbacks
with mock node data structures.
"""

import importlib
import importlib.util
import sys
from pathlib import Path
from unittest.mock import MagicMock

_PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_PROJECT))

# Mock out ``app`` so the @app.callback decorator is a no-op.
_mock_app = MagicMock()
_mock_app.callback = lambda *a, **kw: lambda fn: fn
_app_mod = MagicMock()
_app_mod.app = _mock_app
sys.modules["app"] = _app_mod

# Load the single module file via importlib to bypass callbacks/__init__.py
_spec = importlib.util.spec_from_file_location(
    "callbacks.node_compare",
    str(_PROJECT / "callbacks" / "node_compare.py"),
)
_nc = importlib.util.module_from_spec(_spec)
sys.modules["callbacks.node_compare"] = _nc
_spec.loader.exec_module(_nc)

_extract_flat_fields = _nc._extract_flat_fields
_extract_radar_metrics = _nc._extract_radar_metrics
_safe_float = _nc._safe_float
build_diff_table = _nc.build_diff_table
build_radar_figure = _nc.build_radar_figure


# ── Mock node data ───────────────────────────────────────────────

MOCK_NODE_A = {
    "basic": {
        "node": "node001", "kernel": "5.15.0-91-generic",
        "os": "Ubuntu 22.04", "uptime": "up 3 days",
        "loadavg": "2.15 1.98 1.75", "slurmd_active": "active",
    },
    "cpu": {
        "cpu_count": 128, "model_name": "AMD EPYC 9454",
        "sockets": 2, "cores_per_socket": 32,
        "threads_per_core": 2, "max_mhz": "3810",
        "l3_cache": "256 MiB", "numa_nodes": 2,
    },
    "memory": {"total_gb": 503, "free_gb": 450, "available_gb": 480, "used_pct": 10},
    "network": {"ib_detected": True, "ib_state": "PORT_ACTIVE", "ib_fw_ver": "28.39.1002"},
    "storage": {"total_disks": 2, "total_capacity": "4.4T", "used_pct": 25},
    "time_sync": {"stratum": 3, "last_offset": "+0.000003", "leap_status": "Normal"},
    "flags": [],
    "state": "OK",
}

MOCK_NODE_B = {
    "basic": {
        "node": "node002", "kernel": "5.15.0-91-generic",
        "os": "Ubuntu 22.04", "uptime": "up 1 week",
        "loadavg": "64.5 60.1 58.3", "slurmd_active": "inactive",
    },
    "cpu": {
        "cpu_count": 128, "model_name": "AMD EPYC 9454",
        "sockets": 2, "cores_per_socket": 32,
        "threads_per_core": 2, "max_mhz": "3810",
        "l3_cache": "256 MiB", "numa_nodes": 2,
    },
    "memory": {"total_gb": 503, "free_gb": 200, "available_gb": 300, "used_pct": 60},
    "network": {"ib_detected": True, "ib_state": "DOWN", "ib_fw_ver": "28.39.1002"},
    "storage": {"total_disks": 2, "total_capacity": "4.4T", "used_pct": 75},
    "time_sync": {"stratum": 3, "last_offset": "+15.000", "leap_status": "Normal"},
    "flags": ["slurmd!=active", "net_link_down"],
    "state": "WARN",
}


# ── Tests ────────────────────────────────────────────────────────


class TestSafeFloat:
    def test_valid_number(self):
        assert _safe_float("3.14") == 3.14

    def test_integer(self):
        assert _safe_float(42) == 42.0

    def test_invalid_returns_default(self):
        assert _safe_float("N/A") == 0.0

    def test_none_returns_default(self):
        assert _safe_float(None) == 0.0

    def test_custom_default(self):
        assert _safe_float("bad", default=-1.0) == -1.0


class TestExtractFlatFields:
    def test_returns_dict(self):
        fields = _extract_flat_fields(MOCK_NODE_A)
        assert isinstance(fields, dict)

    def test_contains_basic_fields(self):
        fields = _extract_flat_fields(MOCK_NODE_A)
        assert "basic.kernel" in fields
        assert fields["basic.kernel"] == "5.15.0-91-generic"

    def test_contains_cpu_fields(self):
        fields = _extract_flat_fields(MOCK_NODE_A)
        assert "cpu.cpu_count" in fields
        assert fields["cpu.cpu_count"] == "128"

    def test_handles_empty_node(self):
        fields = _extract_flat_fields({})
        assert isinstance(fields, dict)
        assert fields.get("basic.node") == ""


class TestExtractRadarMetrics:
    def test_returns_numeric_values(self):
        metrics = _extract_radar_metrics(MOCK_NODE_A)
        assert all(isinstance(v, float) for v in metrics.values())

    def test_cpu_count_extracted(self):
        metrics = _extract_radar_metrics(MOCK_NODE_A)
        assert metrics["CPU Count"] == 128.0

    def test_memory_extracted(self):
        metrics = _extract_radar_metrics(MOCK_NODE_A)
        assert metrics["Memory (GB)"] == 503.0

    def test_load_avg_parsed(self):
        metrics = _extract_radar_metrics(MOCK_NODE_A)
        assert metrics["Load Avg"] == 2.15

    def test_ib_active_score(self):
        metrics_a = _extract_radar_metrics(MOCK_NODE_A)
        metrics_b = _extract_radar_metrics(MOCK_NODE_B)
        assert metrics_a["IB Active"] == 1.0
        assert metrics_b["IB Active"] == 0.0


class TestBuildRadarFigure:
    def test_returns_figure(self):
        m_a = _extract_radar_metrics(MOCK_NODE_A)
        m_b = _extract_radar_metrics(MOCK_NODE_B)
        fig = build_radar_figure(m_a, m_b, "Node A", "Node B")
        assert len(fig.data) == 2

    def test_trace_names(self):
        m_a = _extract_radar_metrics(MOCK_NODE_A)
        m_b = _extract_radar_metrics(MOCK_NODE_B)
        fig = build_radar_figure(m_a, m_b, "n001", "n002")
        assert fig.data[0].name == "n001"
        assert fig.data[1].name == "n002"


class TestBuildDiffTable:
    def test_returns_div(self):
        fields_a = _extract_flat_fields(MOCK_NODE_A)
        fields_b = _extract_flat_fields(MOCK_NODE_B)
        table = build_diff_table(fields_a, fields_b, "n001", "n002")
        assert table is not None

    def test_detects_matching_fields(self):
        fields_a = _extract_flat_fields(MOCK_NODE_A)
        fields_b = _extract_flat_fields(MOCK_NODE_B)
        # Kernel is the same in both
        assert fields_a["basic.kernel"] == fields_b["basic.kernel"]

    def test_detects_differing_fields(self):
        fields_a = _extract_flat_fields(MOCK_NODE_A)
        fields_b = _extract_flat_fields(MOCK_NODE_B)
        # slurmd_active differs
        assert fields_a["basic.slurmd_active"] != fields_b["basic.slurmd_active"]
