"""
Tests for responsive sidebar, sidebar toggle, and data_table wrapper.

Covers:
  components/sidebar.py — responsive sidebar with toggle mechanism
  components/data_table.py — future-proof DataTable wrapper
  callbacks/sidebar.py — sidebar toggle callback
  assets/theme.css — responsive CSS rules
"""
from __future__ import annotations

from pathlib import Path

from dash import dcc, html

# ══════════════════════════════════════════════════════════════════════════
# Sidebar structure tests
# ══════════════════════════════════════════════════════════════════════════


class TestSidebarStructure:
    """Verify the sidebar component builds correctly and has required elements."""

    def test_sidebar_builds_without_error(self):
        """Importing sidebar should not raise."""
        from components.sidebar import sidebar
        assert sidebar is not None

    def test_sidebar_is_div(self):
        from components.sidebar import sidebar
        assert isinstance(sidebar, html.Div)

    def test_sidebar_has_id(self):
        """The sidebar must have id='sidebar' for CSS and callbacks."""
        from components.sidebar import sidebar
        assert sidebar.id == "sidebar"

    def test_sidebar_has_correct_default_width(self):
        """Default inline width must be 215px."""
        from components.sidebar import sidebar
        assert sidebar.style["width"] == "215px"

    def test_sidebar_has_fixed_position(self):
        from components.sidebar import sidebar
        assert sidebar.style["position"] == "fixed"

    def test_sidebar_has_flex_column(self):
        from components.sidebar import sidebar
        assert sidebar.style["flexDirection"] == "column"

    def test_sidebar_z_index(self):
        from components.sidebar import sidebar
        assert sidebar.style["zIndex"] == 1000


# ══════════════════════════════════════════════════════════════════════════
# Toggle button tests
# ══════════════════════════════════════════════════════════════════════════


class TestSidebarToggleButton:
    """The sidebar must contain a toggle button for manual collapse/expand."""

    def _find_toggle_btn(self, children):
        """Recursively search for the toggle button in the component tree."""
        if children is None:
            return None
        if isinstance(children, html.Button) and getattr(children, "id", None) == "sidebar-toggle-btn":
            return children
        if isinstance(children, (list, tuple)):
            for child in children:
                result = self._find_toggle_btn(child)
                if result is not None:
                    return result
        if hasattr(children, "children"):
            return self._find_toggle_btn(children.children)
        return None

    def test_toggle_button_exists(self):
        from components.sidebar import sidebar
        btn = self._find_toggle_btn(sidebar.children)
        assert btn is not None, "Toggle button with id='sidebar-toggle-btn' not found in sidebar"

    def test_toggle_button_has_id(self):
        from components.sidebar import sidebar
        btn = self._find_toggle_btn(sidebar.children)
        assert btn.id == "sidebar-toggle-btn"

    def test_toggle_button_initial_n_clicks(self):
        from components.sidebar import sidebar
        btn = self._find_toggle_btn(sidebar.children)
        assert btn.n_clicks == 0


# ══════════════════════════════════════════════════════════════════════════
# Sidebar store tests
# ══════════════════════════════════════════════════════════════════════════


class TestSidebarStore:
    """A dcc.Store must track the sidebar's expanded/collapsed state."""

    def test_sidebar_store_exists(self):
        from components.sidebar import sidebar_store
        assert sidebar_store is not None

    def test_sidebar_store_is_dcc_store(self):
        from components.sidebar import sidebar_store
        assert isinstance(sidebar_store, dcc.Store)

    def test_sidebar_store_id(self):
        from components.sidebar import sidebar_store
        assert sidebar_store.id == "sidebar-state"

    def test_sidebar_store_default_data(self):
        from components.sidebar import sidebar_store
        assert sidebar_store.data == "expanded"


# ══════════════════════════════════════════════════════════════════════════
# Main layout integration tests
# ══════════════════════════════════════════════════════════════════════════


