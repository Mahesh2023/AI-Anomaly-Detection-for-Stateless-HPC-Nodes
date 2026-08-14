"""
tests/test_state.py — Tests for BackgroundJobState.

Covers: init, dict-like API, snapshot, staleness, transition context manager,
thread safety, and the Status enum.
"""

import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from state import BackgroundJobState, Status

# =====================================================================
# Core functionality
# =====================================================================

class TestBackgroundJobState:
    """Core functionality tests."""

    def test_init_defaults(self):
        """New state with no args should have an empty data dict."""
        s = BackgroundJobState()
        assert len(s) == 0

    def test_init_with_dict(self):
        """Passing an initial dict should populate the state."""
        s = BackgroundJobState({"status": "idle"})
        assert s["status"] == "idle"

    def test_init_custom(self):
        """Custom initial dict should be preserved."""
        s = BackgroundJobState({"status": "custom", "foo": "bar"})
        assert s["status"] == "custom"
        assert s["foo"] == "bar"

    def test_getitem_setitem(self):
        """Dict-like get/set should work."""
        s = BackgroundJobState()
        s["key"] = "value"
        assert s["key"] == "value"

    def test_getitem_missing_raises(self):
        """Accessing a missing key should raise KeyError."""
        s = BackgroundJobState()
        with pytest.raises(KeyError):
            _ = s["nonexistent"]

    def test_get_with_default(self):
        """get() should return default for missing keys."""
        s = BackgroundJobState()
        assert s.get("missing", "default") == "default"

    def test_get_existing(self):
        """get() should return value for existing keys."""
        s = BackgroundJobState({"key": "value"})
        assert s.get("key", "default") == "value"

    def test_contains(self):
        """'in' operator should work."""
        s = BackgroundJobState({"status": "idle"})
        assert "status" in s
        assert "nonexistent" not in s

    def test_update(self):
        """update() should merge dict."""
        s = BackgroundJobState({"status": "idle"})
        s.update({"status": "running", "message": "hello"})
        assert s["status"] == "running"
        assert s["message"] == "hello"

    def test_update_with_kwargs(self):
        """update() should accept keyword arguments."""
        s = BackgroundJobState()
        s.update(status="running", extra="data")
        assert s["status"] == "running"
        assert s["extra"] == "data"

    def test_snapshot(self):
        """snapshot() should return a plain dict copy."""
        s = BackgroundJobState({"status": "idle", "x": 1})
        snap = s.snapshot()
        assert isinstance(snap, dict)
        assert snap["x"] == 1
        # Modifying snapshot should not affect state
        snap["x"] = 999
        assert s["x"] == 1

    def test_snapshot_is_shallow_copy(self):
        """snapshot() returns a new dict each time."""
        s = BackgroundJobState({"a": 1})
        snap1 = s.snapshot()
        snap2 = s.snapshot()
        assert snap1 == snap2
        assert snap1 is not snap2

    def test_lock_is_reentrant(self):
        """Lock should be reentrant (RLock)."""
        s = BackgroundJobState({"status": "idle"})
        with s.lock, s.lock:  # Should not deadlock
            s["status"] = "running"
        assert s["status"] == "running"

    def test_lock_property_returns_rlock(self):
        """lock property should return a threading.RLock."""
        s = BackgroundJobState()
        assert isinstance(s.lock, type(threading.RLock()))

    def test_is_stale_fresh(self):
        """A freshly created state should not be stale."""
        s = BackgroundJobState()
        assert not s.is_stale(seconds=1)

    def test_is_stale_old(self):
        """is_stale() should detect old states."""
        s = BackgroundJobState()
        # Hack: set _updated_at to the past
        s._updated_at = time.monotonic() - 100
        assert s.is_stale(seconds=50)

    def test_is_stale_not_yet(self):
        """is_stale() should return False within the window."""
        s = BackgroundJobState()
        s._updated_at = time.monotonic() - 10
        assert not s.is_stale(seconds=60)

    def test_updated_at_changes_on_setitem(self):
        """_updated_at should update when a key is set."""
        s = BackgroundJobState()
        before = s.updated_at
        time.sleep(0.01)
        s["x"] = 1
        assert s.updated_at > before

    def test_updated_at_changes_on_update(self):
        """_updated_at should update on bulk update."""
        s = BackgroundJobState()
        before = s.updated_at
        time.sleep(0.01)
        s.update({"x": 1})
        assert s.updated_at > before


# =====================================================================
# Transition context manager
# =====================================================================

