"""Abstract benchmark runner that works with any cluster provider.

Provides a unified interface for submitting, monitoring, and collecting
benchmark results regardless of the underlying scheduler (SLURM/K8s).
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable

from settings import OUTPUTS_DIR

logger = logging.getLogger(__name__)


class BenchmarkType(Enum):
    """Supported benchmark types."""
    STREAM = "stream"
    HPL = "hpl"
    FIO = "fio"
    STRESS = "stress"
    MAX_POWER = "max_power"
    HEALTH_CHECK = "health_check"
    NVIDIA_HPL = "nvidia_hpl"
    NVIDIA_HPL_CPU = "nvidia_hpl_cpu"
    NVIDIA_STREAM = "nvidia_stream"
    NVIDIA_HPCG = "nvidia_hpcg"
    NVIDIA_NCCL = "nvidia_nccl"
    NVIDIA_OSU = "nvidia_osu"
    NVIDIA_SANITY = "nvidia_sanity"
    CUSTOM = "custom"


@dataclass
class BenchmarkConfig:
    """Configuration for a benchmark run."""
    benchmark_type: BenchmarkType
    name: str = ""
    script_content: str = ""
    script_path: str = ""
    nodes: int = 1
    partition: str | None = None  # SLURM partition or K8s namespace
    timeout: float = 1200.0
    poll_interval: float = 5.0
    gpus_per_node: int = 0
    container_image: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def display_name(self) -> str:
        return self.name or self.benchmark_type.value


@dataclass
class BenchmarkResult:
    """Result of a benchmark run."""
    benchmark_type: BenchmarkType
    job_id: str = ""
    status: str = "unknown"  # pending, running, completed, failed, timeout
    node: str = ""
    start_time: float = 0.0
    end_time: float = 0.0
    duration: float = 0.0
    output: str = ""
    error: str = ""
    metrics: dict[str, Any] = field(default_factory=dict)
    raw_data: dict[str, Any] = field(default_factory=dict)

    @property
    def succeeded(self) -> bool:
        return self.status == "completed"

    def to_dict(self) -> dict[str, Any]:
        return {
            "benchmark_type": self.benchmark_type.value,
            "job_id": self.job_id,
            "status": self.status,
            "node": self.node,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "duration": round(self.duration, 2),
            "metrics": self.metrics,
        }


class BenchmarkRunner:
    """Runs benchmarks through the cluster provider abstraction.

    Works with any ClusterProvider (SLURM, K8s, Standalone).
    """

    def __init__(self) -> None:
        self._parsers: dict[BenchmarkType, Callable] = {}

    def register_parser(self, benchmark_type: BenchmarkType, parser: Callable) -> None:
        """Register a result parser for a benchmark type."""
        self._parsers[benchmark_type] = parser

    def run(self, config: BenchmarkConfig) -> BenchmarkResult:
        """Submit and wait for a benchmark, then collect results."""
        from providers.factory import get_provider
        provider = get_provider()

        result = BenchmarkResult(
            benchmark_type=config.benchmark_type,
            start_time=time.time(),
        )

        try:
            # Get resource pool
            partition = config.partition
            if not partition:
                pool = provider.get_default_pool()
                partition = pool.name if pool else None

            # Check for available nodes
            idle_count = provider.get_node_count(partition=partition)
            if idle_count < config.nodes:
                logger.warning(
                    "Requested %d nodes but only %d available in %s",
                    config.nodes, idle_count, partition,
                )

            # Prepare script
            script = config.script_content
            if config.script_path and not script:
                with open(config.script_path) as f:
                    script = f.read()

            if not script:
                raise ValueError("No benchmark script provided")

            # Submit job
            job_id = provider.submit_job(
                script=script,
                name=config.display_name,
                partition=partition,
                nodes=config.nodes,
                gpus_per_node=config.gpus_per_node,
                image=config.container_image,
                **config.extra,
            )
            result.job_id = job_id
            result.status = "running"

            logger.info(
                "Submitted %s benchmark as job %s on %s",
                config.display_name, job_id, provider.name,
            )

            # Wait for completion
            job_info = provider.wait_for_job(
                job_id,
                timeout=config.timeout,
                poll_interval=config.poll_interval,
            )

            result.node = job_info.node
            result.status = job_info.state.value
            result.end_time = time.time()
            result.duration = result.end_time - result.start_time

            # Get output
            stdout, stderr = provider.get_job_output(job_id)
            result.output = stdout
            result.error = stderr

            # Parse results if parser registered
            if config.benchmark_type in self._parsers:
                try:
                    result.metrics = self._parsers[config.benchmark_type](stdout)
                except Exception as exc:
                    logger.warning("Failed to parse %s results: %s", config.display_name, exc)

        except Exception as exc:
            result.status = "failed"
            result.error = str(exc)
            result.end_time = time.time()
            result.duration = result.end_time - result.start_time
            logger.error("Benchmark %s failed: %s", config.display_name, exc)

        return result

    def save_result(self, result: BenchmarkResult, output_dir: str | None = None) -> str:
        """Save benchmark result to JSON file. Returns the file path."""
        out_dir = Path(output_dir or OUTPUTS_DIR)
        out_dir.mkdir(parents=True, exist_ok=True)

        filename = f"{result.benchmark_type.value}_{int(result.start_time or time.time())}.json"
        filepath = out_dir / filename

        with open(filepath, "w") as f:
            json.dump(result.to_dict(), f, indent=2)

        return str(filepath)


# Global benchmark runner
runner = BenchmarkRunner()