class TestMainLayoutIntegration:
    """The main layout must include sidebar store and correctly ID'd content area."""

    def _find_component_by_id(self, children, target_id):
        """Recursively find a component by its id."""
        if children is None:
            return None
        if hasattr(children, "id") and children.id == target_id:
            return children
        if isinstance(children, (list, tuple)):
            for child in children:
                result = self._find_component_by_id(child, target_id)
                if result is not None:
                    return result
        if hasattr(children, "children"):
            return self._find_component_by_id(children.children, target_id)
        return None

    def test_sidebar_store_in_layout(self):
        from layouts.main import tab_layout
        store = self._find_component_by_id(tab_layout, "sidebar-state")
        assert store is not None, "sidebar-state store not found in main layout"

    def test_main_content_has_id(self):
        from layouts.main import tab_layout
        main = self._find_component_by_id(tab_layout, "main-content")
        assert main is not None, "main-content div not found in layout"

    def test_main_content_default_margin(self):
        from layouts.main import tab_layout
        main = self._find_component_by_id(tab_layout, "main-content")
        assert main.style["marginLeft"] == "215px"

    def test_header_bar_has_id(self):
        from layouts.main import tab_layout
        hdr = self._find_component_by_id(tab_layout, "header-bar")
        assert hdr is not None, "header-bar not found in layout"


# ══════════════════════════════════════════════════════════════════════════
# Responsive CSS tests
# ══════════════════════════════════════════════════════════════════════════


class TestResponsiveCSS:
    """The theme CSS must include responsive breakpoints and transition rules."""

    @staticmethod
    def _read_css():
        css_path = Path(__file__).resolve().parent.parent / "assets" / "theme.css"
        return css_path.read_text()

    def test_css_has_transition_for_sidebar(self):
        css = self._read_css()
        assert "transition" in css
        assert "#sidebar" in css

    def test_css_has_small_screen_media_query(self):
        css = self._read_css()
        assert "@media" in css
        assert "max-width: 767px" in css

    def test_css_has_medium_screen_media_query(self):
        css = self._read_css()
        assert "min-width: 768px" in css
        assert "max-width: 1199px" in css

    def test_css_has_collapsed_class(self):
        css = self._read_css()
        assert ".sidebar-collapsed" in css

    def test_css_collapsed_width_40px(self):
        css = self._read_css()
        assert "width: 40px" in css

    def test_css_medium_width_180px(self):
        css = self._read_css()
        assert "width: 180px" in css

    def test_css_transition_on_main_content(self):
        css = self._read_css()
        assert "#main-content" in css
        assert "transition" in css

    def test_css_collapsed_sibling_selectors(self):
        """Collapsed sidebar must adjust sibling elements via CSS ~ selector."""
        css = self._read_css()
        assert ".sidebar-collapsed ~ #main-content" in css
        assert ".sidebar-collapsed ~ #header-bar" in css


# ══════════════════════════════════════════════════════════════════════════
# Sidebar toggle callback tests
# ══════════════════════════════════════════════════════════════════════════


class TestSidebarToggleCallback:
    """The toggle callback must flip sidebar state and set className."""

    def test_toggle_expand_to_collapse(self):
        from callbacks.navigation import toggle_sidebar
        new_state, class_name = toggle_sidebar(1, "expanded")
        assert new_state == "collapsed"
        assert class_name == "sidebar-collapsed"

    def test_toggle_collapse_to_expand(self):
        from callbacks.navigation import toggle_sidebar
        new_state, class_name = toggle_sidebar(2, "collapsed")
        assert new_state == "expanded"
        assert class_name == ""

    def test_toggle_preserves_state_type(self):
        from callbacks.navigation import toggle_sidebar
        new_state, _ = toggle_sidebar(1, "expanded")
        assert isinstance(new_state, str)

    def test_toggle_round_trip(self):
        from callbacks.navigation import toggle_sidebar
        state1, cls1 = toggle_sidebar(1, "expanded")
        state2, cls2 = toggle_sidebar(2, state1)
        assert state2 == "expanded"
        assert cls2 == ""


# ══════════════════════════════════════════════════════════════════════════
# DataTable wrapper tests
# ══════════════════════════════════════════════════════════════════════════


