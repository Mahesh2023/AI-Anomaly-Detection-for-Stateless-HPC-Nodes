"""Tests for benchmarks.k8s_templates — Kubernetes Job template generation.

Tests cover stream_job_spec, stress_job_spec, fio_job_spec,
gpu_benchmark_job_spec, and _base_job_spec.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from benchmarks.k8s_templates import (
    _base_job_spec,
    fio_job_spec,
    gpu_benchmark_job_spec,
    stream_job_spec,
    stress_job_spec,
)

# ---------------------------------------------------------------------------
# _base_job_spec
# ---------------------------------------------------------------------------

class TestBaseJobSpec:
    """Tests for the _base_job_spec helper."""

    def test_returns_dict(self):
        spec = _base_job_spec(name="test", namespace="default")
        assert isinstance(spec, dict)

    def test_api_version(self):
        spec = _base_job_spec(name="test", namespace="default")
        assert spec["apiVersion"] == "batch/v1"

    def test_kind(self):
        spec = _base_job_spec(name="test", namespace="default")
        assert spec["kind"] == "Job"

    def test_metadata_name(self):
        spec = _base_job_spec(name="my-job", namespace="hpc")
        assert spec["metadata"]["name"] == "my-job"

    def test_metadata_namespace(self):
        spec = _base_job_spec(name="my-job", namespace="hpc")
        assert spec["metadata"]["namespace"] == "hpc"

    def test_labels(self):
        spec = _base_job_spec(name="bench-1", namespace="default")
        labels = spec["metadata"]["labels"]
        assert labels["app"] == "hpc-dashboard"
        assert labels["benchmark"] == "bench-1"

    def test_parallelism(self):
        spec = _base_job_spec(name="t", namespace="d", parallelism=4)
        assert spec["spec"]["parallelism"] == 4
        assert spec["spec"]["completions"] == 4

    def test_default_parallelism_is_one(self):
        spec = _base_job_spec(name="t", namespace="d")
        assert spec["spec"]["parallelism"] == 1

    def test_backoff_limit_zero(self):
        spec = _base_job_spec(name="t", namespace="d")
        assert spec["spec"]["backoffLimit"] == 0

    def test_restart_policy_never(self):
        spec = _base_job_spec(name="t", namespace="d")
        assert spec["spec"]["template"]["spec"]["restartPolicy"] == "Never"

    def test_container_image(self):
        spec = _base_job_spec(name="t", namespace="d", image="centos:8")
        container = spec["spec"]["template"]["spec"]["containers"][0]
        assert container["image"] == "centos:8"

    def test_container_name(self):
        spec = _base_job_spec(name="t", namespace="d")
        container = spec["spec"]["template"]["spec"]["containers"][0]
        assert container["name"] == "benchmark"


# ---------------------------------------------------------------------------
# stream_job_spec
# ---------------------------------------------------------------------------

class TestStreamJobSpec:
    """Tests for stream_job_spec."""

    def test_returns_valid_json(self):
        result = stream_job_spec()
        data = json.loads(result)
        assert isinstance(data, dict)

    def test_default_name(self):
        data = json.loads(stream_job_spec())
        assert data["metadata"]["name"] == "hpc-stream"

    def test_custom_name(self):
        data = json.loads(stream_job_spec(name="my-stream"))
        assert data["metadata"]["name"] == "my-stream"

    def test_custom_namespace(self):
        data = json.loads(stream_job_spec(namespace="hpc"))
        assert data["metadata"]["namespace"] == "hpc"

    def test_parallelism_matches_nodes(self):
        data = json.loads(stream_job_spec(nodes=3))
        assert data["spec"]["parallelism"] == 3

    def test_memory_limit_in_resources(self):
        data = json.loads(stream_job_spec(memory_limit="16Gi"))
        container = data["spec"]["template"]["spec"]["containers"][0]
        assert container["resources"]["limits"]["memory"] == "16Gi"
        assert container["resources"]["requests"]["memory"] == "16Gi"

    def test_command_is_bash(self):
        data = json.loads(stream_job_spec())
        container = data["spec"]["template"]["spec"]["containers"][0]
        assert container["command"][0] == "/bin/bash"
        assert container["command"][1] == "-c"

    def test_stream_script_contains_gcc(self):
        data = json.loads(stream_job_spec())
        container = data["spec"]["template"]["spec"]["containers"][0]
        script = container["command"][2]
        assert "gcc" in script
        assert "stream.c" in script


# ---------------------------------------------------------------------------
# stress_job_spec
# ---------------------------------------------------------------------------

class TestStressJobSpec:
    """Tests for stress_job_spec."""

    def test_returns_valid_json(self):
        data = json.loads(stress_job_spec())
        assert isinstance(data, dict)

    def test_default_name(self):
        data = json.loads(stress_job_spec())
        assert data["metadata"]["name"] == "hpc-stress"

    def test_script_contains_stress_ng(self):
        data = json.loads(stress_job_spec())
        cmd = data["spec"]["template"]["spec"]["containers"][0]["command"][2]
        assert "stress-ng" in cmd

    def test_custom_duration(self):
        data = json.loads(stress_job_spec(duration=120))
        cmd = data["spec"]["template"]["spec"]["containers"][0]["command"][2]
        assert "120s" in cmd

    def test_custom_cpu_workers(self):
        data = json.loads(stress_job_spec(cpu_workers=8))
        cmd = data["spec"]["template"]["spec"]["containers"][0]["command"][2]
        assert "CPU_WORKERS=8" in cmd

    def test_default_cpu_workers_uses_nproc(self):
        data = json.loads(stress_job_spec(cpu_workers=0))
        cmd = data["spec"]["template"]["spec"]["containers"][0]["command"][2]
        assert "$(nproc)" in cmd


# ---------------------------------------------------------------------------
# fio_job_spec
# ---------------------------------------------------------------------------

class TestFioJobSpec:
    """Tests for fio_job_spec."""

    def test_returns_valid_json(self):
        data = json.loads(fio_job_spec())
        assert isinstance(data, dict)

    def test_default_name(self):
        data = json.loads(fio_job_spec())
        assert data["metadata"]["name"] == "hpc-fio"

    def test_custom_test_size(self):
        data = json.loads(fio_job_spec(test_size="2G"))
        cmd = data["spec"]["template"]["spec"]["containers"][0]["command"][2]
        assert "--size=2G" in cmd

    def test_default_test_size(self):
        data = json.loads(fio_job_spec())
        cmd = data["spec"]["template"]["spec"]["containers"][0]["command"][2]
        assert "--size=1G" in cmd

    def test_contains_sequential_read(self):
        data = json.loads(fio_job_spec())
        cmd = data["spec"]["template"]["spec"]["containers"][0]["command"][2]
        assert "Sequential Read" in cmd

    def test_contains_sequential_write(self):
        data = json.loads(fio_job_spec())
        cmd = data["spec"]["template"]["spec"]["containers"][0]["command"][2]
        assert "Sequential Write" in cmd

    def test_contains_random_read(self):
        data = json.loads(fio_job_spec())
        cmd = data["spec"]["template"]["spec"]["containers"][0]["command"][2]
        assert "Random Read" in cmd


# ---------------------------------------------------------------------------
# gpu_benchmark_job_spec
# ---------------------------------------------------------------------------

class TestGpuBenchmarkJobSpec:
    """Tests for gpu_benchmark_job_spec."""

    def test_returns_valid_json(self):
        data = json.loads(gpu_benchmark_job_spec())
        assert isinstance(data, dict)

    def test_default_name(self):
        data = json.loads(gpu_benchmark_job_spec())
        assert data["metadata"]["name"] == "hpc-gpu-bench"

    def test_gpu_resource_limit(self):
        data = json.loads(gpu_benchmark_job_spec(gpus_per_node=4))
        container = data["spec"]["template"]["spec"]["containers"][0]
        assert container["resources"]["limits"]["nvidia.com/gpu"] == "4"

    def test_default_gpu_count(self):
        data = json.loads(gpu_benchmark_job_spec())
        container = data["spec"]["template"]["spec"]["containers"][0]
        assert container["resources"]["limits"]["nvidia.com/gpu"] == "1"

    def test_custom_image(self):
        data = json.loads(gpu_benchmark_job_spec(image="custom:latest"))
        container = data["spec"]["template"]["spec"]["containers"][0]
        assert container["image"] == "custom:latest"

    def test_default_nvidia_image(self):
        data = json.loads(gpu_benchmark_job_spec())
        container = data["spec"]["template"]["spec"]["containers"][0]
        assert "nvidia" in container["image"]

    def test_custom_benchmark_cmd(self):
        data = json.loads(gpu_benchmark_job_spec(benchmark_cmd="run_hpl.sh"))
        container = data["spec"]["template"]["spec"]["containers"][0]
        assert container["command"][2] == "run_hpl.sh"

    def test_no_benchmark_cmd_keeps_default(self):
        data = json.loads(gpu_benchmark_job_spec(benchmark_cmd=""))
        container = data["spec"]["template"]["spec"]["containers"][0]
        # Should keep the default command from _base_job_spec
        assert "No command specified" in container["command"][2]
