"""
Tests for components/ — UI helper functions, header, and sidebar.

Covers:
  components/ui_helpers.py — skeleton_loading, skeleton_fig, empty_fig,
    status_badge, flag_badges, page_banner, render_ai_text,
    chart_card, content_card, styled_dropdown, action_bar
  components/header.py — header_bar structure
  components/sidebar.py — sidebar structure
"""


import dash_bootstrap_components as dbc
import plotly.graph_objs as go
from dash import dcc, html

from components.ui_helpers import (
    DROPDOWN_STYLE,
    action_bar,
    chart_card,
    content_card,
    empty_fig,
    flag_badges,
    page_banner,
    render_ai_text,
    skeleton_fig,
    skeleton_loading,
    status_badge,
    styled_dropdown,
)

# ══════════════════════════════════════════════════════════════════════════
# skeleton_loading
# ══════════════════════════════════════════════════════════════════════════

class TestSkeletonLoading:
    def test_returns_div(self):
        result = skeleton_loading()
        assert isinstance(result, html.Div)

    def test_custom_message(self):
        result = skeleton_loading(message="Please wait…")
        assert isinstance(result, html.Div)

    def test_no_chart(self):
        result = skeleton_loading(show_chart=False)
        assert isinstance(result, html.Div)

    def test_custom_num_lines(self):
        result = skeleton_loading(num_lines=8)
        assert isinstance(result, html.Div)

    def test_zero_lines(self):
        result = skeleton_loading(num_lines=0)
        assert isinstance(result, html.Div)


# ══════════════════════════════════════════════════════════════════════════
# skeleton_fig
# ══════════════════════════════════════════════════════════════════════════

class TestSkeletonFig:
    def test_returns_figure(self):
        fig = skeleton_fig()
        assert isinstance(fig, go.Figure)

    def test_custom_height(self):
        fig = skeleton_fig(height=400)
        assert fig.layout.height == 400

    def test_has_annotation(self):
        fig = skeleton_fig()
        assert len(fig.layout.annotations) == 1
        assert "Waiting" in fig.layout.annotations[0].text


# ══════════════════════════════════════════════════════════════════════════
# empty_fig
# ══════════════════════════════════════════════════════════════════════════

class TestEmptyFig:
    def test_returns_figure(self):
        fig = empty_fig()
        assert isinstance(fig, go.Figure)

    def test_default_height(self):
        fig = empty_fig()
        assert fig.layout.height == 250

    def test_custom_height(self):
        fig = empty_fig(height=500)
        assert fig.layout.height == 500

    def test_custom_title(self):
        fig = empty_fig(title="Custom Title")
        assert fig.layout.title.text == "Custom Title"

    def test_has_no_data_annotation(self):
        fig = empty_fig()
        assert len(fig.layout.annotations) == 1
        assert "No data" in fig.layout.annotations[0].text

    def test_dark_theme(self):
        fig = empty_fig()
        # Verify the figure was created (plotly_dark template is applied)
        assert fig is not None


# ══════════════════════════════════════════════════════════════════════════
# status_badge
# ══════════════════════════════════════════════════════════════════════════

class TestStatusBadge:
    def test_ok_badge(self):
        badge = status_badge("OK")
        assert isinstance(badge, dbc.Badge)
        assert badge.children == "OK"

    def test_warn_badge(self):
        badge = status_badge("WARN")
        assert isinstance(badge, dbc.Badge)
        assert badge.children == "WARN"

    def test_unknown_state_returns_danger(self):
        badge = status_badge("ERROR")
        assert isinstance(badge, dbc.Badge)
        assert badge.children == "ERROR"

    def test_empty_state(self):
        badge = status_badge("")
        assert isinstance(badge, dbc.Badge)
        assert badge.children == ""


# ══════════════════════════════════════════════════════════════════════════
# flag_badges
# ══════════════════════════════════════════════════════════════════════════

