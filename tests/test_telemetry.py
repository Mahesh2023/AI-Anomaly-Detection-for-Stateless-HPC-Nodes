"""
Tests for the MARCE / NERSC telemetry framework.

Covers:
  - Registry: metric catalogue, lookups, enum consistency
  - Collector base: MetricSample, BaseCollector, CollectionEngine
  - iDRAC collector: report parsing, FQDD extraction, health encoding
  - DCGM collector: dcgmi parsing, nvidia-smi fallback
  - Omnia collector: Slurm, K8s, OS metric extraction
  - SlurmJobCollector: sacct parsing, elapsed conversion
  - SFM collector: interface stats, fabric health
  - OME collector: power, cooling, device health
  - PowerScale collector: performance stats, capacity
  - InfiniBand collector: UFM, perfquery
  - Prometheus bridge: rendering, label escaping
"""
from __future__ import annotations

import pytest

# ---------------------------------------------------------------------------
# Registry tests
# ---------------------------------------------------------------------------
from telemetry.registry import (
    METRICS,
    Collector,
    MetricCategory,
    MetricType,
    get_metric_by_id,
    get_metric_by_name,
    get_metrics_by_category,
    get_metrics_by_collector,
)


class TestRegistry:
    """Tests for telemetry.registry."""

    def test_total_metrics_count(self):
        assert len(METRICS) == 151

    def test_ids_unique(self):
        ids = [m.id for m in METRICS]
        assert len(ids) == len(set(ids))

    def test_ids_contiguous(self):
        ids = sorted(m.id for m in METRICS)
        assert ids == list(range(1, 152))

    def test_names_unique(self):
        names = [m.name for m in METRICS]
        assert len(names) == len(set(names))

    def test_all_have_category(self):
        for m in METRICS:
            assert isinstance(m.category, MetricCategory)

    def test_all_have_collector(self):
        for m in METRICS:
            assert isinstance(m.collector, Collector)

    def test_all_have_metric_type(self):
        for m in METRICS:
            assert isinstance(m.metric_type, MetricType)

    def test_lookup_by_name(self):
        m = get_metric_by_name("cpu_utilization_pct")
        assert m is not None
        assert m.id == 1
        assert m.category == MetricCategory.CPU

    def test_lookup_by_name_missing(self):
        assert get_metric_by_name("nonexistent") is None

    def test_lookup_by_id(self):
        m = get_metric_by_id(16)
        assert m is not None
        assert m.name == "dcgm_gpu_utilization"

    def test_lookup_by_id_missing(self):
        assert get_metric_by_id(9999) is None

    def test_get_by_category(self):
        cpu = get_metrics_by_category(MetricCategory.CPU)
        assert len(cpu) == 9  # metrics 1-9
        assert all(m.category == MetricCategory.CPU for m in cpu)

    def test_get_by_collector(self):
        dcgm = get_metrics_by_collector(Collector.DCGM)
        assert len(dcgm) == 15  # metrics 16-30
        assert all(m.collector == Collector.DCGM for m in dcgm)

    def test_metric_def_frozen(self):
        m = METRICS[0]
        with pytest.raises(AttributeError):
            m.id = 999  # type: ignore[misc]

    @pytest.mark.parametrize("cat,expected_count", [
        (MetricCategory.CPU, 9),
        (MetricCategory.MEMORY, 6),
        (MetricCategory.GPU, 15),
        (MetricCategory.GPU_OOB, 4),
        (MetricCategory.POWER_NODE, 11),
        (MetricCategory.POWER_RACK, 3),
        (MetricCategory.THERMAL, 10),
        (MetricCategory.COOLING, 8),
        (MetricCategory.ETHERNET, 13),
        (MetricCategory.INFINIBAND, 6),
        (MetricCategory.NIC_RDMA, 8),
        (MetricCategory.STORAGE_PSS, 6),
        (MetricCategory.STORAGE_QSS, 5),
        (MetricCategory.DISK_HEALTH, 9),
        (MetricCategory.HW_HEALTH, 7),
        (MetricCategory.SLURM_WORKLOAD, 6),
        (MetricCategory.JOB_LEVEL, 7),
        (MetricCategory.AVAILABILITY, 5),
        (MetricCategory.K8S, 4),
        (MetricCategory.OS_NODE, 9),
    ])
    def test_category_counts(self, cat, expected_count):
        assert len(get_metrics_by_category(cat)) == expected_count


# ---------------------------------------------------------------------------
# Collector base tests
# ---------------------------------------------------------------------------

from telemetry.collector import BaseCollector, CollectionEngine, MetricSample


