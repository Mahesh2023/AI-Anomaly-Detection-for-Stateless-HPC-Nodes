"""Tests for utils.shutdown — graceful shutdown handler."""
from __future__ import annotations

import threading
from unittest.mock import MagicMock, patch

from utils.shutdown import ShutdownHandler, handler, register_signals

# ── ShutdownHandler tests ────────────────────────────────────────────────


class TestShutdownHandler:
    """Tests for the ShutdownHandler class."""

    def test_register_and_execute_single_callback(self):
        """A registered callback is executed on shutdown."""
        sh = ShutdownHandler()
        called = []
        sh.register("test", lambda: called.append("done"))
        sh.shutdown()
        assert called == ["done"]

    def test_multiple_callbacks_reverse_order(self):
        """Multiple callbacks execute in reverse registration order (LIFO)."""
        sh = ShutdownHandler()
        order = []
        sh.register("first", lambda: order.append(1))
        sh.register("second", lambda: order.append(2))
        sh.register("third", lambda: order.append(3))
        sh.shutdown()
        assert order == [3, 2, 1]

    def test_callback_error_does_not_stop_others(self):
        """If one callback raises, the remaining callbacks still execute."""
        sh = ShutdownHandler()
        called = []

        def bad_cb():
            raise RuntimeError("boom")

        sh.register("first", lambda: called.append("first"))
        sh.register("bad", bad_cb)
        sh.register("last", lambda: called.append("last"))
        sh.shutdown()
        # "last" runs first (reverse), then "bad" raises, then "first" runs
        assert "last" in called
        assert "first" in called

    def test_is_shutting_down_initially_false(self):
        """is_shutting_down is False before shutdown()."""
        sh = ShutdownHandler()
        assert sh.is_shutting_down is False

    def test_is_shutting_down_true_after_shutdown(self):
        """is_shutting_down becomes True after shutdown()."""
        sh = ShutdownHandler()
        sh.shutdown()
        assert sh.is_shutting_down is True

    def test_double_shutdown_is_idempotent(self):
        """Calling shutdown() twice executes callbacks only once."""
        sh = ShutdownHandler()
        count = []
        sh.register("counter", lambda: count.append(1))
        sh.shutdown()
        sh.shutdown()  # Second call should be a no-op
        assert len(count) == 1

    def test_clear_resets_state(self):
        """clear() removes all callbacks and resets shutting_down."""
        sh = ShutdownHandler()
        sh.register("cb", lambda: None)
        sh.shutdown()
        assert sh.is_shutting_down is True

        sh.clear()
        assert sh.is_shutting_down is False
        # After clear, shutdown should not run old callbacks
        called = []
        sh.register("new", lambda: called.append("new"))
        sh.shutdown()
        assert called == ["new"]

    def test_clear_allows_re_shutdown(self):
        """After clear(), shutdown() can run again with new callbacks."""
        sh = ShutdownHandler()
        first_calls = []
        sh.register("a", lambda: first_calls.append(1))
        sh.shutdown()
        assert first_calls == [1]

        sh.clear()
        second_calls = []
        sh.register("b", lambda: second_calls.append(2))
        sh.shutdown()
        assert second_calls == [2]

    def test_no_callbacks_shutdown_succeeds(self):
        """shutdown() with no callbacks doesn't raise."""
        sh = ShutdownHandler()
        sh.shutdown()  # Should not raise
        assert sh.is_shutting_down is True

    def test_thread_safety_concurrent_registers(self):
        """Concurrent register calls don't corrupt the callback list."""
        sh = ShutdownHandler()
        results = []

        def register_many(start: int):
            for i in range(50):
                sh.register(f"cb_{start}_{i}", lambda v=start * 100 + i: results.append(v))

        threads = [threading.Thread(target=register_many, args=(t,)) for t in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        sh.shutdown()
        assert len(results) == 200  # 4 threads × 50 callbacks

    def test_thread_safety_concurrent_shutdown(self):
        """Concurrent shutdown() calls only execute callbacks once."""
        sh = ShutdownHandler()
        count = []
        sh.register("counter", lambda: count.append(1))

        threads = [threading.Thread(target=sh.shutdown) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(count) == 1

    def test_register_with_name(self):
        """register() stores the callback name correctly."""
        sh = ShutdownHandler()
        sh.register("my_cleanup", lambda: None)
        # Access internal state to verify (white-box test)
        assert sh._callbacks[0][0] == "my_cleanup"

    def test_callback_receives_no_arguments(self):
        """Callbacks are called with no arguments."""
        sh = ShutdownHandler()
        mock_cb = MagicMock()
        sh.register("mock", mock_cb)
        sh.shutdown()
        mock_cb.assert_called_once_with()

    def test_shutdown_logs_callback_count(self):
        """shutdown() logs how many callbacks will run."""
        sh = ShutdownHandler()
        sh.register("a", lambda: None)
        sh.register("b", lambda: None)
        with patch("utils.shutdown.logger") as mock_logger:
            sh.shutdown()
            # Check that info was called with the count
            calls = [str(c) for c in mock_logger.info.call_args_list]
            assert any("2" in c for c in calls)

    def test_failing_callback_logged_as_exception(self):
        """A failing callback is logged via logger.exception."""
        sh = ShutdownHandler()
        sh.register("bad", lambda: 1 / 0)
        with patch("utils.shutdown.logger") as mock_logger:
            sh.shutdown()
            mock_logger.exception.assert_called_once()


# ── Global handler tests ─────────────────────────────────────────────────


class TestGlobalHandler:
    """Tests for the module-level global handler."""

    def setup_method(self):
        """Reset global handler before each test."""
        handler.clear()

    def test_global_handler_is_shutdown_handler(self):
        """Module-level handler is a ShutdownHandler instance."""
        assert isinstance(handler, ShutdownHandler)

    def test_global_handler_register_and_run(self):
        """Global handler can register and execute callbacks."""
        result = []
        handler.register("global_test", lambda: result.append("ok"))
        handler.shutdown()
        assert result == ["ok"]


# ── register_signals tests ───────────────────────────────────────────────


class TestRegisterSignals:
    """Tests for the register_signals function."""

    def setup_method(self):
        """Reset global handler before each test."""
        handler.clear()

    def test_register_signals_does_not_raise(self):
        """register_signals() doesn't raise in any context."""
        # May or may not be in main thread, but should not raise
        register_signals()

    @patch("utils.shutdown.signal.signal")
    @patch("utils.shutdown.atexit.register")
    def test_register_signals_registers_atexit(self, mock_atexit, mock_signal):
        """register_signals() registers an atexit handler."""
        register_signals()
        mock_atexit.assert_called_once_with(handler.shutdown)

    @patch("utils.shutdown.signal.signal")
    @patch("utils.shutdown.atexit.register")
    def test_register_signals_sets_sigterm(self, mock_atexit, mock_signal):
        """register_signals() sets a SIGTERM handler."""
        register_signals()
        import signal as sig_mod
        sigterm_calls = [c for c in mock_signal.call_args_list if c[0][0] == sig_mod.SIGTERM]
        assert len(sigterm_calls) == 1

    @patch("utils.shutdown.signal.signal")
    @patch("utils.shutdown.atexit.register")
    def test_register_signals_sets_sigint(self, mock_atexit, mock_signal):
        """register_signals() sets a SIGINT handler."""
        register_signals()
        import signal as sig_mod
        sigint_calls = [c for c in mock_signal.call_args_list if c[0][0] == sig_mod.SIGINT]
        assert len(sigint_calls) == 1

    @patch("utils.shutdown.signal.signal", side_effect=ValueError("not main thread"))
    @patch("utils.shutdown.atexit.register")
    def test_register_signals_handles_non_main_thread(self, mock_atexit, mock_signal):
        """register_signals() handles ValueError when not in main thread."""
        # Should not raise
        register_signals()
        # atexit still registered
        mock_atexit.assert_called_once()
