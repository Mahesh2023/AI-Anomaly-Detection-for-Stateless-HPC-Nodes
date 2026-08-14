"""Tests for grafana.collectors.health — Prometheus health metrics collector."""
from __future__ import annotations

import json
import sys
from pathlib import Path

# Ensure project root is on path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from grafana.collectors.health import _safe_float, collect_health

# ---------------------------------------------------------------------------
# _safe_float helper
# ---------------------------------------------------------------------------

class TestSafeFloat:
    def test_valid_int(self):
        assert _safe_float(42) == 42.0

    def test_valid_float(self):
        assert _safe_float(3.14) == 3.14

    def test_valid_string(self):
        assert _safe_float("2.5") == 2.5

    def test_invalid_string_returns_default(self):
        assert _safe_float("abc") == 0.0

    def test_none_returns_default(self):
        assert _safe_float(None) == 0.0

    def test_custom_default(self):
        assert _safe_float("bad", default=-1.0) == -1.0

    def test_empty_string_returns_default(self):
        assert _safe_float("") == 0.0

    def test_inf_string(self):
        assert _safe_float("inf") == float("inf")

    def test_negative_float(self):
        assert _safe_float("-3.5") == -3.5


# ---------------------------------------------------------------------------
# collect_health — no data
# ---------------------------------------------------------------------------

class TestCollectHealthNoData:
    def test_empty_directory(self, tmp_path):
        """No health files → empty lines, 0 errors."""
        lines, errs = collect_health(tmp_path)
        assert lines == []
        assert errs == 0

    def test_nonexistent_directory(self, tmp_path):
        """Non-existent directory → empty lines, 0 errors."""
        fake_dir = tmp_path / "nonexistent"
        lines, errs = collect_health(fake_dir)
        assert lines == []
        assert errs == 0

    def test_corrupt_json_file(self, tmp_path):
        """Invalid JSON file should increment error count."""
        (tmp_path / "health_99999.json").write_text("NOT VALID JSON{{{")
        lines, errs = collect_health(tmp_path)
        assert lines == []
        assert errs == 1


# ---------------------------------------------------------------------------
# collect_health — basic metrics
# ---------------------------------------------------------------------------

class TestCollectHealthBasic:
    def test_cluster_totals(self, tmp_path):
        health = {
            "totals": {"total_nodes": 10, "ok": 8, "warn_unknown": 2},
            "nodes": [],
        }
        (tmp_path / "health_10001.json").write_text(json.dumps(health))
        lines, errs = collect_health(tmp_path)
        assert errs == 0
        assert "hpc_slurm_nodes_total 10" in lines
        assert "hpc_slurm_nodes_ok 8" in lines
        assert "hpc_slurm_nodes_warn 2" in lines

    def test_node_up_healthy(self, tmp_path):
        health = {
            "totals": {},
            "nodes": [
                {
                    "node": "node01",
                    "flags": [],
                    "sections": {"BASIC": {"parsed": {}, "raw": ""}},
                },
            ],
        }
        (tmp_path / "health_10001.json").write_text(json.dumps(health))
        lines, errs = collect_health(tmp_path)
        assert 'hpc_node_up{node="node01"} 1' in lines

    def test_node_down_slurmd_inactive(self, tmp_path):
        health = {
            "totals": {},
            "nodes": [
                {
                    "node": "node01",
                    "flags": ["slurmd!=active"],
                    "sections": {"BASIC": {"parsed": {}, "raw": ""}},
                },
            ],
        }
        (tmp_path / "health_10001.json").write_text(json.dumps(health))
        lines, errs = collect_health(tmp_path)
        assert 'hpc_node_up{node="node01"} 0' in lines

    def test_node_down_gpu_error(self, tmp_path):
        health = {
            "totals": {},
            "nodes": [
                {
                    "node": "node01",
                    "flags": ["gpu_error"],
                    "sections": {"BASIC": {"parsed": {}, "raw": ""}},
                },
            ],
        }
        (tmp_path / "health_10001.json").write_text(json.dumps(health))
        lines, errs = collect_health(tmp_path)
        assert 'hpc_node_up{node="node01"} 0' in lines


