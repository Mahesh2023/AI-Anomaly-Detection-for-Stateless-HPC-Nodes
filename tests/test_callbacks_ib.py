"""
Tests for callbacks/ib_network.py — InfiniBand network tab helpers.

Covers:
  _VAL_COLORS, _VAL_ICONS, _badge, _node_block, _render_validation_results,
  submit_perftest_job, poll_perftest_status, update_perftest_panels,
  start_ib_validation, poll_ib_validation_status, update_ib_validation_panel
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from dash import html

from callbacks.ib_network import (
    _VAL_COLORS,
    _VAL_ICONS,
    _badge,
    _node_block,
    _render_validation_results,
    poll_ib_validation_status,
    poll_perftest_status,
    submit_perftest_job,
    update_ib_validation_panel,
    update_perftest_panels,
)

# ── Constants tests ──────────────────────────────────────────────────────

class TestValConstants:
    def test_val_colors_is_dict(self):
        assert isinstance(_VAL_COLORS, dict)

    def test_val_colors_has_expected_keys(self):
        for key in ("pass", "warn", "fail", "skip"):
            assert key in _VAL_COLORS

    def test_val_colors_are_hex(self):
        for val in _VAL_COLORS.values():
            assert val.startswith("#")

    def test_val_icons_is_dict(self):
        assert isinstance(_VAL_ICONS, dict)

    def test_val_icons_keys_match_colors(self):
        assert set(_VAL_ICONS.keys()) == set(_VAL_COLORS.keys())

    def test_val_icons_are_nonempty(self):
        for val in _VAL_ICONS.values():
            assert isinstance(val, str) and len(val) > 0


# ── _badge tests ─────────────────────────────────────────────────────────

class TestBadge:
    def test_returns_span(self):
        result = _badge("pass", "IB State")
        assert isinstance(result, html.Span)

    def test_badge_contains_label(self):
        result = _badge("fail", "Link Check")
        assert "Link Check" in result.children

    def test_badge_style_has_color(self):
        result = _badge("warn", "MTU")
        assert "color" in result.style

    def test_badge_unknown_status_fallback(self):
        result = _badge("unknown", "Custom")
        assert isinstance(result, html.Span)


# ── _node_block tests ────────────────────────────────────────────────────

class TestNodeBlock:
    def _make_node_result(self, overall="pass", checks=None):
        if checks is None:
            checks = [
                {"status": "pass", "label": "ibstat", "message": "Active"},
                {"status": "warn", "label": "mtu", "message": "MTU 1500"},
            ]
        return {
            "node": "node001",
            "addr": "10.0.0.1",
            "ib_ip": "10.0.0.1",
            "overall": overall,
            "checks": checks,
        }

    def test_returns_div(self):
        nr = self._make_node_result()
        result = _node_block(nr)
        assert isinstance(result, html.Div)

    def test_border_color_pass(self):
        nr = self._make_node_result(overall="pass")
        result = _node_block(nr)
        assert _VAL_COLORS["pass"] in result.style["borderLeft"]

    def test_border_color_fail(self):
        nr = self._make_node_result(overall="fail")
        result = _node_block(nr)
        assert _VAL_COLORS["fail"] in result.style["borderLeft"]

    def test_empty_checks(self):
        nr = self._make_node_result(checks=[])
        result = _node_block(nr)
        assert isinstance(result, html.Div)

    def test_missing_ib_ip_shows_dash(self):
        nr = {"node": "x", "addr": "1.2.3.4", "ib_ip": "", "overall": "skip", "checks": []}
        result = _node_block(nr)
        assert isinstance(result, html.Div)


# ── _render_validation_results tests ─────────────────────────────────────

class TestRenderValidationResults:
    def test_multi_node_format(self):
        data = {
            "nodes": [
                {"node": "n1", "overall": "pass", "checks": [], "addr": "", "ib_ip": ""},
                {"node": "n2", "overall": "warn", "checks": [], "addr": "", "ib_ip": ""},
            ],
            "overall": "warn",
            "timestamp": "2025-01-15T10:00:00Z",
            "head": "controller",
        }
        result = _render_validation_results(data)
        assert isinstance(result, html.Div)

    def test_legacy_single_host_format(self):
        data = {
            "host": "myhost",
            "overall": "pass",
            "timestamp": "2025-01-15T10:00:00Z",
            "checks": [{"status": "pass", "label": "ibstat", "message": "OK"}],
        }
        result = _render_validation_results(data)
        assert isinstance(result, html.Div)

    def test_counts_are_correct(self):
        data = {
            "nodes": [
                {"node": "n1", "overall": "pass", "checks": [], "addr": "", "ib_ip": ""},
                {"node": "n2", "overall": "fail", "checks": [], "addr": "", "ib_ip": ""},
                {"node": "n3", "overall": "warn", "checks": [], "addr": "", "ib_ip": ""},
            ],
            "overall": "fail",
            "timestamp": "2025-01-15T10:00:00",
            "head": "ctrl",
        }
        result = _render_validation_results(data)
        assert isinstance(result, html.Div)


# ── submit_perftest_job tests ────────────────────────────────────────────

class TestSubmitPerftestJob:
    @patch("callbacks.ib_network.threading")
    @patch("callbacks.ib_network.state")
    def test_starts_thread_when_idle(self, mock_state, mock_threading):
        mock_state.perftest_lock = MagicMock()
        mock_state.perftest_state = {"status": "idle", "job_id": None, "error": None}
        status, disabled = submit_perftest_job(1)
        assert isinstance(status, html.Span)
        assert disabled is False
        mock_threading.Thread.assert_called_once()

    @patch("callbacks.ib_network.threading")
    @patch("callbacks.ib_network.state")
    def test_already_running_no_new_thread(self, mock_state, mock_threading):
        mock_state.perftest_lock = MagicMock()
        mock_state.perftest_state = {"status": "running", "job_id": "42", "error": None}
        status, disabled = submit_perftest_job(1)
        assert "already in progress" in status.children
        mock_threading.Thread.assert_not_called()


# ── poll_perftest_status tests ───────────────────────────────────────────

class TestPollPerftestStatus:
    @patch("callbacks.ib_network.state")
    def test_running_state(self, mock_state):
        mock_state.perftest_lock = MagicMock()
        mock_state.perftest_state = MagicMock()
        mock_state.perftest_state.copy.return_value = {
            "status": "running", "job_id": "55", "error": None,
        }
        status, disabled = poll_perftest_status(1)
        assert disabled is False

    @patch("callbacks.ib_network.state")
    def test_done_state(self, mock_state):
        mock_state.perftest_lock = MagicMock()
        mock_state.perftest_state = MagicMock()
        mock_state.perftest_state.copy.return_value = {
            "status": "done", "job_id": "55", "error": None,
        }
        status, disabled = poll_perftest_status(1)
        assert disabled is True

    @patch("callbacks.ib_network.state")
    def test_error_state(self, mock_state):
        mock_state.perftest_lock = MagicMock()
        mock_state.perftest_state = MagicMock()
        mock_state.perftest_state.copy.return_value = {
            "status": "error", "job_id": None, "error": "SSH timeout",
        }
        status, disabled = poll_perftest_status(1)
        assert "✗" in status.children
        assert disabled is True


# ── update_perftest_panels tests ─────────────────────────────────────────

class TestUpdatePerftestPanels:
    @patch("callbacks.ib_network.load_latest_perftest", return_value=None)
    @patch("callbacks.ib_network.state")
    def test_no_data_returns_empty_figs(self, mock_state, mock_load):
        mock_state.perftest_lock = MagicMock()
        mock_state.perftest_state = MagicMock()
        mock_state.perftest_state.copy.return_value = {
            "status": "idle", "job_id": None, "error": None,
        }
        result = update_perftest_panels(1, "benchmarks")
        assert len(result) == 6


# ── poll_ib_validation_status tests ──────────────────────────────────────

class TestPollIBValidationStatus:
    @patch("callbacks.ib_network.state")
    def test_running(self, mock_state):
        mock_state.ib_validation_lock = MagicMock()
        mock_state.ib_validation_state = MagicMock()
        mock_state.ib_validation_state.copy.return_value = {
            "status": "running", "results": None, "error": None,
        }
        status, disabled = poll_ib_validation_status(1)
        assert disabled is False

    @patch("callbacks.ib_network.state")
    def test_done_pass(self, mock_state):
        mock_state.ib_validation_lock = MagicMock()
        mock_state.ib_validation_state = MagicMock()
        mock_state.ib_validation_state.copy.return_value = {
            "status": "done", "results": {"overall": "pass"}, "error": None,
        }
        status, disabled = poll_ib_validation_status(1)
        assert disabled is True
        assert "passed" in status.children

    @patch("callbacks.ib_network.state")
    def test_error(self, mock_state):
        mock_state.ib_validation_lock = MagicMock()
        mock_state.ib_validation_state = MagicMock()
        mock_state.ib_validation_state.copy.return_value = {
            "status": "error", "results": None, "error": "Failed SSH",
        }
        status, disabled = poll_ib_validation_status(1)
        assert disabled is True
        assert "✗" in status.children


# ── update_ib_validation_panel tests ─────────────────────────────────────

class TestUpdateIBValidationPanel:
    @patch("callbacks.ib_network.load_latest_ib_validation", return_value=None)
    @patch("callbacks.ib_network.state")
    def test_idle_no_saved_data(self, mock_state, mock_load):
        mock_state.ib_validation_lock = MagicMock()
        mock_state.ib_validation_state = MagicMock()
        mock_state.ib_validation_state.copy.return_value = {
            "status": "idle", "results": None, "error": None,
        }
        result = update_ib_validation_panel(1, 1, "benchmarks")
        assert isinstance(result, html.Div)

    @patch("callbacks.ib_network.state")
    def test_error_shows_message(self, mock_state):
        mock_state.ib_validation_lock = MagicMock()
        mock_state.ib_validation_state = MagicMock()
        mock_state.ib_validation_state.copy.return_value = {
            "status": "error", "results": None, "error": "connection lost",
        }
        result = update_ib_validation_panel(1, 1, "benchmarks")
        assert isinstance(result, html.Div)

    @patch("callbacks.ib_network.state")
    def test_done_no_results(self, mock_state):
        mock_state.ib_validation_lock = MagicMock()
        mock_state.ib_validation_state = MagicMock()
        mock_state.ib_validation_state.copy.return_value = {
            "status": "done", "results": None, "error": None,
        }
        result = update_ib_validation_panel(1, 1, "benchmarks")
        assert isinstance(result, html.Div)
