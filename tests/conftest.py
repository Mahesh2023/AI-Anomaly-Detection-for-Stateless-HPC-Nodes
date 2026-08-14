"""
Shared pytest fixtures for the HPC dashboard test suite.

Provides realistic sample data structures that mirror production health-check
JSON, consolidated node dicts, stress-test SLURM logs, and temporary dirs.
"""

import json

import pytest

# ─────────────────────────────────────────────────────────────────────────
# Fixture: sample_health_json
# ─────────────────────────────────────────────────────────────────────────

@pytest.fixture
def sample_health_json():
    """Realistic health-check JSON dict with 2 nodes and diverse sections.

    Node 1 (lmslurmnode001): healthy, slurmd active, no flags.
    Node 2 (lmslurmnode002): has issues — slurmd inactive, link-down warning.
    """
    return {
        "job_id": "12345",
        "batch_host": "lmslurmnode001",
        "timestamp": "2025-01-15 10:30:00",
        "totals": {"total_nodes": 2, "ok": 1, "warn": 1},
        "nodes": [
            # ── Node 1, section BASIC ──
            {
                "node": "lmslurmnode001",
                "sections": {
                    "BASIC": {
                        "parsed": {
                            "node": "lmslurmnode001",
                            "timestamp": "2025-01-15 10:30:00",
                            "kernel": "5.15.0-91-generic",
                            "os": "Ubuntu 22.04.3 LTS",
                            "uptime": "up 3 days, 7 hours, 22 minutes",
                            "loadavg": "2.15 1.98 1.75",
                            "slurmd_active": "active",
                        },
                        "raw": (
                            "node=lmslurmnode001\n"
                            "timestamp=2025-01-15 10:30:00\n"
                            "kernel=5.15.0-91-generic\n"
                            "os=Ubuntu 22.04.3 LTS\n"
                            "uptime=up 3 days, 7 hours, 22 minutes\n"
                            "loadavg=2.15 1.98 1.75\n"
                            "slurmd_active=active\n"
                        ),
                    },
                },
            },
            # ── Node 1, section MEMORY ──
            {
                "node": "lmslurmnode001",
                "sections": {
                    "MEMORY": {
                        "raw": (
                            "Mem:          503Gi        12Gi       450Gi       1.2Gi        40Gi       480Gi\n"
                            "MemTotal:     527564800 kB\n"
                            "MemFree:      471859200 kB\n"
                            "MemAvailable: 503316480 kB\n"
                        ),
                    },
                },
            },
            # ── Node 1, section CPU ──
            {
                "node": "lmslurmnode001",
                "sections": {
                    "CPU": {
                        "raw": (
                            "Architecture:          x86_64\n"
                            "CPU(s):                128\n"
                            "Thread(s) per core:    2\n"
                            "Core(s) per socket:    32\n"
                            "Socket(s):             2\n"
                            "Model name:            AMD EPYC 9454 48-Core Processor\n"
                            "CPU max MHz:           3810.5470\n"
                            "CPU min MHz:           1500.0000\n"
                            "CPU(s) scaling MHz:    56%\n"
                            "L3 cache:              256 MiB\n"
                            "NUMA node(s):          2\n"
                        ),
                    },
                },
            },
            # ── Node 1, section NETWORK ──
            {
                "node": "lmslurmnode001",
                "sections": {
                    "NETWORK": {
                        "raw": (
                            "eth0 UP 10.0.0.1/24\n"
                            "lo UP 127.0.0.1/8\n"
                            "ibp5s0 UP 172.16.0.1/16\n"
                            "InfiniBand HCA detected\n"
                            "fw_ver: 28.39.1002\n"
                            "state: PORT_ACTIVE\n"
                        ),
                    },
                },
            },
            # ── Node 1, section STORAGE ──
            {
                "node": "lmslurmnode001",
                "sections": {
                    "STORAGE": {
                        "raw": (
                            "/dev/sda1    ext4    900G    120G    730G    15%    /\n"
                            "/dev/sdb1    xfs     3.5T    1.2T    2.3T    35%    /data\n"
                            "sda    disk    900G\n"
                            "sdb    disk    3.5T\n"
                        ),
                    },
                },
            },
            # ── Node 2, section BASIC (slurmd inactive) ──
            {
                "node": "lmslurmnode002",
                "sections": {
                    "BASIC": {
                        "parsed": {
                            "node": "lmslurmnode002",
                            "timestamp": "2025-01-15 10:31:00",
                            "kernel": "5.15.0-91-generic",
                            "os": "Ubuntu 22.04.3 LTS",
                            "uptime": "up 1 week, 2 days, 5 hours",
                            "loadavg": "64.5 60.1 58.3",
                            "slurmd_active": "inactive",
                        },
                        "raw": (
                            "node=lmslurmnode002\n"
                            "slurmd_active=inactive\n"
                            "loadavg=64.5 60.1 58.3\n"
                        ),
                    },
                },
            },
            # ── Node 2, section NETWORK (link down) ──
            {
                "node": "lmslurmnode002",
                "sections": {
                    "NETWORK": {
                        "raw": (
                            "eth0 DOWN\n"
                            "lo UP 127.0.0.1/8\n"
                            "WARNING: link down detected on eth0\n"
                        ),
                    },
                },
            },
            # ── Node 2, section DMESG (GPU error) ──
            {
                "node": "lmslurmnode002",
                "sections": {
                    "DMESG": {
                        "raw": (
                            "2025-01-14 GPU has fallen off the bus\n"
                            "2025-01-14 Xid (PCI:0000:41:00): 79, pid=0\n"
                        ),
                    },
                },
            },
        ],
    }