class _DummyCollector(BaseCollector):
    """Test double."""

    def __init__(self, samples: list[MetricSample] | None = None, available: bool = True):
        self._samples = samples or []
        self._available = available

    @property
    def collector_type(self) -> Collector:
        return Collector.COMPUTED

    def collect(self, target: str, **kwargs) -> list[MetricSample]:
        return self._samples

    def is_available(self) -> bool:
        return self._available


class TestMetricSample:
    def test_creation(self):
        m = METRICS[0]
        s = MetricSample(metric=m, value=42.0, labels={"host": "n1"})
        assert s.value == 42.0
        assert s.labels["host"] == "n1"

    def test_frozen(self):
        m = METRICS[0]
        s = MetricSample(metric=m, value=1.0)
        with pytest.raises(AttributeError):
            s.value = 2.0  # type: ignore[misc]


class TestCollectionEngine:
    def test_register_and_list(self):
        engine = CollectionEngine()
        c = _DummyCollector()
        engine.register(c)
        assert len(engine.collectors) == 1

    def test_collect_all_empty_targets(self):
        m = METRICS[0]
        c = _DummyCollector(samples=[MetricSample(m, 99.0)])
        engine = CollectionEngine()
        engine.register(c)
        result = engine.collect_all()
        assert len(result) == 1
        assert result[0].value == 99.0

    def test_collect_all_with_targets(self):
        m = METRICS[0]
        c = _DummyCollector(samples=[MetricSample(m, 1.0)])
        engine = CollectionEngine()
        engine.register(c)
        result = engine.collect_all(targets=["t1", "t2"])
        assert len(result) == 2

    def test_unavailable_collector_skipped(self):
        c = _DummyCollector(available=False)
        engine = CollectionEngine()
        engine.register(c)
        assert engine.collect_all(targets=["t1"]) == []

    def test_last_samples(self):
        m = METRICS[0]
        c = _DummyCollector(samples=[MetricSample(m, 7.0)])
        engine = CollectionEngine()
        engine.register(c)
        engine.collect_all()
        assert len(engine.last_samples) == 1

    def test_timestamp_injected(self):
        m = METRICS[0]
        c = _DummyCollector(samples=[MetricSample(m, 5.0)])
        engine = CollectionEngine()
        engine.register(c)
        result = engine.collect_all()
        assert result[0].timestamp > 0


# ---------------------------------------------------------------------------
# iDRAC collector tests
# ---------------------------------------------------------------------------

from telemetry.collectors.idrac import (
    IdracCollector,
    _encode_health_string,
    _extract_fqdd,
    get_idrac_categories,
)


class TestIdracHelpers:
    def test_extract_fqdd_path(self):
        assert _extract_fqdd("/redfish/v1/Sensors/SystemBoardInletTemp") == "SystemBoardInletTemp"

    def test_extract_fqdd_simple(self):
        assert _extract_fqdd("CPU.Socket.1") == "CPU.Socket.1"

    def test_encode_health_ok(self):
        assert _encode_health_string("OK") == 0.0

    def test_encode_health_warning(self):
        assert _encode_health_string("Warning") == 1.0

    def test_encode_health_critical(self):
        assert _encode_health_string("Critical") == 2.0

    def test_encode_health_unknown(self):
        assert _encode_health_string("SomethingElse") == 3.0


class TestIdracCollector:
    def _make_report(self, entries):
        return {"MetricValues": entries}

    def test_collect_parses_system_usage(self):
        def fake_get(bmc_ip, path):
            if "SystemUsage" in path:
                return self._make_report([
                    {"MetricId": "CPUUsage", "MetricValue": "65"},
                    {"MetricId": "MemoryUsage", "MetricValue": "40"},
                ])
            return None

        coll = IdracCollector(redfish_get_fn=fake_get)
        samples = coll.collect("10.0.0.1")
        names = {s.metric.name for s in samples}
        assert "cpu_utilization_pct" in names
        assert "memory_usage_pct" in names

    def test_collect_handles_empty(self):
        coll = IdracCollector(redfish_get_fn=lambda b, p: None)
        assert coll.collect("10.0.0.1") == []

    def test_collector_type(self):
        coll = IdracCollector()
        assert coll.collector_type == Collector.IDRAC

    def test_get_idrac_categories(self):
        cats = get_idrac_categories()
        assert len(cats) > 0
        assert all(isinstance(c, MetricCategory) for c in cats)


# ---------------------------------------------------------------------------
# DCGM collector tests
# ---------------------------------------------------------------------------

from telemetry.collectors.dcgm import DcgmCollector


