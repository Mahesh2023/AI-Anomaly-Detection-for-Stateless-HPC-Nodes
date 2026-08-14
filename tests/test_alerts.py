"""
tests/test_alerts.py — Tests for the threshold-based alerting engine.

Covers: AlertStore CRUD, check_cluster_alerts with various node states,
thread safety (concurrent add/get), acknowledge/clear operations,
and check_benchmark_alerts.
"""

import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data.alerts import (
    Alert,
    AlertLevel,
    AlertStore,
    check_benchmark_alerts,
    check_cluster_alerts,
)

# =====================================================================
# AlertStore — basic CRUD
# =====================================================================

class TestAlertStoreCRUD:
    """Basic create / read / update / delete operations."""

    def setup_method(self):
        self.store = AlertStore()

    def test_add_returns_alert(self):
        alert = self.store.add(AlertLevel.INFO, "test", "hello")
        assert isinstance(alert, Alert)
        assert alert.level == AlertLevel.INFO
        assert alert.source == "test"
        assert alert.message == "hello"
        assert alert.acknowledged is False

    def test_add_with_node(self):
        alert = self.store.add(AlertLevel.WARNING, "src", "msg", node="node01")
        assert alert.node == "node01"

    def test_get_all_returns_newest_first(self):
        self.store.add(AlertLevel.INFO, "s", "first")
        self.store.add(AlertLevel.INFO, "s", "second")
        self.store.add(AlertLevel.INFO, "s", "third")
        all_alerts = self.store.get_all()
        assert all_alerts[0].message == "third"
        assert all_alerts[-1].message == "first"

    def test_get_all_limit(self):
        for i in range(10):
            self.store.add(AlertLevel.INFO, "s", f"msg-{i}")
        limited = self.store.get_all(limit=3)
        assert len(limited) == 3

    def test_get_active_excludes_acknowledged(self):
        a1 = self.store.add(AlertLevel.WARNING, "s", "active")
        a2 = self.store.add(AlertLevel.WARNING, "s", "acked")
        self.store.acknowledge(a2.id)
        active = self.store.get_active()
        assert len(active) == 1
        assert active[0].id == a1.id

    def test_acknowledge_returns_true_for_existing(self):
        a = self.store.add(AlertLevel.CRITICAL, "s", "msg")
        assert self.store.acknowledge(a.id) is True

    def test_acknowledge_returns_false_for_missing(self):
        assert self.store.acknowledge("nonexistent") is False

    def test_clear_all(self):
        self.store.add(AlertLevel.INFO, "s", "a")
        self.store.add(AlertLevel.INFO, "s", "b")
        removed = self.store.clear_all()
        assert removed == 2
        assert self.store.get_all() == []

    def test_count_by_level(self):
        self.store.add(AlertLevel.CRITICAL, "s", "c1")
        self.store.add(AlertLevel.CRITICAL, "s", "c2")
        self.store.add(AlertLevel.WARNING, "s", "w1")
        self.store.add(AlertLevel.INFO, "s", "i1")
        counts = self.store.count_by_level()
        assert counts == {"CRITICAL": 2, "WARNING": 1, "INFO": 1}

    def test_count_by_level_excludes_acknowledged(self):
        a = self.store.add(AlertLevel.CRITICAL, "s", "c1")
        self.store.add(AlertLevel.CRITICAL, "s", "c2")
        self.store.acknowledge(a.id)
        counts = self.store.count_by_level()
        assert counts["CRITICAL"] == 1

    def test_auto_generated_id_is_unique(self):
        ids = {self.store.add(AlertLevel.INFO, "s", f"m{i}").id for i in range(50)}
        assert len(ids) == 50

    def test_empty_store(self):
        assert self.store.get_all() == []
        assert self.store.get_active() == []
        assert self.store.count_by_level() == {"CRITICAL": 0, "WARNING": 0, "INFO": 0}


# =====================================================================
# check_cluster_alerts — various node states
# =====================================================================