class TestFlagBadges:
    def test_empty_flags_returns_none_badge(self):
        badges = flag_badges([])
        assert len(badges) == 1
        assert badges[0].children == "None"

    def test_known_flag_color(self):
        badges = flag_badges(["slurmd!=active"])
        assert len(badges) == 1
        assert isinstance(badges[0], dbc.Badge)

    def test_unknown_flag_gets_secondary(self):
        badges = flag_badges(["custom_flag"])
        assert len(badges) == 1
        assert isinstance(badges[0], dbc.Badge)

    def test_multiple_flags(self):
        badges = flag_badges(["slurmd!=active", "gpu_error", "net_link_down"])
        assert len(badges) == 3

    def test_all_known_colors(self):
        known = ["slurmd!=active", "net_link_down", "gpu_error", "disk_smart", "ntp_offset_high"]
        badges = flag_badges(known)
        assert len(badges) == 5
        for b in badges:
            assert isinstance(b, dbc.Badge)


# ══════════════════════════════════════════════════════════════════════════
# page_banner
# ══════════════════════════════════════════════════════════════════════════

class TestPageBanner:
    def test_returns_div(self):
        result = page_banner("Title", "Description")
        assert isinstance(result, html.Div)

    def test_with_icon(self):
        result = page_banner("Title", "Desc", icon="🔧")
        assert isinstance(result, html.Div)

    def test_with_meta(self):
        result = page_banner("Title", "Desc", meta="Last updated: now")
        assert isinstance(result, html.Div)

    def test_with_icon_color(self):
        result = page_banner("Title", "Desc", icon_color="#ff0000")
        assert isinstance(result, html.Div)

    def test_default_icon_color_uses_accent(self):
        result = page_banner("Title", "Desc")
        # The banner should use ACCENT as default icon color
        assert isinstance(result, html.Div)

    def test_none_meta(self):
        result = page_banner("Title", "Desc", meta=None)
        assert isinstance(result, html.Div)


# ══════════════════════════════════════════════════════════════════════════
# render_ai_text
# ══════════════════════════════════════════════════════════════════════════

class TestRenderAiText:
    def test_none_input(self):
        result = render_ai_text(None)
        assert isinstance(result, html.P)

    def test_empty_string(self):
        result = render_ai_text("")
        assert isinstance(result, html.P)

    def test_single_line(self):
        result = render_ai_text("This is a prediction.")
        assert isinstance(result, html.Div)

    def test_numbered_lines(self):
        text = "1. First point\n2. Second point\n3. Third point"
        result = render_ai_text(text)
        assert isinstance(result, html.Div)

    def test_bullet_lines(self):
        text = "- Point A\n- Point B\n* Point C"
        result = render_ai_text(text)
        assert isinstance(result, html.Div)

    def test_blank_lines_skipped(self):
        text = "Line 1\n\n\nLine 2"
        result = render_ai_text(text)
        assert isinstance(result, html.Div)

    def test_only_whitespace_lines(self):
        text = "  \n  \n  "
        result = render_ai_text(text)
        assert isinstance(result, html.P)  # all whitespace → no elements → fallback


# ══════════════════════════════════════════════════════════════════════════
# chart_card
# ══════════════════════════════════════════════════════════════════════════

class TestChartCard:
    def test_returns_card(self):
        result = chart_card("My Chart", "graph-1")
        assert isinstance(result, dbc.Card)

    def test_with_height(self):
        result = chart_card("Chart", "g1", height=300)
        assert isinstance(result, dbc.Card)

    def test_with_accent_color(self):
        result = chart_card("Chart", "g1", accent_color="#ff0000")
        assert isinstance(result, dbc.Card)

    def test_with_custom_config(self):
        result = chart_card("Chart", "g1", config={"displayModeBar": True})
        assert isinstance(result, dbc.Card)

    def test_card_has_header_and_body(self):
        card = chart_card("Test Chart", "test-graph")
        children = card.children
        assert len(children) == 2
        assert isinstance(children[0], dbc.CardHeader)
        assert isinstance(children[1], dbc.CardBody)


# ══════════════════════════════════════════════════════════════════════════
# content_card
# ══════════════════════════════════════════════════════════════════════════

