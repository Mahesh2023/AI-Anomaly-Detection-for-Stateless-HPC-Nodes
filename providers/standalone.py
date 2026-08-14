"""Standalone provider — for running the dashboard without a cluster scheduler.

Returns empty or mock data gracefully so the dashboard UI can render
without any backing HPC scheduler. Useful for:

- Local development and UI prototyping
- CI/CD pipelines where no cluster is available
- Demo / training deployments
"""
from __future__ import annotations

import logging
from typing import Any

from providers.base import (
    ClusterProvider,
    ClusterType,
    CommandResult,
    JobInfo,
    NodeInfo,
    NodeState,
    ResourcePool,
)

logger = logging.getLogger(__name__)


class StandaloneProvider(ClusterProvider):
    """No-op provider for environments without a cluster scheduler.

    All operations return empty results or graceful defaults.
    Mutating operations (submit, cancel) raise :class:`NotImplementedError`.
    """

    @property
    def cluster_type(self) -> ClusterType:
        return ClusterType.STANDALONE

    @property
    def name(self) -> str:
        return "Standalone (no scheduler)"

    # ── Node Operations ──────────────────────────────────────────────────

    def get_nodes(self, partition: str | None = None) -> list[NodeInfo]:
        return []

    def get_node(self, node_name: str) -> NodeInfo | None:
        return None

    def get_idle_nodes(self, partition: str | None = None) -> list[NodeInfo]:
        return []

    def get_node_count(
        self, partition: str | None = None, state: NodeState | None = None,
    ) -> int:
        return 0

    # ── Resource Pool Operations ─────────────────────────────────────────

    def get_resource_pools(self) -> list[ResourcePool]:
        return []

    def get_default_pool(self) -> ResourcePool | None:
        return None

    # ── Job Operations ───────────────────────────────────────────────────

    def submit_job(
        self,
        script: str,
        name: str = "",
        partition: str | None = None,
        nodes: int = 1,
        **kwargs: Any,
    ) -> str:
        raise NotImplementedError(
            "Job submission is not supported in standalone mode. "
            "Configure a SLURM or Kubernetes provider to submit jobs."
        )

    def get_job(self, job_id: str) -> JobInfo | None:
        return None

    def cancel_job(self, job_id: str) -> bool:
        logger.warning("cancel_job(%s) called in standalone mode — no-op", job_id)
        return False

    def wait_for_job(
        self,
        job_id: str,
        timeout: float = 1200.0,
        poll_interval: float = 5.0,
    ) -> JobInfo:
        raise NotImplementedError(
            "Job waiting is not supported in standalone mode."
        )

    def get_job_output(self, job_id: str) -> tuple[str, str]:
        return ("", "")

    # ── Remote Execution ─────────────────────────────────────────────────

    def run_command(
        self,
        command: str,
        node: str | None = None,
        timeout: float = 30.0,
    ) -> CommandResult:
        logger.warning(
            "run_command() called in standalone mode — returning empty result"
        )
        return CommandResult(
            exit_code=-1,
            stdout="",
            stderr="Standalone mode: no remote execution available",
            host=node or "localhost",
        )

    def run_command_on_nodes(
        self,
        command: str,
        nodes: list[str],
        timeout: float = 30.0,
    ) -> dict[str, CommandResult]:
        return {
            node: CommandResult(
                exit_code=-1,
                stdout="",
                stderr="Standalone mode: no remote execution available",
                host=node,
            )
            for node in nodes
        }

    # ── File Operations ──────────────────────────────────────────────────

    def upload_file(
        self,
        local_path: str,
        remote_path: str,
        node: str | None = None,
    ) -> bool:
        logger.warning("upload_file() called in standalone mode — no-op")
        return False

    def download_file(
        self,
        remote_path: str,
        local_path: str,
        node: str | None = None,
    ) -> bool:
        logger.warning("download_file() called in standalone mode — no-op")
        return False

    # ── Health / Status ──────────────────────────────────────────────────

    def is_healthy(self) -> bool:
        """Standalone provider is always 'healthy' — it requires nothing."""
        return True

    def get_cluster_info(self) -> dict[str, Any]:
        return {
            "type": self.cluster_type.value,
            "name": self.name,
            "scheduler": "none",
            "description": "Standalone mode — no cluster scheduler configured",
        }