# ─────────────────────────────────────────────────────────────────────────
# Fixture: sample_node_data
# ─────────────────────────────────────────────────────────────────────────

@pytest.fixture
def sample_node_data():
    """Consolidated node data dict (as produced by consolidate_nodes).

    Represents a single healthy node with BASIC, MEMORY, CPU, NETWORK,
    STORAGE, TIME_SYNC, and DMESG sections.
    """
    return {
        "node": "lmslurmnode001",
        "flags": [],
        "sections": {
            "BASIC": {
                "parsed": {
                    "node": "lmslurmnode001",
                    "timestamp": "2025-01-15 10:30:00",
                    "kernel": "5.15.0-91-generic",
                    "os": "Ubuntu 22.04.3 LTS",
                    "uptime": "up 3 days, 7 hours, 22 minutes",
                    "loadavg": "2.15 1.98 1.75",
                    "slurmd_active": "active",
                },
                "raw": (
                    "node=lmslurmnode001\n"
                    "timestamp=2025-01-15 10:30:00\n"
                    "kernel=5.15.0-91-generic\n"
                    "os=Ubuntu 22.04.3 LTS\n"
                    "uptime=up 3 days, 7 hours, 22 minutes\n"
                    "loadavg=2.15 1.98 1.75\n"
                    "slurmd_active=active\n"
                ),
            },
            "MEMORY": {
                "raw": (
                    "Mem:          503Gi        12Gi       450Gi       1.2Gi        40Gi       480Gi\n"
                    "MemTotal:     527564800 kB\n"
                    "MemFree:      471859200 kB\n"
                    "MemAvailable: 503316480 kB\n"
                ),
            },
            "CPU": {
                "raw": (
                    "Architecture:          x86_64\n"
                    "CPU(s):                128\n"
                    "Thread(s) per core:    2\n"
                    "Core(s) per socket:    32\n"
                    "Socket(s):             2\n"
                    "Model name:            AMD EPYC 9454 48-Core Processor\n"
                    "CPU max MHz:           3810.5470\n"
                    "CPU min MHz:           1500.0000\n"
                    "CPU(s) scaling MHz:    56%\n"
                    "L3 cache:              256 MiB\n"
                    "NUMA node(s):          2\n"
                ),
            },
            "NETWORK": {
                "raw": (
                    "eth0 UP 10.0.0.1/24\n"
                    "lo UP 127.0.0.1/8\n"
                    "ibp5s0 UP 172.16.0.1/16\n"
                    "InfiniBand HCA detected\n"
                    "fw_ver: 28.39.1002\n"
                    "state: PORT_ACTIVE\n"
                ),
            },
            "STORAGE": {
                "raw": (
                    "/dev/sda1    ext4    900G    120G    730G    15%    /\n"
                    "/dev/sdb1    xfs     3.5T    1.2T    2.3T    35%    /data\n"
                    "sda    disk    900G\n"
                    "sdb    disk    3.5T\n"
                ),
            },
            "TIME_SYNC": {
                "raw": (
                    "Reference ID    : 0A0A0A01 (10.10.10.1)\n"
                    "Stratum         : 3\n"
                    "System time     : 0.000012345 seconds fast\n"
                    "Last offset     : +0.000003210 seconds\n"
                    "RMS offset      : 0.000004567 seconds\n"
                    "Frequency       : 12.345 ppm slow\n"
                    "Root delay      : 0.012345678 seconds\n"
                    "Root dispersion : 0.001234567 seconds\n"
                    "Leap status     : Normal\n"
                    "Update interval : 64.0 seconds\n"
                ),
            },
            "DMESG": {
                "raw": (
                    "2025-01-14 08:00:01 kernel: Process xyz exited\n"
                    "2025-01-14 09:30:22 kernel: Temperature above threshold\n"
                ),
            },
        },
    }


