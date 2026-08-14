"""
Tests for overview hardware health integration.

Covers:
  callbacks/overview_hw.py — build_hw_health_panel, build_fw_power_panel,
                              update_overview_hw_health callback
  callbacks/overview.py   — _bmc_badges, _hex_to_rgb helpers
  layouts/overview.py     — new hardware health component IDs
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from dash import html

from callbacks.overview import _bmc_badges, _hex_to_rgb
from callbacks.overview_hw import (
    _NO_DATA,
    build_fw_power_panel,
    build_hw_health_panel,
    update_overview_hw_health,
)

# ── Fixtures ─────────────────────────────────────────────────────────────

_SAMPLE_INV = {
    "timestamp": "2025-07-01T12:00:00",
    "total_nodes": 3,
    "reachable_nodes": 2,
    "unreachable_nodes": 1,
    "unique_bios_versions": ["2.19.1"],
    "unique_idrac_versions": ["7.10.50.00"],
    "health_issues": [{"node": "node003", "issue": "PSU degraded"}],
    "nodes": [
        {
            "hostname": "node001",
            "bmc_ip": "10.0.0.1",
            "status": "ok",
            "system": {
                "manufacturer": "Dell Inc.",
                "model": "PowerEdge R750",
                "serial_number": "SN001",
                "bios_version": "2.19.1",
                "power_state": "On",
                "system_health": "OK",
                "system_health_rollup": "OK",
            },
            "idrac": {"idrac_firmware": "7.10.50.00", "idrac_health": "OK"},
            "firmware": [],
        },
        {
            "hostname": "node002",
            "bmc_ip": "10.0.0.2",
            "status": "ok",
            "system": {
                "manufacturer": "Dell Inc.",
                "model": "PowerEdge R750",
                "serial_number": "SN002",
                "bios_version": "2.19.1",
                "power_state": "Off",
                "system_health": "Critical",
                "system_health_rollup": "Critical",
            },
            "idrac": {"idrac_firmware": "7.10.50.00", "idrac_health": "OK"},
            "firmware": [],
        },
        {
            "hostname": "node003",
            "bmc_ip": "10.0.0.3",
            "status": "unreachable",
            "system": {},
            "idrac": {},
            "firmware": [],
        },
    ],
}


def _empty_inv():
    return {
        "timestamp": "2025-07-01T12:00:00",
        "total_nodes": 0,
        "reachable_nodes": 0,
        "unreachable_nodes": 0,
        "unique_bios_versions": [],
        "unique_idrac_versions": [],
        "health_issues": [],
        "nodes": [],
    }


def _multi_bios_inv():
    """Inventory with mixed BIOS/iDRAC versions."""
    inv = {
        **_SAMPLE_INV,
        "unique_bios_versions": ["2.19.1", "2.18.0"],
        "unique_idrac_versions": ["7.10.50.00", "7.00.00.00"],
    }
    return inv


# ── _hex_to_rgb tests ────────────────────────────────────────────────────

class TestHexToRgb:
    def test_white(self):
        assert _hex_to_rgb("#ffffff") == ("255", "255", "255")

    def test_black(self):
        assert _hex_to_rgb("#000000") == ("0", "0", "0")

    def test_nvidia_green(self):
        # #2ecc71
        assert _hex_to_rgb("#2ecc71") == ("46", "204", "113")

    def test_red(self):
        assert _hex_to_rgb("#e74c3c") == ("231", "76", "60")


# ── _bmc_badges tests ───────────────────────────────────────────────────

class TestBmcBadges:
    def _make_bmc_map(self, nodes=None):
        nodes = nodes or _SAMPLE_INV["nodes"]
        return {n["hostname"]: n for n in nodes}

    def test_no_bmc_data_returns_empty(self):
        assert _bmc_badges("unknown-host", {}) == []

    def test_healthy_node_shows_power_badge(self):
        bmc_map = self._make_bmc_map()
        badges = _bmc_badges("node001", bmc_map)
        assert len(badges) == 1  # only power badge, no health issue
        assert "PWR On" in badges[0].children

    def test_critical_node_shows_two_badges(self):
        bmc_map = self._make_bmc_map()
        badges = _bmc_badges("node002", bmc_map)
        assert len(badges) == 2
        texts = [b.children for b in badges]
        assert any("PWR Off" in t for t in texts)
        assert any("HW Critical" in t for t in texts)

    def test_unreachable_node_shows_unreachable(self):
        bmc_map = self._make_bmc_map()
        badges = _bmc_badges("node003", bmc_map)
        assert len(badges) == 1
        assert "BMC unreachable" in badges[0].children

    def test_missing_power_state_no_power_badge(self):
        node = {
            "hostname": "nodeX",
            "bmc_ip": "10.0.0.99",
            "status": "ok",
            "system": {"system_health_rollup": "OK"},
            "idrac": {"idrac_health": "OK"},
        }
        bmc_map = {"nodeX": node}
        badges = _bmc_badges("nodeX", bmc_map)
        # No power state → no badges (health is OK so no health badge)
        assert badges == []


# ── build_hw_health_panel tests ──────────────────────────────────────────

class TestBuildHwHealthPanel:
    def test_empty_inventory_shows_message(self):
        panel = build_hw_health_panel(_empty_inv())
        assert isinstance(panel, html.Div)
        assert "No BMC inventory data" in panel.children

    def test_returns_table_with_nodes(self):
        panel = build_hw_health_panel(_SAMPLE_INV)
        assert isinstance(panel, html.Table)

    def test_table_has_correct_row_count(self):
        panel = build_hw_health_panel(_SAMPLE_INV)
        tbody = panel.children[1]  # Tbody
        assert len(tbody.children) == 3

    def test_healthy_node_row_transparent_bg(self):
        panel = build_hw_health_panel(_SAMPLE_INV)
        row = panel.children[1].children[0]  # first node
        assert row.style["backgroundColor"] == "transparent"

    def test_critical_node_row_highlighted(self):
        panel = build_hw_health_panel(_SAMPLE_INV)
        row = panel.children[1].children[1]  # node002 — Critical
        assert "rgba" in row.style["backgroundColor"]

    def test_unreachable_node_row_highlighted(self):
        panel = build_hw_health_panel(_SAMPLE_INV)
        row = panel.children[1].children[2]  # node003 — unreachable
        assert "rgba" in row.style["backgroundColor"]


# ── build_fw_power_panel tests ───────────────────────────────────────────

class TestBuildFwPowerPanel:
    def test_returns_div(self):
        panel = build_fw_power_panel(_SAMPLE_INV)
        assert isinstance(panel, html.Div)

    def test_shows_reachable_count(self):
        panel = build_fw_power_panel(_SAMPLE_INV)
        text = _extract_text(panel)
        assert "2" in text  # 2 reachable

    def test_shows_unreachable_count(self):
        panel = build_fw_power_panel(_SAMPLE_INV)
        text = _extract_text(panel)
        assert "1 unreachable" in text

    def test_shows_health_issue_count(self):
        panel = build_fw_power_panel(_SAMPLE_INV)
        text = _extract_text(panel)
        assert "1" in text  # 1 health issue

    def test_shows_bios_version(self):
        panel = build_fw_power_panel(_SAMPLE_INV)
        text = _extract_text(panel)
        assert "2.19.1" in text

    def test_bios_mismatch_warning(self):
        inv = _multi_bios_inv()
        panel = build_fw_power_panel(inv)
        text = _extract_text(panel)
        assert "MISMATCH" in text

    def test_uniform_bios_no_mismatch(self):
        panel = build_fw_power_panel(_SAMPLE_INV)
        text = _extract_text(panel)
        assert "MISMATCH" not in text

    def test_issue_list_shown(self):
        panel = build_fw_power_panel(_SAMPLE_INV)
        text = _extract_text(panel)
        assert "PSU degraded" in text

    def test_empty_inv_no_crash(self):
        panel = build_fw_power_panel(_empty_inv())
        assert isinstance(panel, html.Div)

    def test_power_on_count(self):
        panel = build_fw_power_panel(_SAMPLE_INV)
        text = _extract_text(panel)
        assert "1 On" in text

    def test_power_off_count(self):
        panel = build_fw_power_panel(_SAMPLE_INV)
        text = _extract_text(panel)
        assert "1 Off" in text

    def test_many_issues_truncated(self):
        inv = {**_SAMPLE_INV, "health_issues": [
            {"node": f"n{i}", "issue": f"issue{i}"} for i in range(5)
        ]}
        panel = build_fw_power_panel(inv)
        text = _extract_text(panel)
        assert "+ 2 more" in text


# ── update_overview_hw_health callback tests ─────────────────────────────

class TestUpdateOverviewHwHealth:
    @patch("callbacks.overview_hw.load_latest_bmc_inventory", return_value=_SAMPLE_INV)
    def test_returns_panels_on_overview(self, _mock_load):
        hw, fw = update_overview_hw_health(1, "overview")
        assert isinstance(hw, html.Table)
        assert isinstance(fw, html.Div)

    @patch("callbacks.overview_hw.load_latest_bmc_inventory", return_value=None)
    def test_no_data_returns_placeholders(self, _mock_load):
        hw, fw = update_overview_hw_health(1, "overview")
        # Both should be the _NO_DATA placeholder
        assert hw is _NO_DATA
        assert fw is _NO_DATA

    @patch("callbacks.overview_hw.load_latest_bmc_inventory")
    def test_non_overview_tab_prevents_update(self, mock_load):
        from dash.exceptions import PreventUpdate
        with pytest.raises(PreventUpdate):
            update_overview_hw_health(1, "telemetry")
        mock_load.assert_not_called()

    @patch("callbacks.overview_hw.load_latest_bmc_inventory",
           side_effect=RuntimeError("IO error"))
    def test_load_exception_returns_no_data(self, _mock_load):
        hw, fw = update_overview_hw_health(1, "overview")
        assert hw is _NO_DATA
        assert fw is _NO_DATA


# ── Layout component IDs ─────────────────────────────────────────────────

class TestOverviewLayoutHwIds:
    """Verify the layout contains the new hardware health component IDs."""

    def test_hw_health_id_exists(self):
        from layouts.overview import tab_overview
        ids = _collect_ids(tab_overview)
        assert "overview-hw-health" in ids

    def test_fw_power_id_exists(self):
        from layouts.overview import tab_overview
        ids = _collect_ids(tab_overview)
        assert "overview-fw-power" in ids


# ── Helpers ──────────────────────────────────────────────────────────────

def _extract_text(component) -> str:
    """Recursively extract all text from a Dash component tree."""
    if isinstance(component, str):
        return component
    parts: list[str] = []
    if hasattr(component, "children"):
        children = component.children
        if children is None:
            return ""
        if isinstance(children, (list, tuple)):
            for c in children:
                parts.append(_extract_text(c))
        else:
            parts.append(_extract_text(children))
    return " ".join(parts)


def _collect_ids(component) -> set[str]:
    """Recursively collect all component IDs from a layout."""
    ids: set[str] = set()
    if hasattr(component, "id") and component.id:
        ids.add(component.id)
    if hasattr(component, "children"):
        children = component.children
        if isinstance(children, (list, tuple)):
            for c in children:
                ids |= _collect_ids(c)
        elif children is not None:
            ids |= _collect_ids(children)
    return ids
