"""
tests/test_smoke.py — Smoke tests verifying the Dash app can be constructed.

Tests that app.py creates a valid Dash app, the main layout renders,
callback modules register properly, and the Flask server has expected routes.
"""
from __future__ import annotations

import importlib
import importlib.util
import sys
from pathlib import Path
from unittest.mock import MagicMock

from tests.conftest import collect_component_ids

_PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_PROJECT))


def _ensure_real_app_module():
    """Restore the real ``app`` module if another test replaced it with a Mock.

    test_node_compare.py injects ``sys.modules["app"] = MagicMock(...)`` at
    module-load time so ``@app.callback`` decorators become no-ops.  That mock
    persists for the whole pytest session and makes our smoke tests see a fake
    ``app.app``.  This helper detects the situation and reimports from disk.
    """
    app_mod = sys.modules.get("app")
    if app_mod is not None and isinstance(app_mod, MagicMock):
        # Remove the mock entry so Python reimports from the real file.
        del sys.modules["app"]
    # (Re)import to make sure the real module is loaded.
    import app as real_app  # noqa: F811
    if not hasattr(real_app, "__file__"):
        # Still fake — load explicitly from file.
        del sys.modules["app"]
        spec = importlib.util.spec_from_file_location(
            "app", str(_PROJECT / "app.py"),
        )
        real_app = importlib.util.module_from_spec(spec)
        sys.modules["app"] = real_app
        spec.loader.exec_module(real_app)


_ensure_real_app_module()


# ═══════════════════════════════════════════════════════════════════
# 1) App construction
# ═══════════════════════════════════════════════════════════════════

class TestAppConstruction:
    """Verify app.py creates a valid Dash app."""

    def test_app_module_imports(self):
        """app module can be imported."""
        import app as app_mod
        assert hasattr(app_mod, "app")

    def test_app_is_dash_instance(self):
        """app.app should be a Dash instance."""
        import dash

        from app import app
        assert isinstance(app, dash.Dash)

    def test_app_has_title(self):
        """app should have a meaningful title."""
        from app import app
        assert app.title is not None
        assert len(app.title) > 0
        assert "HPC" in app.title

    def test_app_suppress_callback_exceptions(self):
        """app should have suppress_callback_exceptions=True for multi-page."""
        from app import app
        assert app.config.suppress_callback_exceptions is True

    def test_app_has_custom_index_string(self):
        """app should have a custom index_string template."""
        from app import app
        assert app.index_string is not None
        assert "{%app_entry%}" in app.index_string
        assert "{%config%}" in app.index_string
        assert "{%scripts%}" in app.index_string


# ═══════════════════════════════════════════════════════════════════
# 2) Layout rendering
# ═══════════════════════════════════════════════════════════════════

class TestLayoutRendering:
    """Verify that layout modules can be imported and produce valid components."""

    def test_main_layout_importable(self):
        """layouts.main.tab_layout should be importable."""
        from layouts.main import tab_layout
        assert tab_layout is not None

    def test_main_layout_is_html_div(self):
        """tab_layout should be an html.Div component."""
        from dash import html

        from layouts.main import tab_layout
        assert isinstance(tab_layout, html.Div)

    def test_overview_layout_importable(self):
        """layouts.overview.tab_overview should be importable."""
        from layouts.overview import tab_overview
        assert tab_overview is not None

    def test_alerts_layout_importable(self):
        """layouts.alerts.alert_panel should be importable."""
        from layouts.alerts import alert_panel
        assert alert_panel is not None

    def test_compare_layout_importable(self):
        """layouts.compare.tab_compare should be importable."""
        from layouts.compare import tab_compare
        assert tab_compare is not None

    def test_history_layout_importable(self):
        """layouts.history.tab_history should be importable."""
        from layouts.history import tab_history
        assert tab_history is not None

    def test_compare_node_compare_layout_importable(self):
        """layouts.node_compare.tab_node_compare should still be importable."""
        from layouts.node_compare import tab_node_compare
        assert tab_node_compare is not None

    def test_main_layout_contains_key_store_ids(self):
        """tab_layout should contain essential dcc.Store components."""
        from layouts.main import tab_layout

        ids = collect_component_ids(tab_layout)

        expected_ids = {
            "active-tab", "anomaly-mode", "event-log-store",
            "timeseries-store", "auto-refresh", "alert-check-ts",
            "alert-clear-trigger",
        }
        for eid in expected_ids:
            assert eid in ids, f"Expected id '{eid}' not found in layout"