# ─────────────────────────────────────────────────────────────────────────
# Fixture: sample_stress_log
# ─────────────────────────────────────────────────────────────────────────

@pytest.fixture
def sample_stress_log():
    """Sample stress test SLURM log with <<<BEGIN_NODE>>>/<<<END_NODE>>> markers."""
    return (
        "===== Stress Test Job 67890 =====\n"
        "<<<BEGIN_NODE>>>lmslurmnode001<<<END_NODE>>>\n"
        "[CPU_BENCH]\n"
        "cpu_elapsed_ms=4200\n"
        "single_core_ms=850\n"
        "[DISK_BENCH]\n"
        "seq_write_mbps=1200.5\n"
        "seq_read_mbps=2400.3\n"
        "random_4k_iops=85000\n"
        "[MEM_BENCH]\n"
        "mem_512mb_throughput_ms=320\n"
        "<<<BEGIN_NODE>>>lmslurmnode002<<<END_NODE>>>\n"
        "[CPU_BENCH]\n"
        "cpu_elapsed_ms=4800\n"
        "single_core_ms=920\n"
        "[DISK_BENCH]\n"
        "seq_write_mbps=900.0\n"
        "seq_read_mbps=1800.0\n"
        "random_4k_iops=62000\n"
        "[MEM_BENCH]\n"
        "mem_512mb_throughput_ms=410\n"
    )


# ─────────────────────────────────────────────────────────────────────────
# Fixture: tmp_outputs_dir
# ─────────────────────────────────────────────────────────────────────────

@pytest.fixture
def tmp_outputs_dir(tmp_path):
    """Create a temporary outputs directory with sample health JSON files.

    Populates:
      - health_10001.json  (2 nodes)
      - health_10002.json  (1 node)
      - latest.json        (symlink-style copy of health_10002)
    """
    outputs = tmp_path / "outputs"
    outputs.mkdir()

    health1 = {
        "job_id": "10001",
        "timestamp": "2025-01-14 09:00:00",
        "nodes": [
            {
                "node": "node01",
                "sections": {
                    "BASIC": {
                        "parsed": {"slurmd_active": "active"},
                        "raw": "slurmd_active=active\n",
                    }
                },
            },
            {
                "node": "node02",
                "sections": {
                    "BASIC": {
                        "parsed": {"slurmd_active": "active"},
                        "raw": "slurmd_active=active\n",
                    }
                },
            },
        ],
    }
    health2 = {
        "job_id": "10002",
        "timestamp": "2025-01-15 10:00:00",
        "nodes": [
            {
                "node": "node01",
                "sections": {
                    "BASIC": {
                        "parsed": {"slurmd_active": "inactive"},
                        "raw": "slurmd_active=inactive\n",
                    }
                },
            },
        ],
    }

    (outputs / "health_10001.json").write_text(json.dumps(health1))
    (outputs / "health_10002.json").write_text(json.dumps(health2))
    (outputs / "latest.json").write_text(json.dumps(health2))

    return outputs


# ─────────────────────────────────────────────────────────────────────────
# Helper: recursively collect component IDs
# ─────────────────────────────────────────────────────────────────────────

def collect_component_ids(component, ids=None):
    """Recursively collect all component IDs from a Dash component tree."""
    if ids is None:
        ids = set()
    if hasattr(component, "id") and component.id and isinstance(component.id, str):
        ids.add(component.id)
    if hasattr(component, "children"):
        children = component.children
        if isinstance(children, (list, tuple)):
            for child in children:
                if hasattr(child, "id") or hasattr(child, "children"):
                    collect_component_ids(child, ids)
        elif hasattr(children, "id") or hasattr(children, "children"):
            collect_component_ids(children, ids)
    return ids