class TestDcgmCollector:
    DCGMI_OUTPUT = (
        "# Entity    GPUTL  SMCLK  POWER  GTEMP  FBUSE  MCCLK  SECC   DECC"
        "   PCITX  PCIRX  NVTX   NVRX   TENAC  RTSBE  RTDBE\n"
        "0           95     1410   320.5  72     38000  1215   0      0"
        "      5000   4000   3000   2500   0.85   0      0\n"
    )

    NVIDIA_SMI_OUTPUT = "95, 1410, 320.5, 72, 38000, 1215, 0, 0\n"

    def test_parse_dcgmi(self):
        coll = DcgmCollector(ssh_run_fn=lambda h, c: self.DCGMI_OUTPUT)
        samples = coll.collect("node1")
        assert len(samples) > 0
        names = {s.metric.name for s in samples}
        assert "dcgm_gpu_utilization" in names
        assert "dcgm_gpu_power_watts" in names

    def test_parse_nvidia_smi_fallback(self):
        calls = []

        def ssh_fn(h, c):
            calls.append(c)
            if "dcgmi" in c:
                raise RuntimeError("not installed")
            return self.NVIDIA_SMI_OUTPUT

        coll = DcgmCollector(ssh_run_fn=ssh_fn)
        samples = coll.collect("node1")
        assert len(samples) > 0
        # Should have tried dcgmi first
        assert any("dcgmi" in c for c in calls)

    def test_collector_type(self):
        coll = DcgmCollector()
        assert coll.collector_type == Collector.DCGM


# ---------------------------------------------------------------------------
# Omnia collector tests
# ---------------------------------------------------------------------------

from telemetry.collectors.omnia import OmniaCollector, SlurmJobCollector


class TestOmniaCollector:
    def _make_ssh(self, responses: dict[str, str]):
        """Create an ssh_run_fn that returns canned responses based on command substring."""
        def fn(host, cmd):
            for key, val in responses.items():
                if key in cmd:
                    return val
            return ""
        return fn

    def test_collect_slurm_running(self):
        ssh = self._make_ssh({
            "squeue": "5",
            "sacct": "3",
            "sinfo": "  10 idle\n  2 down\n",
        })
        coll = OmniaCollector(ssh_run_fn=ssh)
        samples = coll._collect_slurm("head")
        names = {s.metric.name for s in samples}
        assert "slurm_running_jobs" in names or "slurm_queued_jobs" in names

    def test_parse_sinfo(self):
        raw = "  10 idle\n  5 mixed\n  2 down\n  1 drained\n"
        up, down, total = OmniaCollector._parse_sinfo(raw)
        assert up == 15
        assert down == 3
        assert total == 18

    def test_collect_k8s_pass(self):
        ssh = self._make_ssh({
            "kubectl get pods": "  10 Running\n  2 Completed\n",
            "kubectl get nodes": "Ready\nReady\n",
            "livez": "ok\n",
        })
        coll = OmniaCollector(ssh_run_fn=ssh)
        samples = coll._collect_k8s("head")
        status_samples = [s for s in samples if s.metric.name == "k8s_pods_status"]
        if status_samples:
            assert status_samples[0].value == 1.0

    def test_collect_os_blocked(self):
        ssh = self._make_ssh({
            "procs_blocked": "3",
            "head -1 /proc/stat": "cpu 1000 200 300 500 400 50 10 0 0 0",
            "/proc/net/dev": "100 200",
            "HardwareCorrupted": "0",
            "smartctl": "PASSED",
            "beegfs": "0",
            "dmesg": "0",
            "who": "1",
        })
        coll = OmniaCollector(ssh_run_fn=ssh)
        samples = coll._collect_os("node1")
        names = {s.metric.name for s in samples}
        assert "blocked_processes" in names

    def test_collector_type(self):
        coll = OmniaCollector()
        assert coll.collector_type == Collector.OMNIA


