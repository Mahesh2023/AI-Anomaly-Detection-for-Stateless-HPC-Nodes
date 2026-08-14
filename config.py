"""
Theme constants and shared Plotly chart layout helpers.
All modules import colours and styles from here — single source of truth.
"""
from __future__ import annotations

# ── AWS Console colour palette ───────────────────────────────────
ACCENT       = "#FF9900"    # AWS orange – nav active, branding, primary buttons
AWS_BLUE     = "#4393c4"    # Secondary blue
DARK_BG      = "#0f1b2d"    # Main page background (deep navy)
CARD_BG      = "#192537"    # Card / panel background
CARD_BORDER  = "#213a52"    # Card borders
SIDEBAR_BG   = "#16202e"    # Left sidebar
HEADER_BG    = "#232f3e"    # Top header bar
NVIDIA_GREEN = "#2ecc71"    # Success / OK / healthy status

# ── Shared card / header inline styles ──────────────────────────
NV_CARD_STYLE = {
    "backgroundColor": CARD_BG,
    "border": f"1px solid {CARD_BORDER}",
    "borderRadius": "6px",
    "boxShadow": "0 2px 8px rgba(0,0,0,0.35)",
}
NV_HEADER_STYLE = {
    "backgroundColor": "#1d2f44",
    "borderBottom": f"1px solid {CARD_BORDER}",
    "borderRadius": "6px 6px 0 0",
    "padding": "10px 14px",
    "fontSize": "0.82rem",
    "fontWeight": "600",
    "color": "#c8d4e0",
    "letterSpacing": "0.01em",
}

# ── Shared Plotly chart theme ────────────────────────────────────
CHART_AXIS = dict(
    gridcolor="#1a2f44",
    linecolor="#213a52",
    tickfont=dict(size=10, color="#4a6480"),
    zerolinecolor="#213a52",
)
CHART_LAYOUT = dict(
    template="plotly_dark",
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="rgba(0,0,0,0)",
    font=dict(
        family="-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif",
        size=11,
        color="#8da8c4",
    ),
    legend=dict(
        bgcolor="rgba(0,0,0,0)",
        bordercolor="#213a52",
        borderwidth=1,
        font=dict(size=9, color="#8da8c4"),
    ),
    xaxis=CHART_AXIS,
    yaxis=CHART_AXIS,
)
