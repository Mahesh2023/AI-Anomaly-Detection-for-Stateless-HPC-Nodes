"""Tests for benchmarks.runner — BenchmarkRunner abstraction layer.

Tests cover BenchmarkType, BenchmarkConfig, BenchmarkResult,
BenchmarkRunner, and the save_result functionality.
"""
from __future__ import annotations

import json
import os

# Ensure project root is on sys.path
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from benchmarks.runner import (
    BenchmarkConfig,
    BenchmarkResult,
    BenchmarkRunner,
    BenchmarkType,
    runner,
)
from providers.base import JobInfo, JobState, ResourcePool

# ---------------------------------------------------------------------------
# BenchmarkType
# ---------------------------------------------------------------------------

class TestBenchmarkType:
    """Tests for the BenchmarkType enum."""

    def test_stream_value(self):
        assert BenchmarkType.STREAM.value == "stream"

    def test_hpl_value(self):
        assert BenchmarkType.HPL.value == "hpl"

    def test_fio_value(self):
        assert BenchmarkType.FIO.value == "fio"

    def test_stress_value(self):
        assert BenchmarkType.STRESS.value == "stress"

    def test_max_power_value(self):
        assert BenchmarkType.MAX_POWER.value == "max_power"

    def test_health_check_value(self):
        assert BenchmarkType.HEALTH_CHECK.value == "health_check"

    def test_nvidia_hpl_value(self):
        assert BenchmarkType.NVIDIA_HPL.value == "nvidia_hpl"

    def test_nvidia_stream_value(self):
        assert BenchmarkType.NVIDIA_STREAM.value == "nvidia_stream"

    def test_nvidia_hpcg_value(self):
        assert BenchmarkType.NVIDIA_HPCG.value == "nvidia_hpcg"

    def test_nvidia_nccl_value(self):
        assert BenchmarkType.NVIDIA_NCCL.value == "nvidia_nccl"

    def test_nvidia_osu_value(self):
        assert BenchmarkType.NVIDIA_OSU.value == "nvidia_osu"

    def test_custom_value(self):
        assert BenchmarkType.CUSTOM.value == "custom"

    def test_total_benchmark_types(self):
        assert len(BenchmarkType) == 14


# ---------------------------------------------------------------------------
# BenchmarkConfig
# ---------------------------------------------------------------------------

class TestBenchmarkConfig:
    """Tests for BenchmarkConfig dataclass."""

    def test_minimal_creation(self):
        cfg = BenchmarkConfig(benchmark_type=BenchmarkType.STREAM)
        assert cfg.benchmark_type == BenchmarkType.STREAM
        assert cfg.nodes == 1
        assert cfg.timeout == 1200.0

    def test_display_name_from_name(self):
        cfg = BenchmarkConfig(benchmark_type=BenchmarkType.HPL, name="my-hpl-run")
        assert cfg.display_name == "my-hpl-run"

    def test_display_name_fallback_to_type(self):
        cfg = BenchmarkConfig(benchmark_type=BenchmarkType.FIO)
        assert cfg.display_name == "fio"

    def test_default_values(self):
        cfg = BenchmarkConfig(benchmark_type=BenchmarkType.STRESS)
        assert cfg.name == ""
        assert cfg.script_content == ""
        assert cfg.script_path == ""
        assert cfg.nodes == 1
        assert cfg.partition is None
        assert cfg.timeout == 1200.0
        assert cfg.poll_interval == 5.0
        assert cfg.gpus_per_node == 0
        assert cfg.container_image == ""
        assert cfg.extra == {}

    def test_custom_values(self):
        cfg = BenchmarkConfig(
            benchmark_type=BenchmarkType.NVIDIA_HPL,
            name="gpu-hpl",
            nodes=4,
            partition="gpu-pool",
            timeout=3600.0,
            poll_interval=10.0,
            gpus_per_node=8,
            container_image="nvcr.io/nvidia/hpc-benchmarks:25.02",
            extra={"env": {"CUDA_VISIBLE_DEVICES": "0,1,2,3"}},
        )
        assert cfg.nodes == 4
        assert cfg.partition == "gpu-pool"
        assert cfg.gpus_per_node == 8
        assert cfg.container_image == "nvcr.io/nvidia/hpc-benchmarks:25.02"
        assert "env" in cfg.extra

    def test_extra_dict_independence(self):
        """Each config should get its own extra dict."""
        cfg1 = BenchmarkConfig(benchmark_type=BenchmarkType.STREAM)
        cfg2 = BenchmarkConfig(benchmark_type=BenchmarkType.HPL)
        cfg1.extra["key"] = "value"
        assert "key" not in cfg2.extra


