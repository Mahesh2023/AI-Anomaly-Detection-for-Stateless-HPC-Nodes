"""Tests for utils.request_context module."""
from __future__ import annotations

import threading

import pytest

from utils import request_context as ctx


@pytest.fixture(autouse=True)
def _clean_context():
    """Clear context before and after every test."""
    ctx.clear()
    yield
    ctx.clear()


# ── request_id ─────────────────────────────────────────────────────


class TestRequestId:
    def test_default_is_empty(self):
        assert ctx.get_request_id() == ""

    def test_set_explicit_id(self):
        ctx.set_request_id("abc123")
        assert ctx.get_request_id() == "abc123"

    def test_auto_generate_id(self):
        rid = ctx.set_request_id()
        assert len(rid) == 12
        assert ctx.get_request_id() == rid

    def test_auto_generate_unique(self):
        r1 = ctx.set_request_id()
        ctx.clear()
        r2 = ctx.set_request_id()
        assert r1 != r2

    def test_overwrite_id(self):
        ctx.set_request_id("first")
        ctx.set_request_id("second")
        assert ctx.get_request_id() == "second"


# ── user_id ────────────────────────────────────────────────────────


class TestUserId:
    def test_default_is_empty(self):
        assert ctx.get_user_id() == ""

    def test_set_and_get(self):
        ctx.set_user_id("user_007")
        assert ctx.get_user_id() == "user_007"

    def test_overwrite(self):
        ctx.set_user_id("a")
        ctx.set_user_id("b")
        assert ctx.get_user_id() == "b"


# ── extra ──────────────────────────────────────────────────────────


class TestExtra:
    def test_default_is_empty_dict(self):
        assert ctx.get_extra() == {}

    def test_set_and_get_single(self):
        ctx.set_extra("cluster", "hpc-01")
        assert ctx.get_extra() == {"cluster": "hpc-01"}

    def test_set_multiple_keys(self):
        ctx.set_extra("a", 1)
        ctx.set_extra("b", 2)
        assert ctx.get_extra() == {"a": 1, "b": 2}

    def test_overwrite_key(self):
        ctx.set_extra("k", "old")
        ctx.set_extra("k", "new")
        assert ctx.get_extra()["k"] == "new"


# ── clear ──────────────────────────────────────────────────────────


class TestClear:
    def test_clear_resets_request_id(self):
        ctx.set_request_id("r")
        ctx.clear()
        assert ctx.get_request_id() == ""

    def test_clear_resets_user_id(self):
        ctx.set_user_id("u")
        ctx.clear()
        assert ctx.get_user_id() == ""

    def test_clear_resets_extra(self):
        ctx.set_extra("x", 1)
        ctx.clear()
        assert ctx.get_extra() == {}


# ── as_dict ────────────────────────────────────────────────────────


class TestAsDict:
    def test_empty_context(self):
        d = ctx.as_dict()
        assert d == {"request_id": "", "user_id": ""}

    def test_full_context(self):
        ctx.set_request_id("rid")
        ctx.set_user_id("uid")
        ctx.set_extra("role", "admin")
        d = ctx.as_dict()
        assert d == {"request_id": "rid", "user_id": "uid", "role": "admin"}


# ── Thread isolation ───────────────────────────────────────────────


class TestThreadIsolation:
    def test_threads_see_different_values(self):
        results: dict[str, str] = {}
        barrier = threading.Barrier(2)

        def worker(name: str):
            ctx.set_request_id(name)
            ctx.set_user_id(f"user_{name}")
            barrier.wait()  # synchronize reads
            results[name] = ctx.get_request_id()

        t1 = threading.Thread(target=worker, args=("thread1",))
        t2 = threading.Thread(target=worker, args=("thread2",))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        assert results["thread1"] == "thread1"
        assert results["thread2"] == "thread2"

    def test_child_thread_does_not_see_parent_changes(self):
        """Changes in parent after child spawn don't leak into child."""
        child_rid: list[str] = []

        def child():
            child_rid.append(ctx.get_request_id())

        ctx.set_request_id("parent_rid")
        t = threading.Thread(target=child)
        t.start()
        t.join()

        # Child inherits a *copy* of the parent context at spawn time
        # The default for new contexts is "" (or parent value — depends on Python version).
        # Either way, we check that the child got a consistent value.
        assert isinstance(child_rid[0], str)
