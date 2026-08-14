"""Tests for components/cluster_info.py — cluster badge and info panel."""
from __future__ import annotations

import os
from unittest.mock import MagicMock, patch

from dash import html

# ── build_cluster_badge ──────────────────────────────────────────────────

class TestBuildClusterBadge:
    """Verify build_cluster_badge returns correct structure."""

    def test_returns_div(self):
        from components.cluster_info import build_cluster_badge
        badge = build_cluster_badge()
        assert isinstance(badge, html.Div)

    def test_has_correct_id(self):
        from components.cluster_info import build_cluster_badge
        badge = build_cluster_badge()
        assert badge.id == "cluster-badge"

    def test_has_span_child(self):
        from components.cluster_info import build_cluster_badge
        badge = build_cluster_badge()
        assert len(badge.children) == 1
        assert isinstance(badge.children[0], html.Span)

    @patch.dict(os.environ, {"HPC_CLUSTER_TYPE": "slurm"}, clear=False)
    def test_slurm_badge_text(self):
        with patch("providers.factory.get_provider", side_effect=RuntimeError):
            from components.cluster_info import _get_cluster_info
            ct, name = _get_cluster_info()
            assert name == "SLURM"

    @patch.dict(os.environ, {"HPC_CLUSTER_TYPE": "kubernetes"}, clear=False)
    def test_kubernetes_badge_text(self):
        with patch("providers.factory.get_provider", side_effect=RuntimeError):
            from components.cluster_info import _get_cluster_info
            ct, name = _get_cluster_info()
            assert name == "Kubernetes"

    @patch.dict(os.environ, {"HPC_CLUSTER_TYPE": "standalone"}, clear=False)
    def test_standalone_badge_text(self):
        with patch("providers.factory.get_provider", side_effect=RuntimeError):
            from components.cluster_info import _get_cluster_info
            ct, name = _get_cluster_info()
            assert name == "Standalone"

    def test_badge_has_inline_block_style(self):
        from components.cluster_info import build_cluster_badge
        badge = build_cluster_badge()
        assert badge.style["display"] == "inline-block"

    def test_badge_span_has_background_color(self):
        from components.cluster_info import build_cluster_badge
        badge = build_cluster_badge()
        span = badge.children[0]
        assert "backgroundColor" in span.style

    def test_badge_span_has_uppercase(self):
        from components.cluster_info import build_cluster_badge
        badge = build_cluster_badge()
        span = badge.children[0]
        assert span.style.get("textTransform") == "uppercase"


# ── build_cluster_info_panel ─────────────────────────────────────────────

class TestBuildClusterInfoPanel:
    """Verify build_cluster_info_panel returns correct structure."""

    def test_returns_div(self):
        from components.cluster_info import build_cluster_info_panel
        panel = build_cluster_info_panel()
        assert isinstance(panel, html.Div)

    def test_has_correct_id(self):
        from components.cluster_info import build_cluster_info_panel
        panel = build_cluster_info_panel()
        assert panel.id == "cluster-info-panel"

    def test_has_h4_title(self):
        from components.cluster_info import build_cluster_info_panel
        panel = build_cluster_info_panel()
        h4 = panel.children[0]
        assert isinstance(h4, html.H4)
        assert "Cluster Configuration" in str(h4.children)

    def test_has_info_rows(self):
        from components.cluster_info import build_cluster_info_panel
        panel = build_cluster_info_panel()
        rows_div = panel.children[1]
        assert isinstance(rows_div, html.Div)
        assert len(rows_div.children) >= 2  # Type + Status at minimum

    def test_panel_background_color(self):
        from components.cluster_info import build_cluster_info_panel
        panel = build_cluster_info_panel()
        assert panel.style["backgroundColor"] == "#1a1a2e"


# ── _info_row ────────────────────────────────────────────────────────────

class TestInfoRow:
    """Verify _info_row helper function."""

    def test_returns_div(self):
        from components.cluster_info import _info_row
        row = _info_row("Label", "Value")
        assert isinstance(row, html.Div)

    def test_has_label_and_value_spans(self):
        from components.cluster_info import _info_row
        row = _info_row("Test", "Value")
        assert len(row.children) == 2
        assert isinstance(row.children[0], html.Span)
        assert isinstance(row.children[1], html.Span)

    def test_label_text(self):
        from components.cluster_info import _info_row
        row = _info_row("MyLabel", "Val")
        assert "MyLabel:" in row.children[0].children

    def test_value_id_when_provided(self):
        from components.cluster_info import _info_row
        row = _info_row("L", "V", id="my-id")
        assert row.children[1].id == "my-id"

    def test_no_id_when_not_provided(self):
        from components.cluster_info import _info_row
        row = _info_row("L", "V")
        assert not hasattr(row.children[1], "id") or row.children[1].id is None


# ── _get_cluster_info ────────────────────────────────────────────────────

class TestGetClusterInfo:
    """Verify _get_cluster_info helper."""

    def test_returns_tuple(self):
        from components.cluster_info import _get_cluster_info
        result = _get_cluster_info()
        assert isinstance(result, tuple)
        assert len(result) == 2

    @patch.dict(os.environ, {"HPC_CLUSTER_TYPE": "k8s"}, clear=False)
    def test_k8s_alias(self):
        with patch("providers.factory.get_provider", side_effect=RuntimeError):
            from components.cluster_info import _get_cluster_info
            ct, name = _get_cluster_info()
            assert name == "Kubernetes"

    def test_provider_success(self):
        mock_provider = MagicMock()
        mock_provider.cluster_type.value = "kubernetes"
        mock_provider.name = "Kubernetes"
        with patch("providers.factory.get_provider", return_value=mock_provider):
            from components.cluster_info import _get_cluster_info
            ct, name = _get_cluster_info()
            assert ct == "kubernetes"
            assert name == "Kubernetes"


# ── _get_setting ─────────────────────────────────────────────────────────

class TestGetSetting:
    """Verify _get_setting helper."""

    def test_returns_default_when_no_settings(self):
        from components.cluster_info import _get_setting
        with patch("components.cluster_info.settings", create=True, side_effect=ImportError):
            result = _get_setting("NONEXISTENT", "fallback")
            # Should not crash
            assert isinstance(result, str)

    def test_returns_setting_value(self):
        from components.cluster_info import _get_setting
        result = _get_setting("SLURM_CONTROLLER", "default")
        assert isinstance(result, str)
        assert len(result) > 0
