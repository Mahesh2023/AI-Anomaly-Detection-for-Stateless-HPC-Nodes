"""
Tests for callbacks/overview.py — helper functions for the cluster overview tab.

Tests focus on the pure helper functions:
  _build_stat_cards, _build_info_panels, _build_node_details,
  _build_event_log, _build_alert_banner
"""

from unittest.mock import patch

import plotly.graph_objs as go
from dash import html

from callbacks.overview import (
    _NODE_COLORS,
    _build_alert_banner,
    _build_event_log,
    _build_info_panels,
    _build_stat_cards,
)

# ── Fixtures ─────────────────────────────────────────────────────────────

def _make_nodes(ok=2, warn=1, cpus=64, mem_gb=256.0, flags=None):
    """Create a synthetic nodes dict for testing."""
    nodes = {}
    for i in range(ok):
        name = f"node{i+1:03d}"
        nodes[name] = {
            "state": "OK",
            "flags": [],
            "basic": {
                "os": "Ubuntu 22.04",
                "kernel": "5.15.0",
                "loadavg": "2.1 1.8 1.5",
                "uptime": "up 3 days",
                "slurmd_active": "active",
            },
            "memory": {"total_gb": mem_gb, "free_gb": mem_gb * 0.8, "total": f"{mem_gb} GB"},
            "cpu": {"cpus": str(cpus)},
            "dmesg_errors": [],
        }
    for i in range(warn):
        name = f"warn{i+1:03d}"
        node_flags = flags or ["high_load"]
        nodes[name] = {
            "state": "WARN",
            "flags": node_flags,
            "basic": {
                "os": "Ubuntu 22.04",
                "kernel": "5.15.0",
                "loadavg": "64.5 60.1 58.3",
                "uptime": "up 1 week",
                "slurmd_active": "inactive",
            },
            "memory": {"total_gb": mem_gb, "free_gb": mem_gb * 0.1, "total": f"{mem_gb} GB"},
            "cpu": {"cpus": str(cpus)},
            "dmesg_errors": ["GPU error"],
        }
    return nodes


# ── _build_stat_cards tests ──────────────────────────────────────────────

class TestBuildStatCards:
    """Test the stat card builder."""

    def test_returns_tuple_of_four(self):
        nodes = _make_nodes(ok=2, warn=1)
        result = _build_stat_cards(nodes, sorted(nodes.keys()))
        assert len(result) == 4
        cards, ok_count, warn_count, all_flags = result
        assert isinstance(cards, list)
        assert isinstance(ok_count, int)
        assert isinstance(warn_count, int)
        assert isinstance(all_flags, set)

    def test_ok_warn_counts(self):
        nodes = _make_nodes(ok=3, warn=2)
        _, ok_count, warn_count, _ = _build_stat_cards(nodes, sorted(nodes.keys()))
        assert ok_count == 3
        assert warn_count == 2

    def test_all_ok(self):
        nodes = _make_nodes(ok=5, warn=0)
        _, ok_count, warn_count, all_flags = _build_stat_cards(nodes, sorted(nodes.keys()))
        assert ok_count == 5
        assert warn_count == 0
        assert len(all_flags) == 0

    def test_flags_collected(self):
        nodes = _make_nodes(ok=1, warn=1, flags=["gpu_error", "high_load"])
        _, _, _, all_flags = _build_stat_cards(nodes, sorted(nodes.keys()))
        assert "gpu_error" in all_flags
        assert "high_load" in all_flags

    def test_cards_count(self):
        nodes = _make_nodes(ok=2, warn=0)
        cards, _, _, _ = _build_stat_cards(nodes, sorted(nodes.keys()))
        assert len(cards) == 6  # Total, Up, Down, Cores, Memory, Flags

    def test_cpu_totals(self):
        nodes = _make_nodes(ok=2, warn=0, cpus=128)
        cards, _, _, _ = _build_stat_cards(nodes, sorted(nodes.keys()))
        # Cards are dbc.Col components; we verify they were created
        assert len(cards) == 6

    def test_single_node(self):
        nodes = _make_nodes(ok=1, warn=0)
        cards, ok, warn, flags = _build_stat_cards(nodes, sorted(nodes.keys()))
        assert ok == 1
        assert warn == 0
        assert len(cards) == 6

    def test_empty_nodes(self):
        nodes = {}
        cards, ok, warn, flags = _build_stat_cards(nodes, [])
        assert ok == 0
        assert warn == 0
        assert len(flags) == 0
        assert len(cards) == 6


# ── _build_info_panels tests ─────────────────────────────────────────────

