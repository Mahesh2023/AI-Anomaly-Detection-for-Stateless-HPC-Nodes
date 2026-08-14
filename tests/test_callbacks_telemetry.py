"""
Tests for the MARCE Telemetry tab — engine_setup, layout, callbacks.
"""
from __future__ import annotations

import time
from typing import Any

import plotly.graph_objs as go
import pytest

from callbacks.telemetry import (
    _build_category_chart,
    _build_collector_cards,
    _build_registry_chart,
    _format_ago,
    _get_telemetry_data,
    update_telemetry_panels,
)

# ── Fixtures ──────────────────────────────────────────────────────────────

@pytest.fixture()
def empty_snap() -> dict[str, Any]:
    return {}


@pytest.fixture()
def sample_snap() -> dict[str, Any]:
    return {
        "total_metrics": 151,
        "active_collectors": 3,
        "total_collectors": 8,
        "sample_count": 42,
        "last_time": time.time() - 10,
        "last_duration": 1.5,
        "last_error": "",
        "collector_status": {
            "iDRAC": {"registered": True, "error": None},
            "DCGM": {"registered": True, "error": None},
            "Omnia": {"registered": True, "error": None},
            "SFM": {"registered": False, "error": "HPC_SFM_URL not set"},
            "OME": {"registered": False, "error": "HPC_OME_URL not set"},
        },
        "categories": ["cpu", "memory", "gpu"],
        "rows": [
            {"category": "cpu", "metric": "CPU Utilization", "value": "85.2",
             "unit": "percent", "target": "node01", "collector": "idrac"},
            {"category": "memory", "metric": "Memory Used", "value": "32.1",
             "unit": "GiB", "target": "node01", "collector": "idrac"},
            {"category": "gpu", "metric": "GPU Temp", "value": "72",
             "unit": "celsius", "target": "node01", "collector": "dcgm"},
        ],
        "cat_counts": {"cpu": 5, "memory": 3, "gpu": 8},
        "registry_coverage": {
            "cpu": {"defined": 10, "observed": 5},
            "memory": {"defined": 8, "observed": 3},
            "gpu": {"defined": 15, "observed": 8},
        },
    }


# ── _format_ago ───────────────────────────────────────────────────────────

class TestFormatAgo:
    def test_never(self):
        assert _format_ago(0) == "never"

    def test_seconds(self):
        result = _format_ago(time.time() - 30)
        assert "s ago" in result

    def test_minutes(self):
        result = _format_ago(time.time() - 120)
        assert "m ago" in result

    def test_hours(self):
        result = _format_ago(time.time() - 7200)
        assert "h ago" in result


# ── _build_collector_cards ────────────────────────────────────────────────

class TestBuildCollectorCards:
    def test_returns_list(self):
        status = {"iDRAC": {"registered": True, "error": None}}
        result = _build_collector_cards(status)
        assert isinstance(result, list)
        assert len(result) > 0

    def test_empty_status_shows_placeholder(self):
        result = _build_collector_cards({})
        assert len(result) == 1  # single paragraph

    def test_multiple_collectors(self):
        status = {
            "iDRAC": {"registered": True, "error": None},
            "DCGM": {"registered": False, "error": "not installed"},
        }
        result = _build_collector_cards(status)
        assert len(result) == 1  # one Row wrapping all cols


# ── _build_category_chart ─────────────────────────────────────────────────

class TestBuildCategoryChart:
    def test_empty_returns_figure(self):
        fig = _build_category_chart({})
        assert isinstance(fig, go.Figure)

    def test_with_data(self):
        fig = _build_category_chart({"cpu": 5, "memory": 3})
        assert isinstance(fig, go.Figure)
        assert len(fig.data) == 1
        assert fig.data[0].orientation == "h"

    def test_bar_values(self):
        fig = _build_category_chart({"gpu": 10, "cpu": 5})
        bar = fig.data[0]
        # Values should be present
        assert 10 in list(bar.x) or 10 in list(bar.text)


# ── _build_registry_chart ─────────────────────────────────────────────────

class TestBuildRegistryChart:
    def test_empty_returns_figure(self):
        fig = _build_registry_chart({})
        assert isinstance(fig, go.Figure)

    def test_with_coverage(self):
        coverage = {
            "cpu": {"defined": 10, "observed": 5},
            "gpu": {"defined": 15, "observed": 8},
        }
        fig = _build_registry_chart(coverage)
        assert isinstance(fig, go.Figure)
        assert len(fig.data) == 2  # Defined + Observed traces


