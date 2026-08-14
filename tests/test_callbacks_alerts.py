"""
Tests for callbacks/alerts.py — alert system constants and helpers.

Since the actual callbacks depend on Dash callback_context, we focus on
the module-level constants and any testable aspects.
"""


from callbacks.alerts import _LEVEL_COLORS, _LEVEL_ICON

# ── _LEVEL_COLORS tests ─────────────────────────────────────────────────

class TestLevelColors:
    def test_is_dict(self):
        assert isinstance(_LEVEL_COLORS, dict)

    def test_critical_color(self):
        assert _LEVEL_COLORS["CRITICAL"] == "#e74c3c"

    def test_warning_color(self):
        assert _LEVEL_COLORS["WARNING"] == "#f39c12"

    def test_info_color(self):
        assert _LEVEL_COLORS["INFO"] == "#3498db"

    def test_all_colors_are_hex(self):
        for key, val in _LEVEL_COLORS.items():
            assert val.startswith("#"), f"Color for {key} is not a hex color"

    def test_has_expected_levels(self):
        expected = {"CRITICAL", "WARNING", "INFO"}
        assert set(_LEVEL_COLORS.keys()) == expected


# ── _LEVEL_ICON tests ───────────────────────────────────────────────────

class TestLevelIcon:
    def test_is_dict(self):
        assert isinstance(_LEVEL_ICON, dict)

    def test_has_critical(self):
        assert "CRITICAL" in _LEVEL_ICON

    def test_has_warning(self):
        assert "WARNING" in _LEVEL_ICON

    def test_has_info(self):
        assert "INFO" in _LEVEL_ICON

    def test_icons_are_non_empty_strings(self):
        for _key, val in _LEVEL_ICON.items():
            assert isinstance(val, str) and len(val) > 0

    def test_keys_match_colors(self):
        assert set(_LEVEL_ICON.keys()) == set(_LEVEL_COLORS.keys())