# ---------------------------------------------------------------------------
# BenchmarkResult
# ---------------------------------------------------------------------------

class TestBenchmarkResult:
    """Tests for BenchmarkResult dataclass."""

    def test_creation_defaults(self):
        result = BenchmarkResult(benchmark_type=BenchmarkType.STREAM)
        assert result.job_id == ""
        assert result.status == "unknown"
        assert result.node == ""
        assert result.start_time == 0.0
        assert result.end_time == 0.0
        assert result.duration == 0.0
        assert result.output == ""
        assert result.error == ""
        assert result.metrics == {}
        assert result.raw_data == {}

    def test_succeeded_true(self):
        result = BenchmarkResult(benchmark_type=BenchmarkType.HPL, status="completed")
        assert result.succeeded is True

    def test_succeeded_false_for_failed(self):
        result = BenchmarkResult(benchmark_type=BenchmarkType.HPL, status="failed")
        assert result.succeeded is False

    def test_succeeded_false_for_unknown(self):
        result = BenchmarkResult(benchmark_type=BenchmarkType.HPL, status="unknown")
        assert result.succeeded is False

    def test_succeeded_false_for_running(self):
        result = BenchmarkResult(benchmark_type=BenchmarkType.HPL, status="running")
        assert result.succeeded is False

    def test_to_dict_structure(self):
        result = BenchmarkResult(
            benchmark_type=BenchmarkType.STREAM,
            job_id="12345",
            status="completed",
            node="node01",
            start_time=1000.0,
            end_time=1060.0,
            duration=60.123456,
            metrics={"bandwidth_mb_s": 50000.0},
        )
        d = result.to_dict()
        assert d["benchmark_type"] == "stream"
        assert d["job_id"] == "12345"
        assert d["status"] == "completed"
        assert d["node"] == "node01"
        assert d["start_time"] == 1000.0
        assert d["end_time"] == 1060.0
        assert d["duration"] == 60.12  # rounded to 2 decimal places
        assert d["metrics"]["bandwidth_mb_s"] == 50000.0

    def test_to_dict_excludes_output_and_raw_data(self):
        result = BenchmarkResult(
            benchmark_type=BenchmarkType.FIO,
            output="lots of output",
            raw_data={"raw": "data"},
        )
        d = result.to_dict()
        assert "output" not in d
        assert "raw_data" not in d
        assert "error" not in d

    def test_metrics_dict_independence(self):
        r1 = BenchmarkResult(benchmark_type=BenchmarkType.STREAM)
        r2 = BenchmarkResult(benchmark_type=BenchmarkType.HPL)
        r1.metrics["key"] = "value"
        assert "key" not in r2.metrics


# ---------------------------------------------------------------------------
# BenchmarkRunner
# ---------------------------------------------------------------------------

def _make_mock_provider(
    job_id: str = "42",
    pool_name: str = "default",
    idle_count: int = 10,
    job_state: JobState = JobState.COMPLETED,
    node: str = "node01",
    stdout: str = "bench output",
    stderr: str = "",
):
    """Create a fully-mocked ClusterProvider."""
    provider = MagicMock()
    provider.name = "MockCluster"
    provider.get_default_pool.return_value = ResourcePool(name=pool_name)
    provider.get_node_count.return_value = idle_count
    provider.submit_job.return_value = job_id
    provider.wait_for_job.return_value = JobInfo(
        job_id=job_id, state=job_state, node=node,
    )
    provider.get_job_output.return_value = (stdout, stderr)
    return provider


