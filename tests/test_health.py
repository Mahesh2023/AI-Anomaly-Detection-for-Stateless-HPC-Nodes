"""
tests/test_health.py — Tests for data/health.py.

Covers: consolidate_nodes, load_health_json, get_all_health_files,
and flag detection (slurmd!=active, net_link_down, gpu_error, disk_smart).
"""

import json
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data.health import _extract_job_id, consolidate_nodes, get_all_health_files, load_health_json

# =====================================================================
# consolidate_nodes
# =====================================================================

class TestConsolidateNodes:
    """Tests for the consolidate_nodes function."""

    def test_merges_sections_for_same_node(self, sample_health_json):
        """Multiple entries for lmslurmnode001 should be merged into one node."""
        result = consolidate_nodes(sample_health_json)
        assert "lmslurmnode001" in result
        sections = result["lmslurmnode001"]["sections"]
        # Node 001 has BASIC, MEMORY, CPU, NETWORK, STORAGE entries
        assert "BASIC" in sections
        assert "MEMORY" in sections
        assert "CPU" in sections
        assert "NETWORK" in sections
        assert "STORAGE" in sections

    def test_preserves_both_nodes(self, sample_health_json):
        """Both nodes should appear in the result."""
        result = consolidate_nodes(sample_health_json)
        assert "lmslurmnode001" in result
        assert "lmslurmnode002" in result

    def test_node_attribute_set(self, sample_health_json):
        """Each node dict should have a 'node' attribute."""
        result = consolidate_nodes(sample_health_json)
        for name, data in result.items():
            assert data["node"] == name

    def test_flags_is_list(self, sample_health_json):
        """Flags should be a list (not a set) after consolidation."""
        result = consolidate_nodes(sample_health_json)
        for data in result.values():
            assert isinstance(data["flags"], list)

    def test_section_parsed_data_preserved(self, sample_health_json):
        """Parsed data in BASIC section should survive consolidation."""
        result = consolidate_nodes(sample_health_json)
        basic = result["lmslurmnode001"]["sections"]["BASIC"]
        assert basic["parsed"]["kernel"] == "5.15.0-91-generic"
        assert basic["parsed"]["slurmd_active"] == "active"

    def test_section_raw_data_preserved(self, sample_health_json):
        """Raw text in MEMORY section should survive consolidation."""
        result = consolidate_nodes(sample_health_json)
        mem = result["lmslurmnode001"]["sections"]["MEMORY"]
        assert "Mem:" in mem["raw"]
        assert "MemTotal:" in mem["raw"]

    def test_duplicate_section_keeps_parsed_version(self):
        """When two entries have the same section, the one with parsed wins."""
        health = {
            "nodes": [
                {
                    "node": "n001",
                    "sections": {
                        "BASIC": {"raw": "slurmd_active=active\n"},
                    },
                },
                {
                    "node": "n001",
                    "sections": {
                        "BASIC": {
                            "parsed": {"slurmd_active": "active"},
                            "raw": "slurmd_active=active\n",
                        },
                    },
                },
            ],
        }
        result = consolidate_nodes(health)
        basic = result["n001"]["sections"]["BASIC"]
        assert "parsed" in basic
        assert basic["parsed"]["slurmd_active"] == "active"


class TestConsolidateNodesEmpty:
    """Edge cases for consolidate_nodes."""

    def test_none_input(self):
        """None input should return empty dict."""
        assert consolidate_nodes(None) == {}

    def test_empty_dict(self):
        """Empty dict should return empty dict."""
        assert consolidate_nodes({}) == {}

    def test_no_nodes_key(self):
        """Dict without 'nodes' key should return empty dict."""
        assert consolidate_nodes({"job_id": "1234"}) == {}

    def test_empty_nodes_list(self):
        """Empty nodes list should return empty dict."""
        assert consolidate_nodes({"nodes": []}) == {}

    def test_node_missing_sections(self):
        """Node entry with no sections key should not crash (returns empty)."""
        health = {"nodes": [{"node": "n001"}]}
        result = consolidate_nodes(health)
        # Node with no sections has no data to merge, so it's excluded
        assert result == {}

    def test_node_with_unknown_name(self):
        """Node entry without a 'node' key should default to 'unknown'."""
        health = {
            "nodes": [
                {
                    "sections": {
                        "BASIC": {"raw": "some data\n"},
                    },
                },
            ],
        }
        result = consolidate_nodes(health)
        assert "unknown" in result


# =====================================================================
# Flag detection
# =====================================================================