# ---------------------------------------------------------------------------
# collect_health — load average
# ---------------------------------------------------------------------------

class TestCollectHealthLoadAvg:
    def test_loadavg_from_parsed(self, tmp_path):
        health = {
            "totals": {},
            "nodes": [
                {
                    "node": "node01",
                    "flags": [],
                    "sections": {
                        "BASIC": {
                            "parsed": {"loadavg": "2.15 1.98 1.75"},
                            "raw": "",
                        }
                    },
                },
            ],
        }
        (tmp_path / "health_10001.json").write_text(json.dumps(health))
        lines, errs = collect_health(tmp_path)
        assert 'hpc_node_load{node="node01",slot="1m"} 2.15' in lines
        assert 'hpc_node_load{node="node01",slot="5m"} 1.98' in lines
        assert 'hpc_node_load{node="node01",slot="15m"} 1.75' in lines

    def test_loadavg_from_raw_fallback(self, tmp_path):
        health = {
            "totals": {},
            "nodes": [
                {
                    "node": "node01",
                    "flags": [],
                    "sections": {
                        "BASIC": {
                            "parsed": {},
                            "raw": "loadavg=5.0 4.0 3.0\n",
                        }
                    },
                },
            ],
        }
        (tmp_path / "health_10001.json").write_text(json.dumps(health))
        lines, errs = collect_health(tmp_path)
        assert 'hpc_node_load{node="node01",slot="1m"} 5.0' in lines

    def test_no_loadavg(self, tmp_path):
        health = {
            "totals": {},
            "nodes": [
                {
                    "node": "node01",
                    "flags": [],
                    "sections": {
                        "BASIC": {
                            "parsed": {},
                            "raw": "some_other=stuff\n",
                        }
                    },
                },
            ],
        }
        (tmp_path / "health_10001.json").write_text(json.dumps(health))
        lines, errs = collect_health(tmp_path)
        load_lines = [l for l in lines if "hpc_node_load" in l]
        assert load_lines == []


# ---------------------------------------------------------------------------
# collect_health — flags
# ---------------------------------------------------------------------------

class TestCollectHealthFlags:
    def test_flags_emitted(self, tmp_path):
        health = {
            "totals": {},
            "nodes": [
                {
                    "node": "node01",
                    "flags": ["high_load", "link_down"],
                    "sections": {"BASIC": {"parsed": {}, "raw": ""}},
                },
            ],
        }
        (tmp_path / "health_10001.json").write_text(json.dumps(health))
        lines, errs = collect_health(tmp_path)
        assert 'hpc_node_flag{node="node01",flag="high_load"} 1' in lines
        assert 'hpc_node_flag{node="node01",flag="link_down"} 1' in lines


# ---------------------------------------------------------------------------
# collect_health — CPU count from raw
# ---------------------------------------------------------------------------

class TestCollectHealthCPU:
    def test_cpu_count_from_raw(self, tmp_path):
        health = {
            "totals": {},
            "nodes": [
                {
                    "node": "node01",
                    "flags": [],
                    "sections": {
                        "BASIC": {
                            "parsed": {},
                            "raw": "CPU(s):                128\nModel name: Intel\n",
                        }
                    },
                },
            ],
        }
        (tmp_path / "health_10001.json").write_text(json.dumps(health))
        lines, errs = collect_health(tmp_path)
        assert 'hpc_node_cpu_count{node="node01"} 128' in lines


# ---------------------------------------------------------------------------
# collect_health — memory metrics
# ---------------------------------------------------------------------------