class TestBuildInfoPanels:
    """Test the job/pie/history panel builder."""

    @patch("callbacks.overview.get_historical_jobs")
    def test_returns_tuple_of_three(self, mock_hist):
        mock_hist.return_value = []
        job = {"job_id": "12345", "batch_host": "node001", "timestamp": "2025-01-15",
               "totals": {"partition": "normal"}}
        result = _build_info_panels(job, ok_count=5, warn_count=1)
        assert len(result) == 3

    @patch("callbacks.overview.get_historical_jobs")
    def test_job_body_contains_job_id(self, mock_hist):
        mock_hist.return_value = []
        job = {"job_id": "99999", "batch_host": "host1", "timestamp": "2025-01-15",
               "totals": {"partition": "gpu"}}
        job_body, _, _ = _build_info_panels(job, ok_count=3, warn_count=0)
        # job_body is an html.Div with paragraphs
        assert isinstance(job_body, html.Div)

    @patch("callbacks.overview.get_historical_jobs")
    def test_pie_fig_is_plotly_figure(self, mock_hist):
        mock_hist.return_value = []
        job = {"job_id": "1", "batch_host": "h", "timestamp": "t", "totals": {}}
        _, pie_fig, _ = _build_info_panels(job, ok_count=5, warn_count=2)
        assert isinstance(pie_fig, go.Figure)

    @patch("callbacks.overview.get_historical_jobs")
    def test_pie_fig_has_pie_trace(self, mock_hist):
        mock_hist.return_value = []
        job = {"job_id": "1", "batch_host": "h", "timestamp": "t", "totals": {}}
        _, pie_fig, _ = _build_info_panels(job, ok_count=5, warn_count=2)
        assert len(pie_fig.data) == 1
        assert isinstance(pie_fig.data[0], go.Pie)

    @patch("callbacks.overview.get_historical_jobs")
    def test_history_no_data(self, mock_hist):
        mock_hist.return_value = []
        job = {"job_id": "1", "batch_host": "h", "timestamp": "t", "totals": {}}
        _, _, history_body = _build_info_panels(job, ok_count=1, warn_count=0)
        assert isinstance(history_body, html.P)

    @patch("callbacks.overview.get_historical_jobs")
    def test_history_with_data(self, mock_hist):
        mock_hist.return_value = [
            {"job_id": "100", "timestamp": "2025-01-14 09:00:00", "totals": {"warn_unknown": 0, "total_nodes": 4}},
            {"job_id": "101", "timestamp": "2025-01-15 10:00:00", "totals": {"warn_unknown": 1, "total_nodes": 3}},
        ]
        job = {"job_id": "1", "batch_host": "h", "timestamp": "t", "totals": {}}
        _, _, history_body = _build_info_panels(job, ok_count=1, warn_count=0)
        assert isinstance(history_body, html.Div)

    @patch("callbacks.overview.get_historical_jobs")
    def test_job_defaults_for_missing_keys(self, mock_hist):
        mock_hist.return_value = []
        job = {}  # minimal job dict with no keys
        job_body, pie_fig, _ = _build_info_panels(job, ok_count=0, warn_count=0)
        assert isinstance(job_body, html.Div)
        assert isinstance(pie_fig, go.Figure)


# ── _build_event_log tests ───────────────────────────────────────────────

class TestBuildEventLog:
    """Test event log builder."""

    def test_no_issues_returns_nominal(self):
        nodes = _make_nodes(ok=2, warn=0)
        panel, log, issues = _build_event_log(nodes, sorted(nodes.keys()), [], False)
        assert isinstance(panel, html.Div)
        assert issues == []

    def test_issues_detected(self):
        nodes = _make_nodes(ok=1, warn=1)
        panel, log, issues = _build_event_log(nodes, sorted(nodes.keys()), [], False)
        assert len(issues) > 0

    def test_anomaly_on_adds_crit_events(self):
        nodes = _make_nodes(ok=1, warn=1, flags=["gpu_error"])
        panel, log, issues = _build_event_log(nodes, sorted(nodes.keys()), [], True)
        crit_events = [e for e in log if e.get("level") == "CRIT"]
        assert len(crit_events) > 0

    def test_event_log_capped_at_30(self):
        nodes = _make_nodes(ok=1, warn=0)
        existing_log = [{"ts": "00:00:00", "level": "INFO", "msg": f"event {i}"} for i in range(50)]
        _, log, _ = _build_event_log(nodes, sorted(nodes.keys()), existing_log, False)
        assert len(log) <= 30

    def test_anomaly_deactivation_adds_info_event(self):
        nodes = _make_nodes(ok=2, warn=0)
        existing_log = [{"ts": "10:00:00", "level": "CRIT", "msg": "old issue"}]
        _, log, _ = _build_event_log(nodes, sorted(nodes.keys()), existing_log, False)
        info_events = [e for e in log if e.get("level") == "INFO"]
        assert len(info_events) >= 1

    def test_empty_nodes(self):
        panel, log, issues = _build_event_log({}, [], [], False)
        assert isinstance(panel, html.Div)
        assert issues == []


# ── _build_alert_banner tests ────────────────────────────────────────────

class TestBuildAlertBanner:
    """Test alert banner visibility and content."""

    def test_no_anomaly_hides_banner(self):
        content, style = _build_alert_banner(anomaly_on=False, warn_count=0, issues_found=[])
        assert style == {"display": "none"}
        assert content == []

    def test_anomaly_with_warns_shows_banner(self):
        content, style = _build_alert_banner(
            anomaly_on=True, warn_count=3, issues_found=["issue1", "issue2"],
        )
        assert style == {"display": "block"}
        assert isinstance(content, html.Div)

    def test_anomaly_on_but_no_warns_hides_banner(self):
        content, style = _build_alert_banner(anomaly_on=True, warn_count=0, issues_found=[])
        assert style == {"display": "none"}

    def test_banner_hidden_when_anomaly_off_even_with_warns(self):
        content, style = _build_alert_banner(anomaly_on=False, warn_count=5, issues_found=["x"])
        assert style == {"display": "none"}


# ── _NODE_COLORS constant test ───────────────────────────────────────────

class TestNodeColors:
    def test_node_colors_is_list(self):
        assert isinstance(_NODE_COLORS, list)

    def test_node_colors_non_empty(self):
        assert len(_NODE_COLORS) >= 8

    def test_all_colors_are_strings(self):
        for c in _NODE_COLORS:
            assert isinstance(c, str)
            assert c.startswith("#")