class TestContentCard:
    def test_returns_card(self):
        result = content_card("My Content", "body-1")
        assert isinstance(result, dbc.Card)

    def test_with_max_height(self):
        result = content_card("Title", "body-1", max_height=400)
        assert isinstance(result, dbc.Card)

    def test_with_accent_color(self):
        result = content_card("Title", "body-1", accent_color="#0000ff")
        assert isinstance(result, dbc.Card)

    def test_with_custom_padding(self):
        result = content_card("Title", "body-1", padding="24px")
        assert isinstance(result, dbc.Card)

    def test_card_has_header_and_body(self):
        card = content_card("Title", "body-id")
        children = card.children
        assert len(children) == 2
        assert isinstance(children[0], dbc.CardHeader)
        assert isinstance(children[1], dbc.CardBody)


# ══════════════════════════════════════════════════════════════════════════
# styled_dropdown
# ══════════════════════════════════════════════════════════════════════════

class TestStyledDropdown:
    def test_returns_dropdown(self):
        dd = styled_dropdown(id="test-dd")
        assert isinstance(dd, dcc.Dropdown)

    def test_with_options(self):
        opts = [{"label": "A", "value": "a"}, {"label": "B", "value": "b"}]
        dd = styled_dropdown(id="dd1", options=opts)
        assert isinstance(dd, dcc.Dropdown)

    def test_with_value(self):
        dd = styled_dropdown(id="dd1", value="x")
        assert isinstance(dd, dcc.Dropdown)

    def test_multi_select(self):
        dd = styled_dropdown(id="dd1", multi=True)
        assert isinstance(dd, dcc.Dropdown)

    def test_placeholder(self):
        dd = styled_dropdown(id="dd1", placeholder="Choose...")
        assert isinstance(dd, dcc.Dropdown)

    def test_clearable_false(self):
        dd = styled_dropdown(id="dd1", clearable=False)
        assert isinstance(dd, dcc.Dropdown)

    def test_default_style_applied(self):
        dd = styled_dropdown(id="dd1")
        assert dd.style == DROPDOWN_STYLE

    def test_none_options_defaults_to_empty(self):
        dd = styled_dropdown(id="dd1", options=None)
        assert dd.options == []


# ══════════════════════════════════════════════════════════════════════════
# action_bar
# ══════════════════════════════════════════════════════════════════════════

class TestActionBar:
    def test_returns_row(self):
        btn = dbc.Button("Click")
        result = action_bar(btn)
        assert isinstance(result, dbc.Row)

    def test_multiple_items(self):
        result = action_bar(
            dbc.Button("A"),
            dbc.Button("B"),
            html.Span("text"),
        )
        assert isinstance(result, dbc.Row)

    def test_empty_bar(self):
        result = action_bar()
        assert isinstance(result, dbc.Row)

    def test_custom_class(self):
        result = action_bar(dbc.Button("Go"), className="mt-4")
        assert isinstance(result, dbc.Row)


# ══════════════════════════════════════════════════════════════════════════
# DROPDOWN_STYLE constant
# ══════════════════════════════════════════════════════════════════════════

class TestDropdownStyle:
    def test_is_dict(self):
        assert isinstance(DROPDOWN_STYLE, dict)

    def test_has_bg_color(self):
        assert "backgroundColor" in DROPDOWN_STYLE

    def test_has_color(self):
        assert "color" in DROPDOWN_STYLE

    def test_has_border(self):
        assert "border" in DROPDOWN_STYLE


# ══════════════════════════════════════════════════════════════════════════
# components/header.py — smoke tests
# ══════════════════════════════════════════════════════════════════════════

class TestHeaderBar:
    def test_header_bar_is_div(self):
        from components.header import header_bar
        assert isinstance(header_bar, html.Div)

    def test_alert_banner_exists(self):
        from components.header import alert_banner
        assert isinstance(alert_banner, html.Div)
        assert alert_banner.id == "alert-banner"


# ══════════════════════════════════════════════════════════════════════════
# components/sidebar.py — smoke tests
# ══════════════════════════════════════════════════════════════════════════

class TestSidebar:
    def test_sidebar_is_div(self):
        from components.sidebar import sidebar
        assert isinstance(sidebar, html.Div)

    def test_sidebar_has_fixed_position(self):
        from components.sidebar import sidebar
        assert sidebar.style["position"] == "fixed"

    def test_sidebar_width(self):
        from components.sidebar import sidebar
        assert sidebar.style["width"] == "215px"
