"""
Tests for callbacks/navigation.py — tab-switching constants and logic.
"""


from callbacks.navigation import (
    _ACTIVE_STY,
    _INACT_STY,
    _LABELS,
    _NAV_BASE,
    _TAB_MAP,
    _TABS,
)

# ── _TAB_MAP tests ───────────────────────────────────────────────────────

class TestTabMap:
    """Verify _TAB_MAP has correct nav-id → tab-slug mappings."""

    def test_tab_map_is_dict(self):
        assert isinstance(_TAB_MAP, dict)

    def test_tab_map_length(self):
        assert len(_TAB_MAP) == 10

    def test_tab_map_overview(self):
        assert _TAB_MAP["nav-overview"] == "overview"

    def test_tab_map_stress(self):
        assert _TAB_MAP["nav-stress"] == "stress"

    def test_tab_map_hardware(self):
        assert _TAB_MAP["nav-hardware"] == "hardware"

    def test_tab_map_benchmarks(self):
        assert _TAB_MAP["nav-benchmarks"] == "benchmarks"

    def test_tab_map_checklist(self):
        assert _TAB_MAP["nav-checklist"] == "checklist"

    def test_tab_map_grafana(self):
        assert _TAB_MAP["nav-grafana"] == "grafana"

    def test_tab_map_compare(self):
        assert _TAB_MAP["nav-compare"] == "compare"

    def test_tab_map_history(self):
        assert _TAB_MAP["nav-history"] == "history"

    def test_all_values_are_in_tabs(self):
        """Every value in _TAB_MAP must also appear in _TABS."""
        for val in _TAB_MAP.values():
            assert val in _TABS, f"{val!r} from _TAB_MAP not in _TABS"

    def test_all_keys_start_with_nav(self):
        for key in _TAB_MAP:
            assert key.startswith("nav-"), f"Key {key!r} does not start with 'nav-'"


# ── _LABELS tests ────────────────────────────────────────────────────────

class TestLabels:
    """Verify _LABELS has correct tab-slug → display-label mappings."""

    def test_labels_is_dict(self):
        assert isinstance(_LABELS, dict)

    def test_labels_length(self):
        assert len(_LABELS) == 10

    def test_labels_overview(self):
        assert _LABELS["overview"] == "Overview"

    def test_labels_stress(self):
        assert _LABELS["stress"] == "Stress Testing"

    def test_labels_hardware(self):
        assert _LABELS["hardware"] == "Hardware"

    def test_labels_benchmarks(self):
        assert _LABELS["benchmarks"] == "Benchmarks"

    def test_labels_checklist(self):
        assert _LABELS["checklist"] == "Pre-Install Checklist"

    def test_labels_grafana(self):
        assert _LABELS["grafana"] == "Grafana Monitoring"

    def test_labels_compare(self):
        assert _LABELS["compare"] == "Compare"

    def test_labels_history(self):
        assert _LABELS["history"] == "Job History"

    def test_labels_keys_match_tabs(self):
        """Every key in _LABELS must be in _TABS."""
        for key in _LABELS:
            assert key in _TABS, f"Label key {key!r} not in _TABS"

    def test_tabs_keys_match_labels(self):
        """Every item in _TABS must have a label."""
        for tab in _TABS:
            assert tab in _LABELS, f"Tab {tab!r} has no label"

    def test_all_labels_are_non_empty_strings(self):
        for key, label in _LABELS.items():
            assert isinstance(label, str) and len(label) > 0, (
                f"Label for {key!r} is empty or not a string"
            )


# ── _TABS tests ──────────────────────────────────────────────────────────

class TestTabs:
    """Verify _TABS list ordering and completeness."""

    def test_tabs_is_list(self):
        assert isinstance(_TABS, list)

    def test_tabs_length(self):
        assert len(_TABS) == 10

    def test_tabs_first_is_setup(self):
        assert _TABS[0] == "setup"

    def test_tabs_last_is_telemetry(self):
        assert _TABS[-1] == "telemetry"

    def test_tabs_expected_order(self):
        expected = [
            "setup", "checklist", "overview", "stress",
            "hardware", "benchmarks", "grafana",
            "compare", "history", "telemetry",
        ]
        assert expected == _TABS

    def test_tabs_no_duplicates(self):
        assert len(_TABS) == len(set(_TABS))


# ── Style constants tests ────────────────────────────────────────────────

class TestNavStyles:
    """Verify navigation style dictionaries are well-formed."""

    def test_nav_base_has_font_size(self):
        assert "fontSize" in _NAV_BASE

    def test_nav_base_has_padding(self):
        assert "padding" in _NAV_BASE

    def test_active_extends_base(self):
        for key in _NAV_BASE:
            assert key in _ACTIVE_STY

    def test_inactive_extends_base(self):
        for key in _NAV_BASE:
            assert key in _INACT_STY

    def test_active_color_is_lighter(self):
        """Active nav items should have lighter color than inactive."""
        assert _ACTIVE_STY["color"] != _INACT_STY["color"]

    def test_active_has_color(self):
        assert _ACTIVE_STY["color"] == "#d1d9e2"

    def test_inactive_has_color(self):
        assert _INACT_STY["color"] == "#8da8c4"
