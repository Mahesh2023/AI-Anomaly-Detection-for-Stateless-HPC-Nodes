"""
Tests for callbacks/bmc_firmware.py — BMC firmware inventory tab helpers.

Covers:
  NV_CARD_STYLE constant, _run_bmc_collect_in_background,
  submit_bmc_collect, poll_bmc_status, update_bmc_panels
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from dash import html

from callbacks.bmc_firmware import (
    _run_bmc_collect_in_background,
    poll_bmc_status,
    submit_bmc_collect,
    update_bmc_panels,
)
from config import NV_CARD_STYLE

# ── NV_CARD_STYLE constant tests ────────────────────────────────────────

class TestNVCardStyle:
    def test_is_dict(self):
        assert isinstance(NV_CARD_STYLE, dict)

    def test_has_background_color(self):
        assert "backgroundColor" in NV_CARD_STYLE

    def test_has_border(self):
        assert "border" in NV_CARD_STYLE

    def test_has_border_radius(self):
        assert "borderRadius" in NV_CARD_STYLE


# ── _run_bmc_collect_in_background tests ─────────────────────────────────

class TestRunBMCCollectBackground:
    @patch("callbacks.bmc_firmware.collect_all", create=True)
    @patch("callbacks.bmc_firmware.state")
    def test_success_updates_state_to_done(self, mock_state, mock_collect):
        """On success the state should end at 'done' with a message."""
        mock_state.bmc_lock = MagicMock()
        mock_state.bmc_state = {"status": "idle", "message": ""}
        mock_collect_mod = MagicMock()
        mock_collect_mod.collect_all.return_value = {
            "reachable_nodes": 10, "total_nodes": 12,
        }
        with patch.dict("sys.modules", {"collect_bmc_inventory": mock_collect_mod}):
            _run_bmc_collect_in_background()
        assert mock_state.bmc_state["status"] == "done"
        assert "10/12" in mock_state.bmc_state["message"]

    @patch("callbacks.bmc_firmware.state")
    def test_exception_sets_error(self, mock_state):
        """If collect_all raises, state should be 'error'."""
        mock_state.bmc_lock = MagicMock()
        mock_state.bmc_state = {"status": "idle", "message": ""}
        bad_mod = MagicMock()
        bad_mod.collect_all.side_effect = RuntimeError("boom")
        with patch.dict("sys.modules", {"collect_bmc_inventory": bad_mod}):
            _run_bmc_collect_in_background()
        assert mock_state.bmc_state["status"] == "error"
        assert "boom" in mock_state.bmc_state["message"]


# ── submit_bmc_collect tests ─────────────────────────────────────────────

class TestSubmitBMCCollect:
    @patch("callbacks.bmc_firmware.threading")
    @patch("callbacks.bmc_firmware.state")
    def test_starts_thread_when_idle(self, mock_state, mock_threading):
        mock_state.bmc_lock = MagicMock()
        mock_state.bmc_state = {"status": "idle", "message": ""}
        status_span, disabled = submit_bmc_collect(1)
        assert isinstance(status_span, html.Span)
        assert disabled is False
        mock_threading.Thread.assert_called_once()

    @patch("callbacks.bmc_firmware.threading")
    @patch("callbacks.bmc_firmware.state")
    def test_already_running_no_new_thread(self, mock_state, mock_threading):
        mock_state.bmc_lock = MagicMock()
        mock_state.bmc_state = {"status": "running", "message": "busy"}
        status_span, disabled = submit_bmc_collect(1)
        assert "already in progress" in status_span.children
        assert disabled is False
        mock_threading.Thread.assert_not_called()


# ── poll_bmc_status tests ────────────────────────────────────────────────

class TestPollBMCStatus:
    @patch("callbacks.bmc_firmware.state")
    def test_running_status(self, mock_state):
        mock_state.bmc_lock = MagicMock()
        mock_state.bmc_state = MagicMock()
        mock_state.bmc_state.copy.return_value = {
            "status": "running", "message": "Querying iDRAC..."
        }
        status_span, disabled = poll_bmc_status(1)
        assert isinstance(status_span, html.Span)
        assert disabled is False

    @patch("callbacks.bmc_firmware.state")
    def test_done_status(self, mock_state):
        mock_state.bmc_lock = MagicMock()
        mock_state.bmc_state = MagicMock()
        mock_state.bmc_state.copy.return_value = {
            "status": "done", "message": "Inventory complete: 8/8"
        }
        status_span, disabled = poll_bmc_status(1)
        assert "✓" in status_span.children
        assert disabled is True

    @patch("callbacks.bmc_firmware.state")
    def test_error_status(self, mock_state):
        mock_state.bmc_lock = MagicMock()
        mock_state.bmc_state = MagicMock()
        mock_state.bmc_state.copy.return_value = {
            "status": "error", "message": "Connection refused"
        }
        status_span, disabled = poll_bmc_status(1)
        assert "✗" in status_span.children
        assert disabled is True

    @patch("callbacks.bmc_firmware.state")
    def test_idle_status(self, mock_state):
        mock_state.bmc_lock = MagicMock()
        mock_state.bmc_state = MagicMock()
        mock_state.bmc_state.copy.return_value = {"status": "idle", "message": ""}
        content, disabled = poll_bmc_status(1)
        assert content == ""
        assert disabled is True


# ── update_bmc_panels tests ──────────────────────────────────────────────

class TestUpdateBMCPanels:
    @patch("callbacks.bmc_firmware.load_latest_bmc_inventory")
    @patch("callbacks.bmc_firmware.state")
    def test_running_shows_skeleton(self, mock_state, mock_load):
        mock_state.bmc_lock = MagicMock()
        mock_state.bmc_state = MagicMock()
        mock_state.bmc_state.copy.return_value = {
            "status": "running", "message": "Fetching..."
        }
        cards, inv_t, fw_t, health, detail, ts = update_bmc_panels(1, "hardware")
        assert cards == []
        assert ts == ""

    @patch("callbacks.bmc_firmware.load_latest_bmc_inventory", return_value=None)
    @patch("callbacks.bmc_firmware.state")
    def test_no_data_shows_placeholder(self, mock_state, mock_load):
        mock_state.bmc_lock = MagicMock()
        mock_state.bmc_state = MagicMock()
        mock_state.bmc_state.copy.return_value = {"status": "idle", "message": ""}
        cards, inv_t, fw_t, health, detail, ts = update_bmc_panels(1, "hardware")
        assert cards == []
        assert isinstance(inv_t, html.P)

    @patch("callbacks.bmc_firmware.load_latest_bmc_inventory")
    @patch("callbacks.bmc_firmware.state")
    def test_with_data_returns_six_outputs(self, mock_state, mock_load):
        mock_state.bmc_lock = MagicMock()
        mock_state.bmc_state = MagicMock()
        mock_state.bmc_state.copy.return_value = {"status": "idle", "message": ""}
        mock_load.return_value = {
            "nodes": [
                {
                    "hostname": "node001",
                    "bmc_ip": "10.0.0.2",
                    "status": "ok",
                    "functional_group": "slurm_node",
                    "system": {
                        "model": "PowerEdge R760xa",
                        "serial_number": "ABC123",
                        "bios_version": "2.1.6",
                        "cpu_model": "Intel Xeon w7-3465X",
                        "cpu_cores": 28,
                        "memory_gib": 512,
                        "power_state": "On",
                        "system_health_rollup": "OK",
                    },
                    "idrac": {"idrac_firmware": "7.10.50.00"},
                    "firmware": [
                        {
                            "category": "BIOS",
                            "name": "BIOS",
                            "version": "2.1.6",
                            "release_date": "2024-08-15",
                            "updateable": True,
                            "health": "OK",
                        }
                    ],
                }
            ],
            "timestamp": "2025-01-15T10:30:00Z",
            "total_nodes": 1,
            "reachable_nodes": 1,
            "unreachable_nodes": 0,
            "health_issues": [],
            "unique_bios_versions": ["2.1.6"],
            "unique_idrac_versions": ["7.10.50.00"],
        }
        result = update_bmc_panels(1, "hardware")
        assert len(result) == 6
        cards, inv_t, fw_t, health, detail, ts = result
        assert len(cards) == 6  # 6 summary stat cards
        assert "2025-01-15" in ts

    @patch("callbacks.bmc_firmware.load_latest_bmc_inventory")
    @patch("callbacks.bmc_firmware.state")
    def test_health_issues_displayed(self, mock_state, mock_load):
        mock_state.bmc_lock = MagicMock()
        mock_state.bmc_state = MagicMock()
        mock_state.bmc_state.copy.return_value = {"status": "idle", "message": ""}
        mock_load.return_value = {
            "nodes": [],
            "timestamp": "2025-01-15T10:30:00Z",
            "total_nodes": 2,
            "reachable_nodes": 1,
            "unreachable_nodes": 1,
            "health_issues": [
                {"node": "node002", "issue": "PSU degraded"},
            ],
            "unique_bios_versions": ["2.1.6"],
            "unique_idrac_versions": ["7.10.50.00"],
        }
        cards, inv_t, fw_t, health, detail, ts = update_bmc_panels(1, "hardware")
        # health panel has issue items
        assert isinstance(health, html.Div)

    @patch("callbacks.bmc_firmware.load_latest_bmc_inventory")
    @patch("callbacks.bmc_firmware.state")
    def test_unreachable_node_in_table(self, mock_state, mock_load):
        mock_state.bmc_lock = MagicMock()
        mock_state.bmc_state = MagicMock()
        mock_state.bmc_state.copy.return_value = {"status": "idle", "message": ""}
        mock_load.return_value = {
            "nodes": [
                {
                    "hostname": "node002",
                    "bmc_ip": "10.0.0.3",
                    "status": "unreachable",
                    "system": {},
                    "idrac": {},
                    "firmware": [],
                }
            ],
            "timestamp": "2025-01-15T10:30:00Z",
            "total_nodes": 1,
            "reachable_nodes": 0,
            "unreachable_nodes": 1,
            "health_issues": [],
            "unique_bios_versions": [],
            "unique_idrac_versions": [],
        }
        result = update_bmc_panels(1, "hardware")
        assert len(result) == 6