class TestSlurmJobCollector:
    SACCT_OUTPUT = (
        "12345|01:30:00|2024-01-01T10:00:00|2024-01-01T10:05:00|5400|512K|gres/gpu=4|COMPLETED\n"
        "12346|0-00:05:00|2024-01-01T11:00:00|2024-01-01T11:00:30|300|1024M|gres/gpu=1|FAILED\n"
    )

    def test_elapsed_to_seconds(self):
        assert SlurmJobCollector._elapsed_to_seconds("01:30:00") == 5400.0
        assert SlurmJobCollector._elapsed_to_seconds("1-02:00:00") == 93600.0

    def test_parse_memory(self):
        assert SlurmJobCollector._parse_memory("512K") == 512.0
        assert SlurmJobCollector._parse_memory("1M") == 1024.0
        assert SlurmJobCollector._parse_memory("2G") == 2 * 1024 * 1024

    def test_parse_gpu_tres(self):
        assert SlurmJobCollector._parse_gpu_tres("gres/gpu=4") == 4.0
        assert SlurmJobCollector._parse_gpu_tres("cpu=8,mem=16G") == 0.0

    def test_collect_parses_sacct(self):
        coll = SlurmJobCollector(ssh_run_fn=lambda h, c: self.SACCT_OUTPUT)
        samples = coll.collect("head")
        names = {s.metric.name for s in samples}
        assert "job_runtime_sec" in names
        assert "job_gpu_count" in names
        # The FAILED job should contribute a job_interrupt_count
        interrupt = [s for s in samples if s.metric.name == "job_interrupt_count"]
        assert len(interrupt) >= 1

    def test_collector_type(self):
        coll = SlurmJobCollector()
        assert coll.collector_type == Collector.SLURM


# ---------------------------------------------------------------------------
# SFM collector tests
# ---------------------------------------------------------------------------

from telemetry.collectors.sfm import SfmCollector


class TestSfmCollector:
    def test_collect_interface_stats(self):
        def fake_api(url, path):
            if "interfaces" in path:
                return {"interfaces": [
                    {"name": "Eth1/1", "oper_status": "Up", "bytes_rx_tx": 1000, "crc_errors": 2},
                ]}
            if "health" in path:
                return {"bgp_connectivity": 100, "fabric_bandwidth": 95, "switch_health_score": 90}
            return None

        coll = SfmCollector(api_get_fn=fake_api)
        samples = coll.collect("https://sfm:443")
        names = {s.metric.name for s in samples}
        assert "eth_link_state" in names
        assert "sfm_bgp_status" in names

    def test_empty_when_no_target(self):
        coll = SfmCollector()
        assert coll.collect("") == []


# ---------------------------------------------------------------------------
# OME collector tests
# ---------------------------------------------------------------------------

from telemetry.collectors.ome import OmeCollector


class TestOmeCollector:
    def test_collect_power_and_cooling(self):
        def fake_api(url, path):
            if "PowerMonitoring" in path:
                return {"rack_power": 5000, "system_power": 50000, "power_budget_exceeded_count": 1}
            if "CDU" in path:
                return {
                    "inlet_temperature": 18.5,
                    "outlet_temperature": 25.0,
                    "flow_rate": 12.5,
                    "pump_speed": 3000,
                    "dew_point": 10.0,
                    "room_temperature": 22.0,
                    "room_humidity": 45.0,
                    "leak_detected": False,
                }
            if "DeviceService" in path:
                return {"value": [{"DeviceName": "node1", "DeviceHealth": "Normal"}]}
            if "Firmware" in path:
                return {"compliant_count": 9, "total_count": 10}
            return None

        coll = OmeCollector(api_get_fn=fake_api)
        samples = coll.collect("https://ome:443")
        names = {s.metric.name for s in samples}
        assert "rack_power_watts" in names
        assert "coolant_inlet_temp_c" in names
        assert "leak_detected" in names
        assert "ome_device_health" in names

    def test_empty_when_no_target(self):
        coll = OmeCollector()
        assert coll.collect("") == []


# ---------------------------------------------------------------------------
# PowerScale collector tests
# ---------------------------------------------------------------------------

from telemetry.collectors.powerscale import PowerScaleCollector


class TestPowerScaleCollector:
    def test_collect_stats_and_capacity(self):
        def fake_api(url, path):
            if "statistics" in path:
                return {"stats": [
                    {"key": "node.ifs.bytes.in.rate", "value": 1e9},
                    {"key": "node.ifs.bytes.out.rate", "value": 5e8},
                    {"key": "node.ifs.ops.in.rate", "value": 1000},
                    {"key": "node.ifs.ops.out.rate", "value": 500},
                    {"key": "node.protostats.nfs.latency", "value": 0.5},
                    {"key": "node.clientstats.active.nfs", "value": 42},
                ]}
            if "storagepool" in path:
                return {"storagepools": [
                    {"usage": {"used_bytes": 1099511627776}},  # 1 TB
                ]}
            return None

        coll = PowerScaleCollector(api_get_fn=fake_api)
        samples = coll.collect("https://pss:8080")
        names = {s.metric.name for s in samples}
        assert "pss_read_bw_gbps" in names
        assert "pss_iops" in names
        assert "pss_capacity_used_tb" in names

        tb = next(s for s in samples if s.metric.name == "pss_capacity_used_tb")
        assert abs(tb.value - 1.0) < 0.01


