"""Kubernetes Job templates for HPC benchmarks.

Generates K8s Job YAML specs for common benchmarks.
"""
from __future__ import annotations

import json
from typing import Any


def stream_job_spec(
    name: str = "hpc-stream",
    namespace: str = "default",
    nodes: int = 1,
    image: str = "ubuntu:22.04",
    memory_limit: str = "8Gi",
) -> str:
    """Generate a K8s Job YAML for STREAM benchmark."""
    spec = _base_job_spec(
        name=name,
        namespace=namespace,
        parallelism=nodes,
        image=image,
    )

    container = spec["spec"]["template"]["spec"]["containers"][0]
    container["command"] = ["/bin/bash", "-c", _STREAM_SCRIPT]
    container["resources"] = {
        "requests": {"memory": memory_limit},
        "limits": {"memory": memory_limit},
    }

    return json.dumps(spec, indent=2)


def stress_job_spec(
    name: str = "hpc-stress",
    namespace: str = "default",
    nodes: int = 1,
    image: str = "ubuntu:22.04",
    duration: int = 60,
    cpu_workers: int = 0,
    memory_workers: int = 0,
) -> str:
    """Generate a K8s Job for stress testing."""
    script = f"""
apt-get update -qq && apt-get install -y -qq stress-ng >/dev/null 2>&1
CPU_WORKERS={cpu_workers or '$(nproc)'}
MEM_WORKERS={memory_workers or '$(nproc)'}
echo "Starting stress-ng: cpu=$CPU_WORKERS mem=$MEM_WORKERS duration={duration}s"
stress-ng --cpu $CPU_WORKERS --vm $MEM_WORKERS --vm-bytes 256M --timeout {duration}s --metrics-brief 2>&1
echo "Stress test completed"
"""
    spec = _base_job_spec(name=name, namespace=namespace, parallelism=nodes, image=image)
    spec["spec"]["template"]["spec"]["containers"][0]["command"] = ["/bin/bash", "-c", script]
    return json.dumps(spec, indent=2)


def fio_job_spec(
    name: str = "hpc-fio",
    namespace: str = "default",
    nodes: int = 1,
    image: str = "ubuntu:22.04",
    test_size: str = "1G",
) -> str:
    """Generate a K8s Job for FIO storage benchmark."""
    script = f"""
apt-get update -qq && apt-get install -y -qq fio >/dev/null 2>&1
echo "=== Sequential Read ==="
fio --name=seq-read --ioengine=libaio --rw=read --bs=1M --size={test_size} --numjobs=1 --direct=1 --output-format=json
echo "=== Sequential Write ==="
fio --name=seq-write --ioengine=libaio --rw=write --bs=1M --size={test_size} --numjobs=1 --direct=1 --output-format=json
echo "=== Random Read ==="
fio --name=rand-read --ioengine=libaio --rw=randread --bs=4K --size={test_size} --numjobs=4 --direct=1 --output-format=json
echo "FIO benchmark completed"
"""
    spec = _base_job_spec(name=name, namespace=namespace, parallelism=nodes, image=image)
    spec["spec"]["template"]["spec"]["containers"][0]["command"] = ["/bin/bash", "-c", script]
    return json.dumps(spec, indent=2)


def gpu_benchmark_job_spec(
    name: str = "hpc-gpu-bench",
    namespace: str = "default",
    nodes: int = 1,
    image: str = "nvcr.io/nvidia/hpc-benchmarks:25.02",
    gpus_per_node: int = 1,
    benchmark_cmd: str = "",
) -> str:
    """Generate a K8s Job for GPU benchmarks (HPL, NCCL, etc.)."""
    spec = _base_job_spec(name=name, namespace=namespace, parallelism=nodes, image=image)
    container = spec["spec"]["template"]["spec"]["containers"][0]

    if benchmark_cmd:
        container["command"] = ["/bin/bash", "-c", benchmark_cmd]

    container["resources"] = {
        "limits": {"nvidia.com/gpu": str(gpus_per_node)},
    }

    return json.dumps(spec, indent=2)


def _base_job_spec(
    name: str,
    namespace: str,
    parallelism: int = 1,
    image: str = "ubuntu:22.04",
) -> dict[str, Any]:
    """Base K8s Job spec template."""
    return {
        "apiVersion": "batch/v1",
        "kind": "Job",
        "metadata": {
            "name": name,
            "namespace": namespace,
            "labels": {
                "app": "hpc-dashboard",
                "benchmark": name,
            },
        },
        "spec": {
            "parallelism": parallelism,
            "completions": parallelism,
            "backoffLimit": 0,
            "template": {
                "spec": {
                    "restartPolicy": "Never",
                    "containers": [{
                        "name": "benchmark",
                        "image": image,
                        "command": ["/bin/bash", "-c", "echo 'No command specified'"],
                    }],
                },
            },
        },
    }


_STREAM_SCRIPT = """
set -e
apt-get update -qq && apt-get install -y -qq build-essential >/dev/null 2>&1

cat > /tmp/stream.c << 'STREAM_EOF'
#include <stdio.h>
#include <stdlib.h>
#include <float.h>
#include <limits.h>
#include <sys/time.h>

#ifndef STREAM_ARRAY_SIZE
#define STREAM_ARRAY_SIZE 10000000
#endif

#ifndef NTIMES
#define NTIMES 10
#endif

static double a[STREAM_ARRAY_SIZE], b[STREAM_ARRAY_SIZE], c[STREAM_ARRAY_SIZE];

double mysecond() {
    struct timeval tp;
    gettimeofday(&tp, NULL);
    return ((double)tp.tv_sec + (double)tp.tv_usec * 1.e-6);
}

int main() {
    double scalar = 3.0;
    double times[4][NTIMES];
    int j, k;

    for (j = 0; j < STREAM_ARRAY_SIZE; j++) {
        a[j] = 1.0; b[j] = 2.0; c[j] = 0.0;
    }

    for (k = 0; k < NTIMES; k++) {
        times[0][k] = mysecond();
        for (j = 0; j < STREAM_ARRAY_SIZE; j++) c[j] = a[j];
        times[0][k] = mysecond() - times[0][k];

        times[1][k] = mysecond();
        for (j = 0; j < STREAM_ARRAY_SIZE; j++) b[j] = scalar * c[j];
        times[1][k] = mysecond() - times[1][k];

        times[2][k] = mysecond();
        for (j = 0; j < STREAM_ARRAY_SIZE; j++) c[j] = a[j] + b[j];
        times[2][k] = mysecond() - times[2][k];

        times[3][k] = mysecond();
        for (j = 0; j < STREAM_ARRAY_SIZE; j++) a[j] = b[j] + scalar * c[j];
        times[3][k] = mysecond() - times[3][k];
    }

    char *label[] = {"Copy", "Scale", "Add", "Triad"};
    double bytes[] = {2*sizeof(double)*STREAM_ARRAY_SIZE, 2*sizeof(double)*STREAM_ARRAY_SIZE,
                      3*sizeof(double)*STREAM_ARRAY_SIZE, 3*sizeof(double)*STREAM_ARRAY_SIZE};

    for (j = 0; j < 4; j++) {
        double best = times[j][0];
        for (k = 1; k < NTIMES; k++) if (times[j][k] < best) best = times[j][k];
        printf("%-8s: %11.1f MB/s\\n", label[j], 1.0E-06 * bytes[j] / best);
    }
    return 0;
}
STREAM_EOF

gcc -O2 -o /tmp/stream /tmp/stream.c
echo "=== STREAM Benchmark ==="
/tmp/stream
echo "=== STREAM Complete ==="
"""