class TestTransition:
    """Tests for the transition() context manager."""

    def test_transition_sets_running(self):
        """transition() should auto-set status to running on enter."""
        s = BackgroundJobState({"status": "idle"})
        with s.transition():
            assert s["status"] == "running"

    def test_transition_sets_done(self):
        """transition() should auto-set status to done on clean exit."""
        s = BackgroundJobState({"status": "idle"})
        with s.transition():
            pass
        assert s["status"] == "done"

    def test_transition_on_error(self):
        """transition() should set error on exception."""
        s = BackgroundJobState({"status": "idle", "message": ""})
        with pytest.raises(ValueError), s.transition():
            raise ValueError("test error")
        assert s["status"] == "error"
        assert "test error" in s.get("message", "")

    def test_transition_error_without_message_key(self):
        """transition() error without 'message' key should still set status."""
        s = BackgroundJobState({"status": "idle"})
        with pytest.raises(RuntimeError), s.transition():
            raise RuntimeError("boom")
        assert s["status"] == "error"
        # No message key → message should not be injected
        assert "message" not in s

    def test_transition_custom_status_names(self):
        """transition() should respect custom running/done/error status names."""
        s = BackgroundJobState({"status": "idle"})
        with s.transition(running_status="processing", done_status="complete"):
            assert s["status"] == "processing"
        assert s["status"] == "complete"

    def test_transition_returns_state(self):
        """The 'as' variable from transition() should be the state itself."""
        s = BackgroundJobState({"status": "idle"})
        with s.transition() as ctx:
            assert ctx is s


# =====================================================================
# Thread safety
# =====================================================================

class TestThreadSafety:
    """Tests for concurrent access."""

    def test_concurrent_increments(self):
        """Concurrent access should not corrupt state."""
        s = BackgroundJobState({"counter": 0})

        def increment():
            for _ in range(1000):
                with s.lock:
                    val = s["counter"]
                    s["counter"] = val + 1

        threads = [threading.Thread(target=increment) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert s["counter"] == 4000

    def test_concurrent_reads(self):
        """Concurrent reads should not crash."""
        s = BackgroundJobState({"data": "value", "count": 42})
        errors = []

        def reader():
            try:
                for _ in range(500):
                    _ = s["data"]
                    _ = s.get("count")
                    _ = s.snapshot()
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=reader) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert errors == []


# =====================================================================
# Dict-like iteration methods
# =====================================================================

class TestDictInterface:
    """Tests for dict-like iteration methods."""

    def test_items_keys_values(self):
        """Dict-like iteration methods should work."""
        s = BackgroundJobState({"a": 1, "b": 2})
        assert set(s.keys()) == {"a", "b"}
        assert set(s.values()) == {1, 2}
        assert ("a", 1) in list(s.items())

    def test_len(self):
        """len() should return number of keys."""
        s = BackgroundJobState({"a": 1, "b": 2, "c": 3})
        assert len(s) == 3

    def test_len_empty(self):
        """Empty state should have len 0."""
        s = BackgroundJobState()
        assert len(s) == 0

    def test_iter(self):
        """Iterating should yield keys."""
        s = BackgroundJobState({"x": 10, "y": 20})
        keys = list(s)
        assert set(keys) == {"x", "y"}

    def test_repr(self):
        """repr should include the data."""
        s = BackgroundJobState({"status": "idle"})
        r = repr(s)
        assert "BackgroundJobState" in r
        assert "idle" in r


# =====================================================================
# Lock protocol (using state as context manager directly)
# =====================================================================

class TestLockProtocol:
    """Tests for using BackgroundJobState directly as a lock."""

    def test_as_context_manager(self):
        """State itself should be usable with 'with' statement."""
        s = BackgroundJobState({"status": "idle"})
        with s:
            s._data["status"] = "running"
        assert s["status"] == "running"

    def test_acquire_release(self):
        """acquire()/release() should work like a lock."""
        s = BackgroundJobState()
        assert s.acquire()
        s.release()


# =====================================================================
# get_status / set_status helpers
# =====================================================================

class TestStatusHelpers:
    """Tests for get_status and set_status convenience methods."""

    def test_get_status(self):
        s = BackgroundJobState({"status": "idle"})
        assert s.get_status() == "idle"

    def test_set_status(self):
        s = BackgroundJobState({"status": "idle"})
        s.set_status("running")
        assert s["status"] == "running"


# =====================================================================
# Status enum
# =====================================================================

class TestStatus:
    """Tests for the Status enum."""

    def test_values(self):
        assert Status.IDLE.value == "idle"
        assert Status.RUNNING.value == "running"
        assert Status.DONE.value == "done"
        assert Status.ERROR.value == "error"

    def test_all_members(self):
        """Should have exactly 4 members."""
        assert len(Status) == 4

    def test_string_comparison(self):
        """Enum values should be comparable to strings."""
        assert Status.IDLE.value == "idle"
        assert Status.RUNNING.value != "idle"


# =====================================================================
# Module-level singleton instances
# =====================================================================

class TestModuleSingletons:
    """Tests that module-level state instances are configured correctly."""

    def test_stress_state_exists(self):
        from state import stress_lock, stress_state
        assert "status" in stress_state
        assert stress_state["status"] == "idle"
        assert stress_lock is stress_state.lock

    def test_prediction_state_exists(self):
        from state import prediction_state
        assert prediction_state["status"] == "idle"

    def test_health_state_exists(self):
        from state import health_state
        assert health_state["status"] == "idle"

    def test_perftest_state_exists(self):
        from state import perftest_state
        assert perftest_state["status"] == "idle"
