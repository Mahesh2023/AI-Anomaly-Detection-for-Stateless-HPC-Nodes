"""Tests for BMC configuration form — layouts/bmc_config.py and callbacks/bmc_config.py.

Covers:
  - _load_bmc_csv: reads existing CSV, missing file, empty CSV, header-only
  - _save_bmc_csv: writes correct CSV, creates parent dirs
  - save_bmc_csv callback: validates IP format, skips empty rows, errors
  - build_bmc_config_section: returns Div with expected IDs
  - render_bmc_table: empty data placeholder, correct row count
  - update_bmc_store: add row, load from CSV
  - remove_bmc_row: correct row removal
  - _bmc_row: component structure verification
  - is_valid_ipv4: valid and invalid formats
  - validate_bmcs callback: validation result display
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from dash import html

from tests.conftest import collect_component_ids

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from callbacks.bmc_config import (
    _load_bmc_csv,
    _parse_bulk_ips,
    _save_bmc_csv,
    bulk_add_ips,
    is_valid_ipv4,
    range_add_ips,
    remove_bmc_row,
    render_bmc_table,
    save_bmc_csv,
    update_bmc_store,
    validate_bmcs,
)
from layouts.bmc_config import _bmc_row, build_bmc_config_section

# =====================================================================
# is_valid_ipv4 tests
# =====================================================================

class TestIsValidIPv4:
    @pytest.mark.parametrize("ip,expected", [
        ("192.168.1.1", True),
        ("0.0.0.0", True),
        ("255.255.255.255", True),
        ("  10.0.0.1  ", True),
        ("10.0.0.1", True),
        ("", False),
        ("abc.def.ghi.jkl", False),
        ("1.2.3.4.5", False),
        ("256.1.1.1", False),
        ("192.168.1", False),
        (None, False),
    ])
    def test_ipv4_validation(self, ip, expected):
        assert is_valid_ipv4(ip) is expected


# =====================================================================
# _load_bmc_csv tests
# =====================================================================

class TestLoadBmcCsv:
    def test_reads_existing_csv(self, tmp_path):
        csv_file = tmp_path / "bmc.csv"
        csv_file.write_text(
            "ip,profile,group\n"
            "10.0.0.1,slurm_control_node_x86_64,grp0\n"
            "10.0.0.2,slurm_node_x86_64,grp1\n"
        )
        with patch("callbacks.bmc_config.BMC_INVENTORY_FILE", str(csv_file)):
            result = _load_bmc_csv()
        assert len(result) == 2
        assert result[0]["ip"] == "10.0.0.1"
        assert result[0]["profile"] == "slurm_control_node_x86_64"
        assert result[0]["group"] == "grp0"
        assert result[0]["hostname"] == ""

    def test_handles_missing_file(self, tmp_path):
        with patch("callbacks.bmc_config.BMC_INVENTORY_FILE", str(tmp_path / "nope.csv")):
            result = _load_bmc_csv()
        assert result == []

    def test_handles_empty_csv(self, tmp_path):
        csv_file = tmp_path / "empty.csv"
        csv_file.write_text("")
        with patch("callbacks.bmc_config.BMC_INVENTORY_FILE", str(csv_file)):
            result = _load_bmc_csv()
        assert result == []

    def test_handles_header_only_csv(self, tmp_path):
        csv_file = tmp_path / "header.csv"
        csv_file.write_text("ip,profile,group\n")
        with patch("callbacks.bmc_config.BMC_INVENTORY_FILE", str(csv_file)):
            result = _load_bmc_csv()
        assert result == []

    def test_reads_four_column_csv(self, tmp_path):
        csv_file = tmp_path / "bmc4.csv"
        csv_file.write_text(
            "ip,hostname,profile,group\n"
            "10.0.0.1,node01,slurm_node_x86_64,grp1\n"
        )
        with patch("callbacks.bmc_config.BMC_INVENTORY_FILE", str(csv_file)):
            result = _load_bmc_csv()
        assert len(result) == 1
        assert result[0]["hostname"] == "node01"
        assert result[0]["ip"] == "10.0.0.1"

    def test_skips_empty_ip_rows(self, tmp_path):
        csv_file = tmp_path / "bmc.csv"
        csv_file.write_text(
            "ip,profile,group\n"
            "10.0.0.1,slurm_node_x86_64,grp1\n"
            ",slurm_node_x86_64,grp2\n"
            "10.0.0.3,slurm_node_x86_64,grp3\n"
        )
        with patch("callbacks.bmc_config.BMC_INVENTORY_FILE", str(csv_file)):
            result = _load_bmc_csv()
        assert len(result) == 2
        assert result[0]["ip"] == "10.0.0.1"
        assert result[1]["ip"] == "10.0.0.3"


# =====================================================================
# _save_bmc_csv tests
# =====================================================================

class TestSaveBmcCsv:
    def test_writes_correct_format(self, tmp_path):
        csv_file = tmp_path / "out.csv"
        entries = [
            {"ip": "10.0.0.1", "hostname": "node01", "profile": "slurm_node_x86_64", "group": "grp1"},
            {"ip": "10.0.0.2", "hostname": "node02", "profile": "login_node_x86_64", "group": "grp2"},
        ]
        with patch("callbacks.bmc_config.BMC_INVENTORY_FILE", str(csv_file)):
            _save_bmc_csv(entries)
        content = csv_file.read_text()
        assert "ip,hostname,profile,group" in content
        assert "10.0.0.1,node01,slurm_node_x86_64,grp1" in content
        assert "10.0.0.2,node02,login_node_x86_64,grp2" in content

    def test_creates_parent_dirs(self, tmp_path):
        csv_file = tmp_path / "sub" / "dir" / "bmc.csv"
        with patch("callbacks.bmc_config.BMC_INVENTORY_FILE", str(csv_file)):
            _save_bmc_csv([{"ip": "1.2.3.4"}])
        assert csv_file.exists()

    def test_writes_empty_list(self, tmp_path):
        csv_file = tmp_path / "empty.csv"
        with patch("callbacks.bmc_config.BMC_INVENTORY_FILE", str(csv_file)):
            _save_bmc_csv([])
        with open(csv_file) as f:
            reader = csv.reader(f)
            rows = list(reader)
        assert len(rows) == 1  # header only
        assert rows[0] == ["ip", "hostname", "profile", "group"]

    def test_round_trip(self, tmp_path):
        csv_file = tmp_path / "roundtrip.csv"
        entries = [
            {"ip": "10.0.0.1", "hostname": "ctrl01", "profile": "slurm_control_node_x86_64", "group": "grp0"},
            {"ip": "10.0.0.2", "hostname": "", "profile": "slurm_node_x86_64", "group": "grp1"},
        ]
        with patch("callbacks.bmc_config.BMC_INVENTORY_FILE", str(csv_file)):
            _save_bmc_csv(entries)
            loaded = _load_bmc_csv()
        assert len(loaded) == 2
        assert loaded[0]["ip"] == "10.0.0.1"
        assert loaded[0]["hostname"] == "ctrl01"
        assert loaded[1]["hostname"] == ""


# =====================================================================
# build_bmc_config_section tests
# =====================================================================

class TestBuildBmcConfigSection:
    def test_returns_div(self):
        section = build_bmc_config_section()
        assert isinstance(section, html.Div)

    def test_has_correct_id(self):
        section = build_bmc_config_section()
        assert section.id == "bmc-config-section"

    def test_contains_table_body(self):
        section = build_bmc_config_section()
        ids = collect_component_ids(section)
        assert "bmc-table-body" in ids

    def test_contains_buttons(self):
        section = build_bmc_config_section()
        ids = collect_component_ids(section)
        assert "btn-add-bmc-row" in ids
        assert "btn-load-bmc-csv" in ids
        assert "btn-validate-bmcs" in ids
        assert "btn-save-bmc-csv" in ids

    def test_contains_stores(self):
        section = build_bmc_config_section()
        ids = collect_component_ids(section)
        assert "bmc-data-store" in ids
        assert "bmc-row-counter" in ids

    def test_contains_status_divs(self):
        section = build_bmc_config_section()
        ids = collect_component_ids(section)
        assert "bmc-config-status" in ids
        assert "bmc-validation-results" in ids

    def test_contains_quick_add_components(self):
        section = build_bmc_config_section()
        ids = collect_component_ids(section)
        assert "bmc-bulk-ips" in ids
        assert "btn-bulk-add-ips" in ids
        assert "bmc-range-base" in ids
        assert "bmc-range-start" in ids
        assert "bmc-range-end" in ids
        assert "btn-range-add-ips" in ids
        assert "bmc-quick-add-status" in ids


# =====================================================================
# _bmc_row tests
# =====================================================================

class TestBmcRow:
    def test_returns_tr(self):
        row = _bmc_row(0)
        assert isinstance(row, html.Tr)

    def test_has_five_cells(self):
        row = _bmc_row(0)
        assert len(row.children) == 5

    def test_id_uses_index(self):
        row = _bmc_row(7)
        assert row.id == {"type": "bmc-row", "index": 7}

    def test_ip_value_set(self):
        row = _bmc_row(0, ip="10.0.0.1")
        ip_input = row.children[0].children  # first Td -> Input
        assert ip_input.value == "10.0.0.1"

    def test_hostname_value_set(self):
        row = _bmc_row(0, hostname="mynode")
        hostname_input = row.children[1].children
        assert hostname_input.value == "mynode"

    def test_profile_default(self):
        row = _bmc_row(0)
        profile_dd = row.children[2].children
        assert profile_dd.value == "slurm_node_x86_64"

    def test_remove_button_present(self):
        row = _bmc_row(3)
        btn = row.children[4].children
        assert btn.id == {"type": "bmc-remove", "index": 3}


# =====================================================================
# render_bmc_table tests
# =====================================================================

class TestRenderBmcTable:
    def test_empty_data_shows_placeholder(self):
        result = render_bmc_table([])
        assert len(result) == 1
        td = result[0].children
        assert "No BMC entries" in td.children

    def test_none_data_shows_placeholder(self):
        result = render_bmc_table(None)
        assert len(result) == 1

    def test_renders_correct_number_of_rows(self):
        data = [
            {"ip": "10.0.0.1", "hostname": "", "profile": "slurm_node_x86_64", "group": "g1"},
            {"ip": "10.0.0.2", "hostname": "", "profile": "slurm_node_x86_64", "group": "g2"},
            {"ip": "10.0.0.3", "hostname": "", "profile": "slurm_node_x86_64", "group": "g3"},
        ]
        result = render_bmc_table(data)
        assert len(result) == 3

    def test_rows_are_tr_elements(self):
        data = [{"ip": "1.2.3.4", "hostname": "", "profile": "slurm_node_x86_64", "group": ""}]
        result = render_bmc_table(data)
        assert isinstance(result[0], html.Tr)


# =====================================================================
# update_bmc_store tests
# =====================================================================

class TestUpdateBmcStore:
    def test_add_row_appends_empty_entry(self):
        with patch("callbacks.bmc_config.dash.callback_context") as mock_ctx:
            mock_ctx.triggered = [{"prop_id": "btn-add-bmc-row.n_clicks"}]
            result = update_bmc_store(1, None, [])
        assert len(result) == 1
        assert result[0]["ip"] == ""

    def test_add_row_appends_to_existing(self):
        existing = [{"ip": "10.0.0.1", "hostname": "", "profile": "slurm_node_x86_64", "group": ""}]
        with patch("callbacks.bmc_config.dash.callback_context") as mock_ctx:
            mock_ctx.triggered = [{"prop_id": "btn-add-bmc-row.n_clicks"}]
            result = update_bmc_store(2, None, existing)
        assert len(result) == 2

    def test_load_refreshes_from_csv(self, tmp_path):
        csv_file = tmp_path / "bmc.csv"
        csv_file.write_text("ip,profile,group\n10.0.0.5,slurm_node_x86_64,g1\n")
        with patch("callbacks.bmc_config.BMC_INVENTORY_FILE", str(csv_file)), \
             patch("callbacks.bmc_config.dash.callback_context") as mock_ctx:
            mock_ctx.triggered = [{"prop_id": "btn-load-bmc-csv.n_clicks"}]
            result = update_bmc_store(None, 1, [])
        assert len(result) == 1
        assert result[0]["ip"] == "10.0.0.5"

    def test_no_trigger_returns_current(self):
        existing = [{"ip": "1.2.3.4"}]
        with patch("callbacks.bmc_config.dash.callback_context") as mock_ctx:
            mock_ctx.triggered = []
            result = update_bmc_store(None, None, existing)
        assert result == existing


# =====================================================================
# remove_bmc_row tests
# =====================================================================

class TestRemoveBmcRow:
    def test_removes_correct_row(self):
        data = [
            {"ip": "10.0.0.1", "hostname": "", "profile": "p", "group": ""},
            {"ip": "10.0.0.2", "hostname": "", "profile": "p", "group": ""},
            {"ip": "10.0.0.3", "hostname": "", "profile": "p", "group": ""},
        ]
        with patch("callbacks.bmc_config.dash.callback_context") as mock_ctx:
            mock_ctx.triggered = [
                {"prop_id": '{"index":1,"type":"bmc-remove"}.n_clicks'}
            ]
            result = remove_bmc_row([None, 1, None], data)
        assert len(result) == 2
        assert result[0]["ip"] == "10.0.0.1"
        assert result[1]["ip"] == "10.0.0.3"

    def test_no_trigger_returns_current(self):
        data = [{"ip": "10.0.0.1"}]
        with patch("callbacks.bmc_config.dash.callback_context") as mock_ctx:
            mock_ctx.triggered = []
            result = remove_bmc_row([], data)
        assert result == data

    def test_invalid_index_returns_current(self):
        data = [{"ip": "10.0.0.1"}]
        with patch("callbacks.bmc_config.dash.callback_context") as mock_ctx:
            mock_ctx.triggered = [
                {"prop_id": '{"index":99,"type":"bmc-remove"}.n_clicks'}
            ]
            result = remove_bmc_row([1], data)
        assert result == data


# =====================================================================
# save_bmc_csv callback tests
# =====================================================================

class TestSaveBmcCsvCallback:
    def test_saves_valid_entries(self, tmp_path):
        csv_file = tmp_path / "save.csv"
        with patch("callbacks.bmc_config.BMC_INVENTORY_FILE", str(csv_file)):
            result = save_bmc_csv(
                1,
                ["10.0.0.1", "10.0.0.2"],
                ["node01", "node02"],
                ["slurm_node_x86_64", "slurm_node_x86_64"],
                ["grp1", "grp2"],
            )
        assert "\u2713" in result.children
        assert csv_file.exists()

    def test_validates_ip_format(self, tmp_path):
        csv_file = tmp_path / "bad.csv"
        with patch("callbacks.bmc_config.BMC_INVENTORY_FILE", str(csv_file)):
            result = save_bmc_csv(
                1,
                ["not.an.ip", "10.0.0.1"],
                ["", ""],
                ["slurm_node_x86_64", "slurm_node_x86_64"],
                ["", ""],
            )
        # Should report validation error
        assert "Validation failed" in result.children[0].children

    def test_skips_empty_rows(self, tmp_path):
        csv_file = tmp_path / "skip.csv"
        with patch("callbacks.bmc_config.BMC_INVENTORY_FILE", str(csv_file)):
            result = save_bmc_csv(
                1,
                ["10.0.0.1", "", "10.0.0.3"],
                ["n1", "", "n3"],
                ["slurm_node_x86_64", "slurm_node_x86_64", "slurm_node_x86_64"],
                ["g1", "", "g3"],
            )
        assert "\u2713" in result.children
        # Verify only 2 entries written
        with open(csv_file) as f:
            reader = csv.reader(f)
            rows = list(reader)
        assert len(rows) == 3  # header + 2 data rows

    def test_empty_ips_returns_nothing_message(self):
        result = save_bmc_csv(1, [], [], [], [])
        assert isinstance(result, html.Div)
        assert "Nothing to save" in result.children

    def test_all_empty_rows_returns_no_valid(self, tmp_path):
        csv_file = tmp_path / "empty.csv"
        with patch("callbacks.bmc_config.BMC_INVENTORY_FILE", str(csv_file)):
            result = save_bmc_csv(1, ["", ""], ["", ""], ["p", "p"], ["", ""])
        assert "No valid entries" in result.children


# =====================================================================
# validate_bmcs callback tests
# =====================================================================

class TestValidateBmcs:
    def test_all_valid(self):
        result = validate_bmcs(1, ["10.0.0.1", "192.168.1.1"])
        # Should have summary + 2 result rows
        assert isinstance(result, html.Div)
        children = result.children
        # First child is the summary
        assert "2 valid" in children[0].children
        assert "0 invalid" in children[0].children

    def test_mixed_valid_invalid(self):
        result = validate_bmcs(1, ["10.0.0.1", "bad_ip"])
        summary = result.children[0].children
        assert "1 valid" in summary
        assert "1 invalid" in summary

    def test_empty_ips(self):
        result = validate_bmcs(1, [])
        assert "No BMC entries" in result.children

    def test_skipped_empty_rows(self):
        result = validate_bmcs(1, ["10.0.0.1", "", "10.0.0.3"])
        summary = result.children[0].children
        assert "2 valid" in summary
        assert "1 skipped" in summary


# =====================================================================
# _parse_bulk_ips tests
# =====================================================================

class TestParseBulkIps:
    def test_newline_separated(self):
        assert _parse_bulk_ips("10.0.0.1\n10.0.0.2\n10.0.0.3") == [
            "10.0.0.1", "10.0.0.2", "10.0.0.3",
        ]

    def test_comma_separated(self):
        assert _parse_bulk_ips("10.0.0.1, 10.0.0.2, 10.0.0.3") == [
            "10.0.0.1", "10.0.0.2", "10.0.0.3",
        ]

    def test_space_separated(self):
        assert _parse_bulk_ips("10.0.0.1 10.0.0.2 10.0.0.3") == [
            "10.0.0.1", "10.0.0.2", "10.0.0.3",
        ]

    def test_mixed_separators(self):
        result = _parse_bulk_ips("10.0.0.1\n10.0.0.2, 10.0.0.3 10.0.0.4")
        assert len(result) == 4

    def test_empty_string(self):
        assert _parse_bulk_ips("") == []

    def test_whitespace_only(self):
        assert _parse_bulk_ips("   \n  \n  ") == []

    def test_semicolons(self):
        result = _parse_bulk_ips("10.0.0.1; 10.0.0.2; 10.0.0.3")
        assert len(result) == 3


# =====================================================================
# bulk_add_ips callback tests
# =====================================================================

class TestBulkAddIps:
    def test_adds_valid_ips(self):
        data, status, textarea = bulk_add_ips(
            1, "10.0.0.1\n10.0.0.2", [],
        )
        assert len(data) == 2
        assert data[0]["ip"] == "10.0.0.1"
        assert data[1]["ip"] == "10.0.0.2"
        assert textarea == ""  # cleared on success

    def test_skips_duplicates(self):
        existing = [{"ip": "10.0.0.1", "hostname": "", "profile": "slurm_node_x86_64", "group": ""}]
        data, status, textarea = bulk_add_ips(
            1, "10.0.0.1\n10.0.0.2", existing,
        )
        assert len(data) == 2
        assert data[1]["ip"] == "10.0.0.2"

    def test_reports_invalid_ips(self):
        data, status, textarea = bulk_add_ips(
            1, "10.0.0.1\nbad_ip\n10.0.0.3", [],
        )
        assert len(data) == 2
        assert isinstance(status, html.Div)
        # status should mention skipped invalid
        status_text = str(status)
        assert "invalid" in status_text.lower() or "Skipped" in str(status)

    def test_empty_textarea(self):
        data, status, textarea = bulk_add_ips(1, "", [])
        assert data == []
        assert "No IPs" in status.children

    def test_none_textarea(self):
        data, status, textarea = bulk_add_ips(1, None, [])
        assert data == []

    def test_all_duplicates_shows_message(self):
        existing = [
            {"ip": "10.0.0.1", "hostname": "", "profile": "slurm_node_x86_64", "group": ""},
            {"ip": "10.0.0.2", "hostname": "", "profile": "slurm_node_x86_64", "group": ""},
        ]
        data, status, textarea = bulk_add_ips(
            1, "10.0.0.1, 10.0.0.2", existing,
        )
        assert len(data) == 2  # unchanged
        assert "already" in str(status).lower()

    def test_sets_default_profile(self):
        data, _status, _textarea = bulk_add_ips(1, "10.0.0.1", [])
        assert data[0]["profile"] == "slurm_node_x86_64"
        assert data[0]["hostname"] == ""
        assert data[0]["group"] == ""


# =====================================================================
# range_add_ips callback tests
# =====================================================================

class TestRangeAddIps:
    def test_generates_range(self):
        data, status = range_add_ips(1, "10.44.7", 40, 42, [])
        assert len(data) == 3
        assert data[0]["ip"] == "10.44.7.40"
        assert data[1]["ip"] == "10.44.7.41"
        assert data[2]["ip"] == "10.44.7.42"

    def test_skips_existing_ips(self):
        existing = [{"ip": "10.44.7.41", "hostname": "", "profile": "slurm_node_x86_64", "group": ""}]
        data, status = range_add_ips(1, "10.44.7", 40, 42, existing)
        assert len(data) == 3  # 1 existing + 2 new
        ips = [e["ip"] for e in data]
        assert "10.44.7.40" in ips
        assert "10.44.7.42" in ips

    def test_swaps_if_start_gt_end(self):
        data, status = range_add_ips(1, "10.44.7", 42, 40, [])
        assert len(data) == 3

    def test_missing_base(self):
        data, status = range_add_ips(1, "", 1, 5, [])
        assert data == []
        assert "prefix" in status.children.lower()

    def test_missing_start(self):
        data, status = range_add_ips(1, "10.44.7", None, 5, [])
        assert data == []

    def test_missing_end(self):
        data, status = range_add_ips(1, "10.44.7", 1, None, [])
        assert data == []

    def test_out_of_range_values(self):
        data, status = range_add_ips(1, "10.44.7", -1, 5, [])
        assert data == []
        assert "0 and 255" in status.children

    def test_single_ip(self):
        data, status = range_add_ips(1, "10.44.7", 42, 42, [])
        assert len(data) == 1
        assert data[0]["ip"] == "10.44.7.42"

    def test_trailing_dot_stripped(self):
        data, status = range_add_ips(1, "10.44.7.", 1, 2, [])
        assert len(data) == 2
        assert data[0]["ip"] == "10.44.7.1"