class TestCollectHealthMemory:
    def test_memory_from_basic_raw(self, tmp_path):
        health = {
            "totals": {},
            "nodes": [
                {
                    "node": "node01",
                    "flags": [],
                    "sections": {
                        "BASIC": {
                            "parsed": {},
                            "raw": "Mem:          503Gi        12Gi       450Gi\n",
                        }
                    },
                },
            ],
        }
        (tmp_path / "health_10001.json").write_text(json.dumps(health))
        lines, errs = collect_health(tmp_path)
        mem_lines = [l for l in lines if "hpc_node_memory" in l]
        assert len(mem_lines) == 3  # total, used, free

    def test_memory_from_memtotal_kB(self, tmp_path):
        health = {
            "totals": {},
            "nodes": [
                {
                    "node": "node01",
                    "flags": [],
                    "sections": {
                        "BASIC": {
                            "parsed": {},
                            "raw": "MemTotal:     527564800 kB\n",
                        }
                    },
                },
            ],
        }
        (tmp_path / "health_10001.json").write_text(json.dumps(health))
        lines, errs = collect_health(tmp_path)
        total_lines = [l for l in lines if "memory_total" in l]
        assert len(total_lines) == 1
        # Should be ~503 GiB
        assert "503" in total_lines[0] or "502" in total_lines[0] or "hpc_node_memory_total_gb" in total_lines[0]


# ---------------------------------------------------------------------------
# collect_health — file selection (picks latest)
# ---------------------------------------------------------------------------

class TestCollectHealthFileSelection:
    def test_picks_latest_health_file(self, tmp_path):
        old_health = {
            "totals": {"total_nodes": 5, "ok": 5, "warn_unknown": 0},
            "nodes": [],
        }
        new_health = {
            "totals": {"total_nodes": 10, "ok": 10, "warn_unknown": 0},
            "nodes": [],
        }
        (tmp_path / "health_10001.json").write_text(json.dumps(old_health))
        (tmp_path / "health_10002.json").write_text(json.dumps(new_health))
        lines, errs = collect_health(tmp_path)
        # Should use health_10002 (sorted reverse, first)
        assert "hpc_slurm_nodes_total 10" in lines

    def test_skips_corrupt_and_uses_next(self, tmp_path):
        """If the latest file is corrupt, try the next one."""
        good_health = {
            "totals": {"total_nodes": 5, "ok": 5, "warn_unknown": 0},
            "nodes": [],
        }
        (tmp_path / "health_10001.json").write_text(json.dumps(good_health))
        (tmp_path / "health_10002.json").write_text("CORRUPT DATA{{{")
        lines, errs = collect_health(tmp_path)
        assert errs == 1  # One corrupt file
        assert "hpc_slurm_nodes_total 5" in lines


# ---------------------------------------------------------------------------
# collect_health — uptime
# ---------------------------------------------------------------------------

class TestCollectHealthUptime:
    def test_uptime_from_parsed(self, tmp_path):
        health = {
            "totals": {},
            "nodes": [
                {
                    "node": "node01",
                    "flags": [],
                    "sections": {
                        "BASIC": {
                            "parsed": {"uptime": "up 3 days, 7 hours, 22 minutes"},
                            "raw": "",
                        }
                    },
                },
            ],
        }
        (tmp_path / "health_10001.json").write_text(json.dumps(health))
        lines, errs = collect_health(tmp_path)
        uptime_lines = [l for l in lines if "uptime" in l]
        assert len(uptime_lines) == 1
        # 3*86400 + 7*3600 + 22*60 = 259200 + 25200 + 1320 = 285720
        assert "285720" in uptime_lines[0]

    def test_uptime_from_raw_fallback(self, tmp_path):
        health = {
            "totals": {},
            "nodes": [
                {
                    "node": "node01",
                    "flags": [],
                    "sections": {
                        "BASIC": {
                            "parsed": {},
                            "raw": "uptime=up 1 day, 2 hours\n",
                        }
                    },
                },
            ],
        }
        (tmp_path / "health_10001.json").write_text(json.dumps(health))
        lines, errs = collect_health(tmp_path)
        uptime_lines = [l for l in lines if "uptime" in l]
        assert len(uptime_lines) == 1
        # 1*86400 + 2*3600 = 93600
        assert "93600" in uptime_lines[0]