class TestCheckClusterAlerts:
    """Verify alerts generated for various cluster conditions."""

    def setup_method(self):
        # Reset the module-level alert_store before each test
        from data.alerts import alert_store
        alert_store.clear_all()

    def _make_cluster(self, nodes_dict):
        return {"job": {}, "nodes": nodes_dict}

    def test_none_status_produces_no_alerts(self):
        alerts = check_cluster_alerts(None)
        assert alerts == []

    def test_gpu_error_generates_critical(self):
        cluster = self._make_cluster({
            "gpu-node": {
                "flags": ["gpu_error"],
                "basic": {}, "cpu": {}, "memory": {},
            }
        })
        alerts = check_cluster_alerts(cluster)
        crit = [a for a in alerts if a.level == AlertLevel.CRITICAL]
        assert len(crit) >= 1
        assert "gpu_node" in crit[0].message.lower() or "gpu" in crit[0].message.lower()

    def test_slurmd_inactive_generates_critical(self):
        cluster = self._make_cluster({
            "node01": {
                "flags": [],
                "basic": {"slurmd_active": "inactive"},
                "cpu": {}, "memory": {},
            }
        })
        alerts = check_cluster_alerts(cluster)
        crit = [a for a in alerts if a.level == AlertLevel.CRITICAL]
        assert len(crit) == 1
        assert "slurmd" in crit[0].message.lower()

    def test_net_link_down_generates_warning(self):
        cluster = self._make_cluster({
            "node02": {
                "flags": ["net_link_down"],
                "basic": {}, "cpu": {}, "memory": {},
            }
        })
        alerts = check_cluster_alerts(cluster)
        warns = [a for a in alerts if a.level == AlertLevel.WARNING]
        assert len(warns) >= 1
        assert "link" in warns[0].message.lower() or "network" in warns[0].message.lower()

    def test_high_load_generates_warning(self):
        cluster = self._make_cluster({
            "node03": {
                "flags": [],
                "basic": {"loadavg": "120.5 100.0 90.0"},
                "cpu": {"cpus": 128},
                "memory": {},
            }
        })
        alerts = check_cluster_alerts(cluster)
        warns = [a for a in alerts if a.level == AlertLevel.WARNING]
        assert len(warns) >= 1
        assert "load" in warns[0].message.lower()

    def test_high_memory_generates_warning(self):
        cluster = self._make_cluster({
            "node04": {
                "flags": [],
                "basic": {},
                "cpu": {},
                "memory": {"total_gb": 512, "available_gb": 20},
            }
        })
        alerts = check_cluster_alerts(cluster)
        warns = [a for a in alerts if a.level == AlertLevel.WARNING]
        assert len(warns) >= 1
        assert "memory" in warns[0].message.lower()

    def test_ntp_offset_high_generates_info(self):
        cluster = self._make_cluster({
            "node05": {
                "flags": ["ntp_offset_high"],
                "basic": {}, "cpu": {}, "memory": {},
            }
        })
        alerts = check_cluster_alerts(cluster)
        infos = [a for a in alerts if a.level == AlertLevel.INFO]
        assert len(infos) == 1
        assert "ntp" in infos[0].message.lower()

    def test_healthy_node_no_alerts(self):
        cluster = self._make_cluster({
            "good-node": {
                "flags": [],
                "basic": {"slurmd_active": "active", "loadavg": "2.0 1.5 1.0"},
                "cpu": {"cpus": 64},
                "memory": {"total_gb": 512, "available_gb": 400},
            }
        })
        alerts = check_cluster_alerts(cluster)
        assert len(alerts) == 0

    def test_multiple_flags_on_same_node(self):
        cluster = self._make_cluster({
            "bad-node": {
                "flags": ["gpu_error", "net_link_down", "ntp_offset_high"],
                "basic": {"slurmd_active": "inactive"},
                "cpu": {}, "memory": {},
            }
        })
        alerts = check_cluster_alerts(cluster)
        # gpu_error=CRITICAL, slurmd=CRITICAL, net_link_down=WARNING, ntp=INFO
        assert len(alerts) == 4


# =====================================================================
# check_benchmark_alerts
# =====================================================================

class TestCheckBenchmarkAlerts:
    """Verify alerts from benchmark baseline deviations."""

    def setup_method(self):
        from data.alerts import alert_store
        alert_store.clear_all()

    def test_fail_results_generate_warnings(self):
        results = [
            {"node": "n1", "metric": "gflops", "value": 50, "threshold": ">= 100",
             "status": "FAIL"},
            {"node": "n2", "metric": "gflops", "value": 120, "threshold": ">= 100",
             "status": "PASS"},
        ]
        alerts = check_benchmark_alerts("hpl", results)
        assert len(alerts) == 1
        assert alerts[0].level == AlertLevel.WARNING
        assert "n1" in alerts[0].message

    def test_all_pass_no_alerts(self):
        results = [
            {"node": "n1", "metric": "triad_mbs", "value": 5000,
             "threshold": ">= 4000", "status": "PASS"},
        ]
        alerts = check_benchmark_alerts("stream", results)
        assert len(alerts) == 0

    def test_empty_results(self):
        alerts = check_benchmark_alerts("stress", [])
        assert len(alerts) == 0


# =====================================================================
# Thread safety
# =====================================================================

class TestAlertStoreThreadSafety:
    """Concurrent add / get should not corrupt state."""

    def test_concurrent_add_and_get(self):
        store = AlertStore()
        errors = []

        def writer(n):
            try:
                for i in range(100):
                    store.add(AlertLevel.INFO, "writer", f"msg-{n}-{i}")
            except Exception as exc:
                errors.append(exc)

        def reader():
            try:
                for _ in range(100):
                    store.get_all()
                    store.get_active()
                    store.count_by_level()
            except Exception as exc:
                errors.append(exc)

        threads = [
            threading.Thread(target=writer, args=(0,)),
            threading.Thread(target=writer, args=(1,)),
            threading.Thread(target=reader),
            threading.Thread(target=reader),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        assert errors == [], f"Thread safety errors: {errors}"
        # Two writers × 100 each
        assert len(store.get_all(limit=999)) == 200

    def test_concurrent_acknowledge(self):
        store = AlertStore()
        alert_ids = [store.add(AlertLevel.WARNING, "s", f"m{i}").id for i in range(50)]

        def ack_half(start, step):
            for i in range(start, 50, step):
                store.acknowledge(alert_ids[i])

        t1 = threading.Thread(target=ack_half, args=(0, 2))
        t2 = threading.Thread(target=ack_half, args=(1, 2))
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        # All should be acknowledged
        active = store.get_active()
        assert len(active) == 0