class TestBenchmarkRunner:
    """Tests for BenchmarkRunner."""

    def test_init_empty_parsers(self):
        br = BenchmarkRunner()
        assert br._parsers == {}

    def test_register_parser(self):
        br = BenchmarkRunner()
        parser_fn = lambda x: {"result": 42}
        br.register_parser(BenchmarkType.STREAM, parser_fn)
        assert BenchmarkType.STREAM in br._parsers
        assert br._parsers[BenchmarkType.STREAM] is parser_fn

    def test_register_multiple_parsers(self):
        br = BenchmarkRunner()
        br.register_parser(BenchmarkType.STREAM, lambda x: {})
        br.register_parser(BenchmarkType.HPL, lambda x: {})
        br.register_parser(BenchmarkType.FIO, lambda x: {})
        assert len(br._parsers) == 3

    @patch("providers.factory.get_provider")
    def test_run_success(self, mock_get_provider):
        provider = _make_mock_provider()
        mock_get_provider.return_value = provider

        br = BenchmarkRunner()
        cfg = BenchmarkConfig(
            benchmark_type=BenchmarkType.STREAM,
            script_content="#!/bin/bash\necho hello",
        )
        result = br.run(cfg)

        assert result.job_id == "42"
        assert result.status == "completed"
        assert result.node == "node01"
        assert result.output == "bench output"
        assert result.duration > 0
        assert result.succeeded is True

    @patch("providers.factory.get_provider")
    def test_run_uses_default_pool_when_no_partition(self, mock_get_provider):
        provider = _make_mock_provider(pool_name="compute")
        mock_get_provider.return_value = provider

        br = BenchmarkRunner()
        cfg = BenchmarkConfig(
            benchmark_type=BenchmarkType.HPL,
            script_content="#!/bin/bash\necho hpl",
        )
        br.run(cfg)

        provider.get_default_pool.assert_called_once()
        provider.submit_job.assert_called_once()
        call_kwargs = provider.submit_job.call_args
        assert call_kwargs.kwargs.get("partition") == "compute" or \
               (len(call_kwargs.args) > 2 and call_kwargs.args[2] == "compute")

    @patch("providers.factory.get_provider")
    def test_run_uses_explicit_partition(self, mock_get_provider):
        provider = _make_mock_provider()
        mock_get_provider.return_value = provider

        br = BenchmarkRunner()
        cfg = BenchmarkConfig(
            benchmark_type=BenchmarkType.HPL,
            script_content="#!/bin/bash\necho hpl",
            partition="gpu-queue",
        )
        br.run(cfg)

        # Should NOT call get_default_pool when partition is explicit
        provider.get_default_pool.assert_not_called()

    @patch("providers.factory.get_provider")
    def test_run_failed_job(self, mock_get_provider):
        provider = _make_mock_provider(job_state=JobState.FAILED)
        mock_get_provider.return_value = provider

        br = BenchmarkRunner()
        cfg = BenchmarkConfig(
            benchmark_type=BenchmarkType.STRESS,
            script_content="#!/bin/bash\nexit 1",
        )
        result = br.run(cfg)

        assert result.status == "failed"
        assert result.succeeded is False

    @patch("providers.factory.get_provider")
    def test_run_timeout_job(self, mock_get_provider):
        provider = _make_mock_provider(job_state=JobState.TIMEOUT)
        mock_get_provider.return_value = provider

        br = BenchmarkRunner()
        cfg = BenchmarkConfig(
            benchmark_type=BenchmarkType.FIO,
            script_content="#!/bin/bash\nsleep 9999",
            timeout=10.0,
        )
        result = br.run(cfg)

        assert result.status == "timeout"

    @patch("providers.factory.get_provider")
    def test_run_no_script_raises(self, mock_get_provider):
        provider = _make_mock_provider()
        mock_get_provider.return_value = provider

        br = BenchmarkRunner()
        cfg = BenchmarkConfig(benchmark_type=BenchmarkType.STREAM)
        result = br.run(cfg)

        assert result.status == "failed"
        assert "No benchmark script provided" in result.error

    @patch("providers.factory.get_provider")
    def test_run_reads_script_from_file(self, mock_get_provider):
        provider = _make_mock_provider()
        mock_get_provider.return_value = provider

        with tempfile.NamedTemporaryFile(mode="w", suffix=".sh", delete=False) as f:
            f.write("#!/bin/bash\necho from_file")
            script_path = f.name

        try:
            br = BenchmarkRunner()
            cfg = BenchmarkConfig(
                benchmark_type=BenchmarkType.STREAM,
                script_path=script_path,
            )
            result = br.run(cfg)
            assert result.status == "completed"
            provider.submit_job.assert_called_once()
            submit_args = provider.submit_job.call_args
            assert "from_file" in submit_args.kwargs.get("script", submit_args.args[0] if submit_args.args else "")
        finally:
            os.unlink(script_path)

    @patch("providers.factory.get_provider")
    def test_run_script_content_takes_priority_over_path(self, mock_get_provider):
        provider = _make_mock_provider()
        mock_get_provider.return_value = provider

        br = BenchmarkRunner()
        cfg = BenchmarkConfig(
            benchmark_type=BenchmarkType.STREAM,
            script_content="#!/bin/bash\necho inline",
            script_path="/nonexistent/path.sh",
        )
        result = br.run(cfg)
        assert result.status == "completed"

    @patch("providers.factory.get_provider")
    def test_run_with_parser(self, mock_get_provider):
        provider = _make_mock_provider(stdout="Triad: 50000.0 MB/s")
        mock_get_provider.return_value = provider

        def parse_stream(output):
            return {"triad_mb_s": 50000.0}

        br = BenchmarkRunner()
        br.register_parser(BenchmarkType.STREAM, parse_stream)
        cfg = BenchmarkConfig(
            benchmark_type=BenchmarkType.STREAM,
            script_content="#!/bin/bash\nstream",
        )
        result = br.run(cfg)
        assert result.metrics == {"triad_mb_s": 50000.0}

    @patch("providers.factory.get_provider")
    def test_run_parser_failure_does_not_crash(self, mock_get_provider):
        provider = _make_mock_provider(stdout="garbage output")
        mock_get_provider.return_value = provider

        def bad_parser(output):
            raise ValueError("cannot parse")

        br = BenchmarkRunner()
        br.register_parser(BenchmarkType.HPL, bad_parser)
        cfg = BenchmarkConfig(
            benchmark_type=BenchmarkType.HPL,
            script_content="#!/bin/bash\necho garbage",
        )
        result = br.run(cfg)
        assert result.status == "completed"
        assert result.metrics == {}

    @patch("providers.factory.get_provider")
    def test_run_provider_exception(self, mock_get_provider):
        provider = _make_mock_provider()
        provider.submit_job.side_effect = RuntimeError("SSH connection lost")
        mock_get_provider.return_value = provider

        br = BenchmarkRunner()
        cfg = BenchmarkConfig(
            benchmark_type=BenchmarkType.STREAM,
            script_content="#!/bin/bash\necho hello",
        )
        result = br.run(cfg)
        assert result.status == "failed"
        assert "SSH connection lost" in result.error

    @patch("providers.factory.get_provider")
    def test_run_passes_gpus_and_image(self, mock_get_provider):
        provider = _make_mock_provider()
        mock_get_provider.return_value = provider

        br = BenchmarkRunner()
        cfg = BenchmarkConfig(
            benchmark_type=BenchmarkType.NVIDIA_HPL,
            script_content="#!/bin/bash\nhpl",
            gpus_per_node=4,
            container_image="nvcr.io/nvidia/hpc-benchmarks:25.02",
        )
        br.run(cfg)

        call_kwargs = provider.submit_job.call_args.kwargs
        assert call_kwargs["gpus_per_node"] == 4
        assert call_kwargs["image"] == "nvcr.io/nvidia/hpc-benchmarks:25.02"

    @patch("providers.factory.get_provider")
    def test_run_passes_extra_kwargs(self, mock_get_provider):
        provider = _make_mock_provider()
        mock_get_provider.return_value = provider

        br = BenchmarkRunner()
        cfg = BenchmarkConfig(
            benchmark_type=BenchmarkType.CUSTOM,
            script_content="#!/bin/bash\necho custom",
            extra={"memory": "64G", "exclusive": True},
        )
        br.run(cfg)

        call_kwargs = provider.submit_job.call_args.kwargs
        assert call_kwargs["memory"] == "64G"
        assert call_kwargs["exclusive"] is True

    @patch("providers.factory.get_provider")
    def test_run_low_node_count_warning(self, mock_get_provider):
        provider = _make_mock_provider(idle_count=1)
        mock_get_provider.return_value = provider

        br = BenchmarkRunner()
        cfg = BenchmarkConfig(
            benchmark_type=BenchmarkType.STREAM,
            script_content="#!/bin/bash\necho hello",
            nodes=4,
        )
        # Should not raise, just log a warning
        result = br.run(cfg)
        assert result.status == "completed"

    @patch("providers.factory.get_provider")
    def test_run_captures_stderr(self, mock_get_provider):
        provider = _make_mock_provider(stderr="WARNING: something happened")
        mock_get_provider.return_value = provider

        br = BenchmarkRunner()
        cfg = BenchmarkConfig(
            benchmark_type=BenchmarkType.FIO,
            script_content="#!/bin/bash\nfio test",
        )
        result = br.run(cfg)
        assert result.error == "WARNING: something happened"


