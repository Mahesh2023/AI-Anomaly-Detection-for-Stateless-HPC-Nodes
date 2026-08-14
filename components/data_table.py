"""Future-proof data table wrapper.

dash_table.DataTable is deprecated in favor of dash-ag-grid.
This wrapper provides a consistent API that can be swapped later.
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

try:
    from dash import dash_table
    _HAS_DASH_TABLE = True
except ImportError:
    _HAS_DASH_TABLE = False


def create_table(
    id: str,
    columns: list[dict[str, str]],
    data: list[dict[str, Any]],
    page_size: int = 20,
    sort_action: str = "native",
    filter_action: str = "native",
    style_table: dict[str, Any] | None = None,
    style_cell: dict[str, Any] | None = None,
    style_header: dict[str, Any] | None = None,
    style_data_conditional: list[dict[str, Any]] | None = None,
    **kwargs: Any,
) -> Any:
    """Create a data table component.

    Currently wraps dash_table.DataTable.
    Can be migrated to dash-ag-grid in the future by changing only this file.
    """
    if not _HAS_DASH_TABLE:
        from dash import html
        return html.Div("DataTable not available", style={"color": "red"})

    default_style_table = {"overflowX": "auto", "minWidth": "100%"}
    default_style_cell = {
        "textAlign": "left",
        "padding": "8px 12px",
        "fontSize": "13px",
        "fontFamily": "monospace",
    }
    default_style_header = {
        "fontWeight": "bold",
        "backgroundColor": "#1a1a2e",
        "color": "#e0e0e0",
    }

    return dash_table.DataTable(
        id=id,
        columns=columns,
        data=data,
        page_size=page_size,
        sort_action=sort_action,
        filter_action=filter_action,
        style_table={**default_style_table, **(style_table or {})},
        style_cell={**default_style_cell, **(style_cell or {})},
        style_header={**default_style_header, **(style_header or {})},
        style_data_conditional=style_data_conditional or [],
        **kwargs,
    )
