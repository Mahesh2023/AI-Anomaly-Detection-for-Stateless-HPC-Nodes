"""Tests for layouts/setup.py — setup configuration page layout."""
from __future__ import annotations

from dash import html


class TestSetupLayout:
    """Verify setup_layout structure and content."""

    def test_exists(self):
        from layouts.setup import setup_layout
        assert setup_layout is not None

    def test_is_div(self):
        from layouts.setup import setup_layout
        assert isinstance(setup_layout, html.Div)

    def test_has_correct_id(self):
        from layouts.setup import setup_layout
        assert setup_layout.id == "tab-setup"

    def test_has_children(self):
        from layouts.setup import setup_layout
        assert setup_layout.children is not None
        assert len(setup_layout.children) >= 2  # Title + at least one section

    def test_has_title(self):
        from layouts.setup import setup_layout
        h2 = setup_layout.children[0]
        assert isinstance(h2, html.H2)
        assert "Cluster Configuration" in str(h2.children)

    def test_contains_cluster_type_section(self):
        from layouts.setup import setup_layout
        content = str(setup_layout)
        assert "SLURM" in content
        assert "Kubernetes" in content
        assert "Standalone" in content

    def test_contains_env_var_tables(self):
        from layouts.setup import setup_layout
        content = str(setup_layout)
        assert "HPC_CLUSTER_TYPE" in content
        assert "HPC_SLURM_CONTROLLER" in content
        assert "HPC_K8S_NAMESPACE" in content

    def test_hidden_by_default(self):
        from layouts.setup import setup_layout
        assert setup_layout.style.get("display") == "none"

    def test_max_width(self):
        from layouts.setup import setup_layout
        assert setup_layout.style.get("maxWidth") == "900px"


class TestEnvVarRow:
    """Verify _env_var_row helper."""

    def test_returns_tr(self):
        from layouts.setup import _env_var_row
        row = _env_var_row("VAR", "desc", "example")
        assert isinstance(row, html.Tr)

    def test_has_four_cells(self):
        from layouts.setup import _env_var_row
        row = _env_var_row("VAR", "desc", "example")
        assert len(row.children) == 4

    def test_required_style(self):
        from layouts.setup import _env_var_row
        row = _env_var_row("VAR", "desc", "example", required=True)
        status_cell = row.children[3]
        assert "Required" in str(status_cell.children)

    def test_optional_style(self):
        from layouts.setup import _env_var_row
        row = _env_var_row("VAR", "desc", "example", required=False)
        status_cell = row.children[3]
        assert "Optional" in str(status_cell.children)


class TestTableHeader:
    """Verify _table_header helper."""

    def test_returns_thead(self):
        from layouts.setup import _table_header
        header = _table_header()
        assert isinstance(header, html.Thead)

    def test_has_four_columns(self):
        from layouts.setup import _table_header
        header = _table_header()
        tr = header.children
        assert len(tr.children) == 4