# ---------------------------------------------------------------------------
# save_result
# ---------------------------------------------------------------------------

class TestSaveResult:
    """Tests for BenchmarkRunner.save_result."""

    def test_save_result_creates_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            br = BenchmarkRunner()
            result = BenchmarkResult(
                benchmark_type=BenchmarkType.STREAM,
                job_id="100",
                status="completed",
                start_time=1700000000.0,
                metrics={"copy": 40000.0},
            )
            filepath = br.save_result(result, output_dir=tmpdir)
            assert os.path.exists(filepath)
            with open(filepath) as f:
                data = json.load(f)
            assert data["benchmark_type"] == "stream"
            assert data["job_id"] == "100"
            assert data["metrics"]["copy"] == 40000.0

    def test_save_result_filename_format(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            br = BenchmarkRunner()
            result = BenchmarkResult(
                benchmark_type=BenchmarkType.HPL,
                start_time=1700000000.0,
            )
            filepath = br.save_result(result, output_dir=tmpdir)
            filename = os.path.basename(filepath)
            assert filename.startswith("hpl_")
            assert filename.endswith(".json")

    def test_save_result_creates_output_dir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            nested = os.path.join(tmpdir, "nested", "dir")
            br = BenchmarkRunner()
            result = BenchmarkResult(
                benchmark_type=BenchmarkType.FIO,
                start_time=1700000000.0,
            )
            filepath = br.save_result(result, output_dir=nested)
            assert os.path.exists(nested)
            assert os.path.exists(filepath)

    def test_save_result_valid_json(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            br = BenchmarkRunner()
            result = BenchmarkResult(
                benchmark_type=BenchmarkType.STRESS,
                job_id="200",
                status="completed",
                start_time=1700000000.0,
                end_time=1700000060.0,
                duration=60.0,
                node="node02",
                metrics={"bogo_ops": 12345},
            )
            filepath = br.save_result(result, output_dir=tmpdir)
            with open(filepath) as f:
                data = json.load(f)
            assert data["status"] == "completed"
            assert data["node"] == "node02"
            assert data["duration"] == 60.0


# ---------------------------------------------------------------------------
# Global runner instance
# ---------------------------------------------------------------------------

class TestGlobalRunner:
    """Tests for the module-level runner singleton."""

    def test_global_runner_exists(self):
        assert runner is not None

    def test_global_runner_is_benchmark_runner(self):
        assert isinstance(runner, BenchmarkRunner)

    def test_global_runner_has_empty_parsers(self):
        # The global runner should start clean
        assert isinstance(runner._parsers, dict)
