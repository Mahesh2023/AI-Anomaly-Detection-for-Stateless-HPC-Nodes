"""Tests for the provider-aware helpers in checks/helpers.py.

Covers: run_check_command, check_command_available, get_cluster_nodes.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from checks.helpers import (
    FAIL,
    PASS,
    SKIP,
    WARN,
    _item,
    check_command_available,
    get_cluster_nodes,
    run_check_command,
)

# ---------------------------------------------------------------------------
# run_check_command
# ---------------------------------------------------------------------------

class TestRunCheckCommand:
    """Tests for run_check_command()."""

    def test_provider_success(self):
        """Provider returns a result — use it."""
        mock_result = SimpleNamespace(exit_code=0, stdout="ok", stderr="")
        mock_provider = MagicMock()
        mock_provider.run_command.return_value = mock_result

        with patch("providers.factory.get_provider", return_value=mock_provider):
            rc, out, err = run_check_command("echo hello", host="node01")

        assert rc == 0
        assert out == "ok"
        assert err == ""
        mock_provider.run_command.assert_called_once_with(
            "echo hello", node="node01", timeout=30.0,
        )

    def test_provider_success_no_host(self):
        """Default host is None when not specified."""
        mock_result = SimpleNamespace(exit_code=0, stdout="", stderr="")
        mock_provider = MagicMock()
        mock_provider.run_command.return_value = mock_result

        with patch("providers.factory.get_provider", return_value=mock_provider):
            run_check_command("id")

        mock_provider.run_command.assert_called_once_with("id", node=None, timeout=30.0)

    def test_provider_nonzero_exit(self):
        """Provider returns non-zero exit code."""
        mock_result = SimpleNamespace(exit_code=127, stdout="", stderr="not found")
        mock_provider = MagicMock()
        mock_provider.run_command.return_value = mock_result

        with patch("providers.factory.get_provider", return_value=mock_provider):
            rc, out, err = run_check_command("nonexistent")

        assert rc == 127
        assert err == "not found"

    def test_custom_timeout(self):
        """Custom timeout is forwarded to provider."""
        mock_result = SimpleNamespace(exit_code=0, stdout="", stderr="")
        mock_provider = MagicMock()
        mock_provider.run_command.return_value = mock_result

        with patch("providers.factory.get_provider", return_value=mock_provider):
            run_check_command("sleep 1", timeout=60.0)

        mock_provider.run_command.assert_called_once_with(
            "sleep 1", node=None, timeout=60.0,
        )

    def test_provider_fails_fallback_ssh(self):
        """Provider raises — falls back to ssh_run successfully."""
        with patch("providers.factory.get_provider", side_effect=RuntimeError("no provider")):
            with patch("ssh_utils.ssh_run", return_value=(0, "ssh-ok", "")) as mock_ssh:
                rc, out, err = run_check_command("ls", host="node1")

        assert rc == 0
        assert out == "ssh-ok"
        mock_ssh.assert_called_once_with("ls", host="node1")

    def test_provider_run_raises_fallback_ssh(self):
        """Provider.run_command raises — falls back to ssh_run."""
        mock_provider = MagicMock()
        mock_provider.run_command.side_effect = ConnectionError("timeout")

        with patch("providers.factory.get_provider", return_value=mock_provider):
            with patch("ssh_utils.ssh_run", return_value=(0, "fallback", "")):
                rc, out, err = run_check_command("uptime", host="h1")

        assert rc == 0
        assert out == "fallback"

    def test_both_fail(self):
        """Both provider and ssh_run fail — returns (1, '', error)."""
        with patch("providers.factory.get_provider", side_effect=RuntimeError("nope")):
            with patch("ssh_utils.ssh_run", side_effect=Exception("ssh broken")):
                rc, out, err = run_check_command("bad")

        assert rc == 1
        assert out == ""
        assert "ssh broken" in err

    def test_default_timeout_is_30(self):
        """Default timeout is 30.0."""
        mock_result = SimpleNamespace(exit_code=0, stdout="", stderr="")
        mock_provider = MagicMock()
        mock_provider.run_command.return_value = mock_result

        with patch("providers.factory.get_provider", return_value=mock_provider):
            run_check_command("date")

        _, kwargs = mock_provider.run_command.call_args
        assert kwargs["timeout"] == 30.0


# ---------------------------------------------------------------------------
# check_command_available
# ---------------------------------------------------------------------------

class TestCheckCommandAvailable:
    """Tests for check_command_available()."""

    def test_command_found(self):
        mock_result = SimpleNamespace(exit_code=0, stdout="/usr/bin/python3", stderr="")
        mock_provider = MagicMock()
        mock_provider.run_command.return_value = mock_result

        with patch("providers.factory.get_provider", return_value=mock_provider):
            assert check_command_available("python3") is True

    def test_command_not_found(self):
        mock_result = SimpleNamespace(exit_code=1, stdout="", stderr="")
        mock_provider = MagicMock()
        mock_provider.run_command.return_value = mock_result

        with patch("providers.factory.get_provider", return_value=mock_provider):
            assert check_command_available("nonexistent_cmd") is False

    def test_uses_which(self):
        mock_result = SimpleNamespace(exit_code=0, stdout="", stderr="")
        mock_provider = MagicMock()
        mock_provider.run_command.return_value = mock_result

        with patch("providers.factory.get_provider", return_value=mock_provider):
            check_command_available("git", host="node01")

        cmd = mock_provider.run_command.call_args[0][0]
        assert "which git" in cmd

    def test_uses_10s_timeout(self):
        mock_result = SimpleNamespace(exit_code=0, stdout="", stderr="")
        mock_provider = MagicMock()
        mock_provider.run_command.return_value = mock_result

        with patch("providers.factory.get_provider", return_value=mock_provider):
            check_command_available("ls")

        _, kwargs = mock_provider.run_command.call_args
        assert kwargs["timeout"] == 10.0

    def test_host_forwarded(self):
        mock_result = SimpleNamespace(exit_code=0, stdout="", stderr="")
        mock_provider = MagicMock()
        mock_provider.run_command.return_value = mock_result

        with patch("providers.factory.get_provider", return_value=mock_provider):
            check_command_available("slurmctld", host="headnode")

        _, kwargs = mock_provider.run_command.call_args
        assert kwargs["node"] == "headnode"


# ---------------------------------------------------------------------------
# get_cluster_nodes
# ---------------------------------------------------------------------------

class TestGetClusterNodes:
    """Tests for get_cluster_nodes()."""

    def test_returns_node_names(self):
        nodes = [
            SimpleNamespace(name="node01"),
            SimpleNamespace(name="node02"),
            SimpleNamespace(name="gpu-node03"),
        ]
        mock_provider = MagicMock()
        mock_provider.get_nodes.return_value = nodes

        with patch("providers.factory.get_provider", return_value=mock_provider):
            result = get_cluster_nodes()

        assert result == ["node01", "node02", "gpu-node03"]

    def test_empty_cluster(self):
        mock_provider = MagicMock()
        mock_provider.get_nodes.return_value = []

        with patch("providers.factory.get_provider", return_value=mock_provider):
            result = get_cluster_nodes()

        assert result == []

    def test_provider_fails_returns_empty(self):
        with patch("providers.factory.get_provider", side_effect=RuntimeError):
            result = get_cluster_nodes()

        assert result == []

    def test_get_nodes_raises_returns_empty(self):
        mock_provider = MagicMock()
        mock_provider.get_nodes.side_effect = Exception("network error")

        with patch("providers.factory.get_provider", return_value=mock_provider):
            result = get_cluster_nodes()

        assert result == []


# ---------------------------------------------------------------------------
# Smoke / import tests
# ---------------------------------------------------------------------------

class TestImports:
    """Verify module-level imports work and constants are intact."""

    def test_import_run_check_command(self):
        assert callable(run_check_command)

    def test_import_check_command_available(self):
        assert callable(check_command_available)

    def test_import_get_cluster_nodes(self):
        assert callable(get_cluster_nodes)

    def test_constants(self):
        assert PASS == "pass"
        assert FAIL == "fail"
        assert WARN == "warn"
        assert SKIP == "skip"

    def test_item_helper(self):
        item = _item("test", PASS, "detail")
        assert item == {"name": "test", "status": "pass", "detail": "detail"}
