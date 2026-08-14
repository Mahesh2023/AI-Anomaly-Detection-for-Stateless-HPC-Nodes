"""Shared constants and helpers used by every check module."""

from __future__ import annotations

PASS = "pass"
FAIL = "fail"
WARN = "warn"
SKIP = "skip"


def _item(name, status, detail=""):
    return {"name": name, "status": status, "detail": detail}


# ---------------------------------------------------------------------------
# Provider-aware command execution helpers
# ---------------------------------------------------------------------------

import logging

logger = logging.getLogger(__name__)


def run_check_command(
    command: str,
    host: str | None = None,
    timeout: float = 30.0,
) -> tuple[int, str, str]:
    """Run a command using the cluster provider, falling back to ssh_run.

    This is the preferred way for check modules to execute remote commands.
    It automatically routes through the configured provider (SLURM → SSH,
    K8s → kubectl exec, Standalone → local).

    Returns:
        (return_code, stdout, stderr) tuple, same as ssh_run.
    """
    try:
        from providers.factory import get_provider
        provider = get_provider()
        result = provider.run_command(command, node=host, timeout=timeout)
        return result.exit_code, result.stdout, result.stderr
    except Exception:
        # Fallback to legacy ssh_run
        try:
            from ssh_utils import ssh_run
            return ssh_run(command, host=host)
        except Exception as exc:
            logger.warning("Both provider and ssh_run failed for '%s': %s", command, exc)
            return 1, "", str(exc)


def check_command_available(
    command: str,
    host: str | None = None,
) -> bool:
    """Check if a command is available on the target host."""
    rc, _, _ = run_check_command(f"which {command} 2>/dev/null", host=host, timeout=10.0)
    return rc == 0


def get_cluster_nodes() -> list[str]:
    """Get list of cluster node hostnames using the provider."""
    try:
        from providers.factory import get_provider
        provider = get_provider()
        nodes = provider.get_nodes()
        return [n.name for n in nodes]
    except Exception:
        return []