class TestCreateTable:
    """Tests for the future-proof data table wrapper."""

    def _sample_cols(self):
        return [
            {"name": "Node", "id": "node"},
            {"name": "Status", "id": "status"},
        ]

    def _sample_data(self):
        return [
            {"node": "node001", "status": "OK"},
            {"node": "node002", "status": "WARN"},
        ]

    def test_create_table_returns_datatable(self):
        from components.data_table import create_table
        table = create_table(id="t1", columns=self._sample_cols(), data=self._sample_data())
        from dash import dash_table
        assert isinstance(table, dash_table.DataTable)

    def test_create_table_id(self):
        from components.data_table import create_table
        table = create_table(id="my-table", columns=self._sample_cols(), data=self._sample_data())
        assert table.id == "my-table"

    def test_create_table_default_page_size(self):
        from components.data_table import create_table
        table = create_table(id="t1", columns=self._sample_cols(), data=self._sample_data())
        assert table.page_size == 20

    def test_create_table_custom_page_size(self):
        from components.data_table import create_table
        table = create_table(id="t1", columns=self._sample_cols(), data=self._sample_data(), page_size=50)
        assert table.page_size == 50

    def test_create_table_sort_action(self):
        from components.data_table import create_table
        table = create_table(id="t1", columns=self._sample_cols(), data=self._sample_data())
        assert table.sort_action == "native"

    def test_create_table_filter_action(self):
        from components.data_table import create_table
        table = create_table(id="t1", columns=self._sample_cols(), data=self._sample_data())
        assert table.filter_action == "native"

    def test_create_table_default_style_table_overflow(self):
        from components.data_table import create_table
        table = create_table(id="t1", columns=self._sample_cols(), data=self._sample_data())
        assert table.style_table["overflowX"] == "auto"

    def test_create_table_default_style_cell(self):
        from components.data_table import create_table
        table = create_table(id="t1", columns=self._sample_cols(), data=self._sample_data())
        assert table.style_cell["fontFamily"] == "monospace"
        assert table.style_cell["textAlign"] == "left"

    def test_create_table_default_style_header(self):
        from components.data_table import create_table
        table = create_table(id="t1", columns=self._sample_cols(), data=self._sample_data())
        assert table.style_header["fontWeight"] == "bold"

    def test_create_table_custom_style_table_merge(self):
        from components.data_table import create_table
        table = create_table(
            id="t1", columns=self._sample_cols(), data=self._sample_data(),
            style_table={"maxHeight": "400px"},
        )
        assert table.style_table["overflowX"] == "auto"
        assert table.style_table["maxHeight"] == "400px"

    def test_create_table_custom_style_cell_merge(self):
        from components.data_table import create_table
        table = create_table(
            id="t1", columns=self._sample_cols(), data=self._sample_data(),
            style_cell={"fontSize": "16px"},
        )
        # Custom overrides default
        assert table.style_cell["fontSize"] == "16px"
        # Default preserved
        assert table.style_cell["textAlign"] == "left"

    def test_create_table_style_data_conditional_default(self):
        from components.data_table import create_table
        table = create_table(id="t1", columns=self._sample_cols(), data=self._sample_data())
        assert table.style_data_conditional == []

    def test_create_table_kwargs_passed_through(self):
        from components.data_table import create_table
        table = create_table(
            id="t1", columns=self._sample_cols(), data=self._sample_data(),
            row_selectable="single",
        )
        assert table.row_selectable == "single"

    def test_create_table_empty_data(self):
        from components.data_table import create_table
        table = create_table(id="t1", columns=self._sample_cols(), data=[])
        assert table.data == []


class TestCreateTableMissingDashTable:
    """When dash_table is not available, create_table should return a fallback."""

    def test_fallback_when_dash_table_missing(self):
        import components.data_table as dt_mod

        # Save originals
        orig_has = dt_mod._HAS_DASH_TABLE

        try:
            dt_mod._HAS_DASH_TABLE = False
            result = dt_mod.create_table(
                id="t1",
                columns=[{"name": "A", "id": "a"}],
                data=[{"a": 1}],
            )
            assert isinstance(result, html.Div)
            assert "not available" in result.children.lower()
            assert result.style["color"] == "red"
        finally:
            dt_mod._HAS_DASH_TABLE = orig_has

    def test_has_dash_table_flag_is_true(self):
        """In our test environment dash_table should be available."""
        from components.data_table import _HAS_DASH_TABLE
        assert _HAS_DASH_TABLE is True