# ═══════════════════════════════════════════════════════════════════
# 3) Callback module registration
# ═══════════════════════════════════════════════════════════════════

class TestCallbackRegistration:
    """Verify callback modules can be imported and register callbacks."""

    def test_callbacks_init_imports_all_modules(self):
        """callbacks/__init__.py should import all callback modules."""
        import callbacks
        expected_modules = [
            "alerts", "bmc_config", "bmc_firmware",
            "comparison", "grafana_dashboard", "history", "ib_network",
            "max_power", "navigation", "node_compare", "nvidia_benchmarks",
            "overview", "overview_hw", "pre_install", "setup", "stress_test",
        ]
        for mod_name in expected_modules:
            assert hasattr(callbacks, mod_name), \
                f"callbacks.{mod_name} not imported"

    def test_overview_callbacks_registered(self):
        """Overview callback module should register callbacks with the app."""
        # Other test files may have imported callbacks with a mocked app,
        # so the real app's callback_map can be empty.  Reload one callback
        # module against the real app to verify registration works.
        import callbacks.overview  # noqa: F401
        from app import app
        if len(app.callback_map) == 0:
            importlib.reload(callbacks.overview)
        assert len(app.callback_map) > 0

    def test_app_has_multiple_callbacks(self):
        """The app should have many registered callbacks."""
        # Re-register all callback modules with the real app if needed.
        import callbacks
        from app import app
        if len(app.callback_map) < 15:
            # Reload each callback submodule so decorators hit the real app.
            for attr_name in dir(callbacks):
                sub = getattr(callbacks, attr_name)
                if hasattr(sub, "__file__") and sub.__file__ and "callbacks" in sub.__file__:
                    try:
                        importlib.reload(sub)
                    except ImportError:
                        pass  # module was loaded outside normal import machinery
        assert len(app.callback_map) >= 15


# ═══════════════════════════════════════════════════════════════════
# 4) Flask server basics
# ═══════════════════════════════════════════════════════════════════

class TestFlaskServer:
    """Verify the Flask server underlying the Dash app."""

    def test_flask_server_exists(self):
        """app.server should be a Flask instance."""
        from flask import Flask

        from app import app
        assert isinstance(app.server, Flask)

    def test_flask_server_test_client(self):
        """Flask test client should be creatable."""
        from app import app
        client = app.server.test_client()
        assert client is not None

    def test_dash_routes_registered(self):
        """The Flask server should have Dash's core routes."""
        from app import app
        rules = [rule.rule for rule in app.server.url_map.iter_rules()]
        assert "/" in rules or "/<path:path>" in rules

    def test_server_name_matches_app(self):
        """Flask server name should be based on the app module."""
        from app import app
        assert app.server.name is not None


# ═══════════════════════════════════════════════════════════════════
# 5) Component modules
# ═══════════════════════════════════════════════════════════════════

class TestComponentModules:
    """Verify UI component modules are importable."""

    def test_header_module(self):
        """components.header should export header_bar and alert_banner."""
        from components.header import alert_banner, header_bar
        assert header_bar is not None
        assert alert_banner is not None

    def test_sidebar_module(self):
        """components.sidebar should export sidebar."""
        from components.sidebar import sidebar
        assert sidebar is not None

    def test_ui_helpers_module(self):
        """components.ui_helpers should export key functions."""
        from components.ui_helpers import (
            empty_fig,
            page_banner,
            skeleton_loading,
        )
        assert callable(empty_fig)
        assert callable(page_banner)
        assert callable(skeleton_loading)

    def test_empty_fig_returns_figure(self):
        """empty_fig() should return a Plotly Figure."""
        import plotly.graph_objs as go

        from components.ui_helpers import empty_fig
        fig = empty_fig()
        assert isinstance(fig, go.Figure)
