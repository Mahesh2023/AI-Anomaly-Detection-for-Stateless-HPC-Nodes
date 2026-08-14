"""
Tests for callbacks/grafana_dashboard.py — Grafana monitoring tab callback.

Covers:
  _DASHBOARD_PATH constant, _reload_grafana callback logic
"""

from __future__ import annotations

import pytest
from dash.exceptions import PreventUpdate

from callbacks.grafana_dashboard import _DASHBOARD_PATH, _reload_grafana

# ── _DASHBOARD_PATH constant tests ──────────────────────────────────────

class TestDashboardPath:
    def test_is_string(self):
        assert isinstance(_DASHBOARD_PATH, str)

    def test_starts_with_slash(self):
        assert _DASHBOARD_PATH.startswith("/")

    def test_contains_dashboard_identifier(self):
        assert "hpc-cluster-overview" in _DASHBOARD_PATH

    def test_has_kiosk_param(self):
        assert "kiosk" in _DASHBOARD_PATH


# ── _reload_grafana tests ────────────────────────────────────────────────

class TestReloadGrafana:
    def test_no_clicks_raises_prevent_update(self):
        with pytest.raises(PreventUpdate):
            _reload_grafana(0, "http://localhost:3000")

    def test_none_clicks_raises_prevent_update(self):
        with pytest.raises(PreventUpdate):
            _reload_grafana(None, "http://localhost:3000")

    def test_empty_url_returns_no_update(self):
        from dash import no_update
        iframe, status, link_dash, link_admin = _reload_grafana(1, "")
        assert iframe is no_update
        assert "Please enter" in status

    def test_valid_url_returns_iframe_src(self):
        url = "http://grafana.local:3000"
        iframe, status, link_dash, link_admin = _reload_grafana(1, url)
        assert iframe.startswith(url)
        assert _DASHBOARD_PATH in iframe
        assert f"Loaded: {url}" == status

    def test_trailing_slash_stripped(self):
        url = "http://grafana.local:3000/"
        iframe, status, link_dash, link_admin = _reload_grafana(1, url)
        assert "//" not in iframe.replace("http://", "")

    def test_admin_link(self):
        url = "http://grafana.local:3000"
        _, _, _, link_admin = _reload_grafana(1, url)
        assert link_admin == f"{url}/admin"

    def test_dashboard_link(self):
        url = "http://grafana.local:3000"
        _, _, link_dash, _ = _reload_grafana(1, url)
        assert "hpc-cluster-overview" in link_dash