# ── update_telemetry_panels ───────────────────────────────────────────────

class TestUpdateTelemetryPanels:
    def test_empty_snap_returns_defaults(self):
        result = update_telemetry_panels(None, None, None)
        assert len(result) == 8
        assert result[0] == "--"  # metrics
        assert result[1] == "--"  # collectors

    def test_with_snap(self, sample_snap):
        result = update_telemetry_panels(sample_snap, None, None)
        assert len(result) == 8
        assert result[0] == "151"       # total metrics
        assert result[1] == "3/8"       # active/total collectors
        assert result[2] == "42"        # samples
        assert "s ago" in result[3]     # timing

    def test_category_filter(self, sample_snap):
        result = update_telemetry_panels(sample_snap, ["cpu"], None)
        rows = result[5]
        assert all(r["category"] == "cpu" for r in rows)

    def test_search_filter(self, sample_snap):
        result = update_telemetry_panels(sample_snap, None, "GPU")
        rows = result[5]
        assert all("gpu" in r["metric"].lower() or "gpu" in r["category"].lower()
                    for r in rows)

    def test_collector_cards_returned(self, sample_snap):
        result = update_telemetry_panels(sample_snap, None, None)
        cards = result[4]
        assert isinstance(cards, list)
        assert len(cards) > 0

    def test_figures_returned(self, sample_snap):
        result = update_telemetry_panels(sample_snap, None, None)
        assert isinstance(result[6], go.Figure)  # category chart
        assert isinstance(result[7], go.Figure)  # registry chart


# ── engine_setup ──────────────────────────────────────────────────────────

class TestEngineSetup:
    def test_get_engine_returns_engine(self):
        from telemetry.engine_setup import get_engine
        engine = get_engine()
        assert engine is not None
        assert hasattr(engine, "collect_all")
        assert hasattr(engine, "collectors")
        assert hasattr(engine, "last_samples")

    def test_get_engine_is_singleton(self):
        from telemetry.engine_setup import get_engine
        e1 = get_engine()
        e2 = get_engine()
        assert e1 is e2

    def test_get_collector_status(self):
        from telemetry.engine_setup import get_collector_status
        status = get_collector_status()
        assert isinstance(status, dict)
        # Should have at least some entries
        assert len(status) > 0

    def test_get_last_collection_info(self):
        from telemetry.engine_setup import get_last_collection_info
        info = get_last_collection_info()
        assert "time" in info
        assert "duration" in info
        assert "error" in info

    def test_run_collection_returns_int(self):
        from telemetry.engine_setup import run_collection
        # With no targets and mocked collectors, should return 0
        count = run_collection(targets=[])
        assert isinstance(count, int)


# ── Layout component existence ────────────────────────────────────────────

class TestTelemetryLayout:
    def test_tab_telemetry_exists(self):
        from layouts.telemetry import tab_telemetry
        assert tab_telemetry is not None

    def test_tab_id(self):
        from layouts.telemetry import tab_telemetry
        assert tab_telemetry.id == "tab-telemetry"

    def test_tab_hidden_by_default(self):
        from layouts.telemetry import tab_telemetry
        style = tab_telemetry.style or {}
        assert style.get("display") == "none"


# ── _get_telemetry_data integration ───────────────────────────────────────

class TestGetTelemetryData:
    def test_returns_dict(self):
        data = _get_telemetry_data()
        assert isinstance(data, dict)

    def test_has_expected_keys(self):
        data = _get_telemetry_data()
        if data:  # may be empty if engine fails
            for key in ("total_metrics", "active_collectors", "sample_count",
                        "collector_status", "rows", "cat_counts"):
                assert key in data, f"Missing key: {key}"

    def test_total_metrics_is_151(self):
        data = _get_telemetry_data()
        if data:
            assert data["total_metrics"] == 151


# ── Navigation integration ────────────────────────────────────────────────

class TestTelemetryNavigation:
    def test_tab_map_has_telemetry(self):
        from callbacks.navigation import _TAB_MAP
        assert "nav-telemetry" in _TAB_MAP
        assert _TAB_MAP["nav-telemetry"] == "telemetry"

    def test_labels_has_telemetry(self):
        from callbacks.navigation import _LABELS
        assert "telemetry" in _LABELS
        assert _LABELS["telemetry"] == "MARCE Telemetry"

    def test_tabs_has_telemetry(self):
        from callbacks.navigation import _TABS
        assert "telemetry" in _TABS

    def test_telemetry_is_last(self):
        from callbacks.navigation import _TABS
        assert _TABS[-1] == "telemetry"