# ---------------------------------------------------------------------------
# InfiniBand collector tests
# ---------------------------------------------------------------------------

from telemetry.collectors.infiniband import InfiniBandCollector


class TestInfiniBandCollector:
    PERFQUERY_OUTPUT = (
        "# Port counters:\n"
        "PortXmitData:.....................1000000\n"
        "PortRcvData:......................500000\n"
        "PortXmitPkts:.....................200000\n"
        "PortRcvPkts:......................100000\n"
        "SymbolErrorCounter:...............0\n"
        "LinkErrorRecoveryCounter:.........5\n"
    )

    def test_collect_perfquery(self):
        coll = InfiniBandCollector(ssh_run_fn=lambda h, c: self.PERFQUERY_OUTPUT)
        samples = coll.collect("node1")
        names = {s.metric.name for s in samples}
        assert "ib_data_tx_rx_bytes" in names
        assert "ib_error_counter" in names

    def test_collect_ufm(self):
        def fake_api(url, path):
            return {"ports": [
                {"name": "mlx5_0/1", "state": "Active", "rate": 200},
            ]}

        coll = InfiniBandCollector(api_get_fn=fake_api)
        samples = coll.collect("ufm-server")
        names = {s.metric.name for s in samples}
        assert "ib_link_state" in names
        assert "ib_link_rate_gbps" in names


# ---------------------------------------------------------------------------
# Prometheus bridge tests
# ---------------------------------------------------------------------------

from telemetry.prometheus import _escape, _label_string, render_samples


class TestPrometheus:
    def test_render_basic(self):
        m = METRICS[0]  # cpu_utilization_pct
        s = MetricSample(metric=m, value=75.5, labels={"target": "10.0.0.1"})
        lines = render_samples([s])
        assert any("marce_telemetry_cpu_utilization_pct" in l for l in lines)
        assert any("75.5" in l for l in lines)
        assert any("HELP" in l for l in lines)
        assert any("TYPE" in l for l in lines)

    def test_render_with_timestamp(self):
        m = METRICS[0]
        s = MetricSample(metric=m, value=50.0, timestamp=1700000000.0)
        lines = render_samples([s])
        assert any("1700000000000" in l for l in lines)

    def test_deduplicates_type_declarations(self):
        m = METRICS[0]
        samples = [
            MetricSample(m, 10.0, {"gpu": "0"}),
            MetricSample(m, 20.0, {"gpu": "1"}),
        ]
        lines = render_samples(samples)
        help_lines = [l for l in lines if l.startswith("# HELP")]
        assert len(help_lines) == 1

    def test_escape_quotes(self):
        assert _escape('hello "world"') == 'hello \\"world\\"'

    def test_escape_newline(self):
        assert _escape("line1\nline2") == "line1\\nline2"

    def test_label_string_empty(self):
        assert _label_string({}) == ""

    def test_label_string_sorted(self):
        result = _label_string({"z": "1", "a": "2"})
        assert result == '{a="2",z="1"}'

    def test_render_counter_type(self):
        m = get_metric_by_name("cpu_throttle_count")
        assert m is not None
        s = MetricSample(metric=m, value=5.0)
        lines = render_samples([s])
        assert any("counter" in l for l in lines)


# ---------------------------------------------------------------------------
# Integration: full pipeline from collector → engine → prometheus
# ---------------------------------------------------------------------------

class TestIntegration:
    def test_engine_to_prometheus(self):
        """End-to-end: register collectors, collect, render."""
        m = METRICS[0]
        c = _DummyCollector(samples=[MetricSample(m, 42.0, {"node": "n1"})])
        engine = CollectionEngine()
        engine.register(c)
        engine.collect_all()

        lines = render_samples(engine.last_samples)
        assert len(lines) >= 3  # HELP, TYPE, data
        assert any("42.0" in l for l in lines)

    def test_multi_collector_pipeline(self):
        m1 = METRICS[0]  # cpu_utilization_pct
        m2 = METRICS[15]  # dcgm_gpu_utilization (id=16, index=15)
        c1 = _DummyCollector(samples=[MetricSample(m1, 55.0)])
        c2 = _DummyCollector(samples=[MetricSample(m2, 80.0)])
        engine = CollectionEngine()
        engine.register(c1)
        engine.register(c2)
        result = engine.collect_all()
        assert len(result) == 2

        lines = render_samples(result)
        assert any("cpu_utilization_pct" in l for l in lines)
        assert any("dcgm_gpu_utilization" in l for l in lines)