class TestFlagDetection:
    """Tests that consolidate_nodes correctly detects flags."""

    def test_slurmd_inactive_flag(self, sample_health_json):
        """Node with slurmd_active=inactive should get 'slurmd!=active' flag."""
        result = consolidate_nodes(sample_health_json)
        flags = result["lmslurmnode002"]["flags"]
        assert "slurmd!=active" in flags

    def test_healthy_node_no_slurmd_flag(self, sample_health_json):
        """Node with slurmd_active=active should NOT get slurmd flag."""
        result = consolidate_nodes(sample_health_json)
        flags = result["lmslurmnode001"]["flags"]
        assert "slurmd!=active" not in flags

    def test_net_link_down_flag(self, sample_health_json):
        """Node with 'link down' in raw text should get 'net_link_down' flag."""
        result = consolidate_nodes(sample_health_json)
        flags = result["lmslurmnode002"]["flags"]
        assert "net_link_down" in flags

    def test_gpu_error_flag(self, sample_health_json):
        """Node with GPU Xid error should get 'gpu_error' flag."""
        result = consolidate_nodes(sample_health_json)
        flags = result["lmslurmnode002"]["flags"]
        assert "gpu_error" in flags

    def test_disk_smart_flag(self):
        """Node with SMART FAILED should get 'disk_smart' flag."""
        health = {
            "nodes": [
                {
                    "node": "n003",
                    "sections": {
                        "STORAGE": {
                            "raw": "SMART overall-health: FAILED\n",
                        },
                    },
                },
            ],
        }
        result = consolidate_nodes(health)
        assert "disk_smart" in result["n003"]["flags"]

    def test_disk_smart_bad_flag(self):
        """Node with SMART BAD sectors should get 'disk_smart' flag."""
        health = {
            "nodes": [
                {
                    "node": "n004",
                    "sections": {
                        "STORAGE": {
                            "raw": "SMART status: BAD sectors detected\n",
                        },
                    },
                },
            ],
        }
        result = consolidate_nodes(health)
        assert "disk_smart" in result["n004"]["flags"]

    def test_ntp_offset_high_flag(self):
        """Node with high NTP offset should get 'ntp_offset_high' flag."""
        health = {
            "nodes": [
                {
                    "node": "n005",
                    "sections": {
                        "TIME": {
                            "raw": "Last offset: +15.000 seconds fast\n",
                        },
                    },
                },
            ],
        }
        result = consolidate_nodes(health)
        flags = result["n005"]["flags"]
        assert "ntp_offset_high" in flags

    def test_gpu_fallen_off_bus(self):
        """'GPU has fallen off the bus' should trigger gpu_error."""
        health = {
            "nodes": [
                {
                    "node": "n006",
                    "sections": {
                        "GPU": {
                            "raw": "NVRM: GPU has fallen off the bus.\n",
                        },
                    },
                },
            ],
        }
        result = consolidate_nodes(health)
        assert "gpu_error" in result["n006"]["flags"]

    def test_no_false_positives_clean_node(self):
        """A completely clean node should have zero flags."""
        health = {
            "nodes": [
                {
                    "node": "clean",
                    "sections": {
                        "BASIC": {
                            "parsed": {"slurmd_active": "active"},
                            "raw": "slurmd_active=active\n",
                        },
                        "NETWORK": {
                            "raw": "eth0 UP 10.0.0.1/24\n",
                        },
                    },
                },
            ],
        }
        result = consolidate_nodes(health)
        assert result["clean"]["flags"] == []

    def test_slurmd_from_raw_fallback(self):
        """slurmd flag should be detected from raw text when parsed is missing."""
        health = {
            "nodes": [
                {
                    "node": "n007",
                    "sections": {
                        "BASIC": {
                            "raw": "slurmd_active=dead\n",
                        },
                    },
                },
            ],
        }
        result = consolidate_nodes(health)
        assert "slurmd!=active" in result["n007"]["flags"]


# =====================================================================
# load_health_json
# =====================================================================

class TestLoadHealthJson:
    """Tests for load_health_json."""

    def test_loads_valid_json(self, tmp_path):
        """Should load and return a valid JSON file."""
        data = {"job_id": "99", "nodes": []}
        fp = tmp_path / "health_99.json"
        fp.write_text(json.dumps(data))
        result = load_health_json(fp)
        assert result == data

    def test_returns_none_for_missing(self, tmp_path):
        """Should return None for a non-existent file."""
        result = load_health_json(tmp_path / "nonexistent.json")
        assert result is None

    def test_returns_none_for_invalid_json(self, tmp_path):
        """Should return None for a malformed JSON file."""
        fp = tmp_path / "bad.json"
        fp.write_text("{this is not valid json!!!")
        result = load_health_json(fp)
        assert result is None

    def test_handles_encoding_errors(self, tmp_path):
        """Should handle files with encoding issues (errors='replace')."""
        fp = tmp_path / "health_100.json"
        fp.write_bytes(b'{"job_id": "100", "nodes": [], "note": "caf\xe9"}')
        result = load_health_json(fp)
        assert result is not None
        assert result["job_id"] == "100"


# =====================================================================
# get_all_health_files
# =====================================================================

class TestGetAllHealthFiles:
    """Tests for get_all_health_files."""

    def test_finds_health_files_sorted_desc(self, tmp_outputs_dir):
        """Should find health_*.json files sorted by job_id descending."""
        with patch("data.health.OUTPUTS_DIR", tmp_outputs_dir):
            files = get_all_health_files()
            names = [f.name for f in files]
            assert "health_10002.json" in names
            assert "health_10001.json" in names
            # 10002 > 10001, so it should come first
            idx_10002 = names.index("health_10002.json")
            idx_10001 = names.index("health_10001.json")
            assert idx_10002 < idx_10001

    def test_excludes_latest(self, tmp_outputs_dir):
        """latest.json should NOT appear in the results."""
        with patch("data.health.OUTPUTS_DIR", tmp_outputs_dir):
            files = get_all_health_files()
            names = [f.name for f in files]
            assert "latest.json" not in names

    def test_empty_directory(self, tmp_path):
        """Empty directory should return an empty list."""
        empty_dir = tmp_path / "empty_outputs"
        empty_dir.mkdir()
        with patch("data.health.OUTPUTS_DIR", empty_dir):
            assert get_all_health_files() == []


# =====================================================================
# _extract_job_id (internal helper)
# =====================================================================

class TestExtractJobId:
    """Tests for the _extract_job_id internal helper."""

    def test_valid_filename(self):
        """Should extract numeric ID from health_12345.json."""
        assert _extract_job_id("health_12345.json") == 12345

    def test_no_match(self):
        """Non-matching filenames should return 0."""
        assert _extract_job_id("latest.json") == 0
        assert _extract_job_id("perftest_999.json") == 0

    def test_large_id(self):
        """Should handle very large job IDs."""
        assert _extract_job_id("health_9999999.json") == 9999999
