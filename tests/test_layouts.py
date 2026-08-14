"""
tests/test_layouts.py — Tests for layout module imports and structure.

Verifies that:
  1. Every layout module can be imported without error
  2. Each module's main variable exists and is a Dash component
  3. Tab variables that should have IDs have the correct ones
  4. Children structure is non-empty for all tabs
  5. The main tab_layout wires all sub-tabs together
"""

import importlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# We need Dash component base types for isinstance checks
from dash.development.base_component import Component

# =====================================================================
# Registry: (module_path, variable_name, expected_id_or_None)
# =====================================================================

_LAYOUT_MODULES = [
    ("layouts.alerts",              "alert_bell",             None),
    ("layouts.alerts",              "alert_panel",            "alert-panel"),
    ("layouts.benchmarks",          "tab_benchmarks",         "tab-benchmarks"),
    ("layouts.bmc_firmware",        "tab_bmc",                "tab-bmc"),
    ("layouts.compare",             "tab_compare",            "tab-compare"),
    ("layouts.grafana_dashboard",   "tab_grafana",            "tab-grafana"),
    ("layouts.hardware",            "tab_hardware",           "tab-hardware"),
    ("layouts.history",             "tab_history",            "tab-history"),
    ("layouts.ib_network",          "tab_network",            "tab-network"),
    ("layouts.main",                "tab_layout",             None),
    ("layouts.node_compare",        "tab_node_compare",       "tab-node-compare"),
    ("layouts.nvidia_benchmarks",   "tab_nvidia_benchmarks",  "tab-nvidia-benchmarks"),
    ("layouts.overview",            "tab_overview",            "tab-overview"),
    ("layouts.pre_install",         "tab_checklist",           "tab-checklist"),
    ("layouts.stress_test",         "tab_stress",              "tab-stress"),
]

# Tab-only entries (those with an explicit ID)
_TAB_MODULES = [(m, v, eid) for m, v, eid in _LAYOUT_MODULES if eid is not None]


# =====================================================================
# Import tests
# =====================================================================

class TestLayoutImports:
    """Every layout module should import cleanly."""

    @pytest.mark.parametrize("mod_path,var_name,_", _LAYOUT_MODULES,
                             ids=[f"{m}.{v}" for m, v, _ in _LAYOUT_MODULES])
    def test_module_importable(self, mod_path, var_name, _):
        mod = importlib.import_module(mod_path)
        assert mod is not None

    @pytest.mark.parametrize("mod_path,var_name,_", _LAYOUT_MODULES,
                             ids=[f"{m}.{v}" for m, v, _ in _LAYOUT_MODULES])
    def test_variable_exists(self, mod_path, var_name, _):
        mod = importlib.import_module(mod_path)
        assert hasattr(mod, var_name), f"{mod_path} missing {var_name}"

    @pytest.mark.parametrize("mod_path,var_name,_", _LAYOUT_MODULES,
                             ids=[f"{m}.{v}" for m, v, _ in _LAYOUT_MODULES])
    def test_variable_is_dash_component(self, mod_path, var_name, _):
        mod = importlib.import_module(mod_path)
        obj = getattr(mod, var_name)
        assert isinstance(obj, Component), (
            f"{mod_path}.{var_name} is {type(obj).__name__}, not a Dash Component"
        )


# =====================================================================
# ID tests
# =====================================================================

class TestLayoutIDs:
    """Tabs with expected IDs should match exactly."""

    @pytest.mark.parametrize("mod_path,var_name,expected_id", _TAB_MODULES,
                             ids=[f"{m}.{v}" for m, v, _ in _TAB_MODULES])
    def test_tab_id_correct(self, mod_path, var_name, expected_id):
        mod = importlib.import_module(mod_path)
        obj = getattr(mod, var_name)
        actual_id = getattr(obj, "id", None)
        assert actual_id == expected_id, (
            f"{mod_path}.{var_name}.id = {actual_id!r}, expected {expected_id!r}"
        )


# =====================================================================
# Children / structure tests
# =====================================================================

class TestLayoutChildren:
    """Tab components should have non-empty children."""

    @pytest.mark.parametrize("mod_path,var_name,_", _TAB_MODULES,
                             ids=[f"{m}.{v}" for m, v, _ in _TAB_MODULES])
    def test_tab_has_children(self, mod_path, var_name, _):
        mod = importlib.import_module(mod_path)
        obj = getattr(mod, var_name)
        children = getattr(obj, "children", None)
        assert children is not None and children != [], (
            f"{mod_path}.{var_name} has no children"
        )

    def test_main_layout_has_children(self):
        from layouts.main import tab_layout
        assert getattr(tab_layout, "children", None)


# =====================================================================
# Main layout wiring
# =====================================================================

class TestMainLayout:
    """The root tab_layout should contain all sub-tab panels."""

    def _find_ids_recursive(self, component, found=None):
        """Walk the component tree and collect all IDs."""
        if found is None:
            found = set()
        cid = getattr(component, "id", None)
        if cid:
            found.add(cid)
        children = getattr(component, "children", None)
        if isinstance(children, (list, tuple)):
            for child in children:
                if isinstance(child, Component):
                    self._find_ids_recursive(child, found)
        elif isinstance(children, Component):
            self._find_ids_recursive(children, found)
        return found

    def test_main_contains_all_tab_ids(self):
        from layouts.main import tab_layout
        all_ids = self._find_ids_recursive(tab_layout)
        expected_tab_ids = [
            "tab-overview", "tab-hardware", "tab-benchmarks",
            "tab-compare", "tab-grafana", "tab-history",
            "tab-checklist", "tab-stress",
        ]
        for tid in expected_tab_ids:
            assert tid in all_ids, f"tab_layout is missing sub-tab '{tid}'"

    def test_main_contains_alert_panel(self):
        from layouts.main import tab_layout
        all_ids = self._find_ids_recursive(tab_layout)
        assert "alert-panel" in all_ids

    def test_main_contains_stores(self):
        """Key dcc.Store components should be present."""
        from layouts.main import tab_layout
        all_ids = self._find_ids_recursive(tab_layout)
        for store_id in ("selected-node", "active-tab"):
            assert store_id in all_ids, f"Missing dcc.Store '{store_id}'"

    def test_main_contains_intervals(self):
        """Polling intervals should be present."""
        from layouts.main import tab_layout
        all_ids = self._find_ids_recursive(tab_layout)
        assert "health-poll-interval" in all_ids or "auto-refresh" in all_ids


# =====================================================================
# Type-specific tests
# =====================================================================

class TestLayoutTypes:
    """Verify that layout variables are the expected Dash HTML type."""

    def test_all_tabs_are_html_div(self):
        from dash import html
        for mod_path, var_name, _expected_id in _TAB_MODULES:
            mod = importlib.import_module(mod_path)
            obj = getattr(mod, var_name)
            assert isinstance(obj, html.Div), (
                f"{mod_path}.{var_name} is {type(obj).__name__}, expected html.Div"
            )

    def test_alert_bell_is_div(self):
        from dash import html

        from layouts.alerts import alert_bell
        assert isinstance(alert_bell, html.Div)

    def test_alert_panel_is_div(self):
        from dash import html

        from layouts.alerts import alert_panel
        assert isinstance(alert_panel, html.Div)
