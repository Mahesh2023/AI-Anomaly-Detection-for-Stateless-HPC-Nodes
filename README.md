# AI-Powered Anomaly Detection for Stateless HPC Nodes

> Real-time HPC cluster health monitoring, GPU/CPU/memory/network/storage
> benchmarking, and AI-driven anomaly detection — with containerised
> benchmark execution via **Apptainer/Singularity** and **Docker/Podman**
> on SLURM-managed GPU clusters.

---

## Table of Contents

1. [Overview](#overview)
2. [Key Features](#key-features)
3. [Architecture](#architecture)
4. [Prerequisites](#prerequisites)
5. [Quick Start](#quick-start)
6. [Configuration](#configuration)
7. [Containerised Benchmarks](#containerised-benchmarks)
8. [NVIDIA NGC Benchmarks (Apptainer + SLURM)](#nvidia-ngc-benchmarks-apptainer--slurm)
9. [Dashboard Tabs](#dashboard-tabs)
10. [REST API](#rest-api)
11. [AI Analysis (TinyLlama)](#ai-analysis-tinyllama)
12. [Telemetry Framework (MARCE / NERSC)](#telemetry-framework-marce--nersc)
13. [Provider Abstraction Layer](#provider-abstraction-layer)
14. [Cloud-Native Utility Patterns](#cloud-native-utility-patterns)
15. [Pre-Install Checklist](#pre-install-checklist)
16. [Grafana + Prometheus Monitoring](#grafana--prometheus-monitoring)
17. [Deployment](#deployment)
18. [Testing](#testing)
19. [Project Structure](#project-structure)
20. [Changelog](#changelog)
21. [License](#license)

---

## Overview

This project provides a **single-pane-of-glass management console** for
HPC clusters built on NVIDIA Grace Hopper / Grace Blackwell GPU nodes
(e.g. the Dell Belton reference cluster).  It combines:

- **Real-time cluster monitoring** — node status, utilisation timelines,
  alerting, job history
- **Comprehensive benchmarking** — CPU stress, STREAM memory bandwidth,
  HPL LINPACK, FIO storage I/O, InfiniBand perftest, and the full NVIDIA
  HPC-Benchmarks suite (HPL, HPL-MxP, HPCG, NCCL, OSU MPI, STREAM)
- **Containerised execution** — benchmarks run inside NGC containers
  submitted to SLURM via **Apptainer/Singularity** (`apptainer exec --nv`)
  or **pyxis/enroot** (`--container-image`), with automatic runtime
  detection
- **AI-driven analysis** — a local **TinyLlama 1.1 B** LLM analyses
  health checks, benchmark results, and stress tests to predict failures
  and recommend optimisations
- **151-metric telemetry** — aligned with the NERSC SOW, collecting from
  iDRAC/Redfish, DCGM, InfiniBand SFM, Omnia, and PowerScale

The dashboard is a Python **Dash** application served on port 8050 with
a REST API, Prometheus metrics exporter, and systemd service files for
production deployment.

---

## Key Features

### Cluster Monitoring
| Feature | Description |
|---------|-------------|
| Cluster Overview | Real-time node status cards, health checks, CPU/memory utilisation timeline, event log |
| Alert System | Colour-coded alerts (Critical / Warning / Info) with sliding side panel, bell icon badge, acknowledge/clear |
| BMC/Firmware Inventory | iDRAC Redfish health collection, firmware version tracking across all nodes |
| Pre-Install Checklist | 30+ automated checks across 12 categories in two phases (BMC/head-node + compute nodes) |

### Benchmarking
| Benchmark | Method | Details |
|-----------|--------|---------|
| CPU Stress Test | SLURM `sbatch` | Per-node CPU, memory, disk stress via `stress-ng` |
| Max Power Stress | SLURM `sbatch` | Simultaneous CPU + Memory + Storage + Network + GPU stress with thermal monitoring |
| STREAM Memory | SLURM `sbatch` | CPU and GPU memory throughput (Copy, Scale, Add, Triad) |
| HPL LINPACK | SLURM `sbatch` | Dense linear algebra (GFlops/s), matrix auto-scaled to GPU memory |
| FIO Storage I/O | SLURM `sbatch` | Sequential/random read-write throughput, IOPS, latency |
| NVIDIA HPL | **NGC container via Apptainer/SLURM** | GPU-HPL from `nvcr.io/nvidia/hpc-benchmarks:25.02` |
| NVIDIA HPL-MxP | **NGC container via Apptainer/SLURM** | Mixed-precision HPL |
| NVIDIA HPCG | **NGC container via Apptainer/SLURM** | High Performance Conjugate Gradients |
| NVIDIA NCCL | **NGC container via Apptainer/SLURM** | Multi-GPU collective communication |
| NVIDIA OSU MPI | **NGC container via Apptainer/SLURM** | MPI latency and bandwidth |
| NVIDIA STREAM | **NGC container via Apptainer/SLURM** | GPU memory bandwidth from NGC container |
| InfiniBand perftest | SLURM `sbatch` | Pairwise IB bandwidth, fabric pre-flight validation |

### Node Operations
| Feature | Description |
|---------|-------------|
| Node Comparison | Side-by-side diff of two nodes (radar chart, field-by-field table) |
| Benchmark Comparison | Delta charts between any two runs to detect regressions |
| Performance Baselines | Configurable pass/fail thresholds per benchmark type and hardware |
| Job History Timeline | Interactive Plotly timeline of past jobs with click-to-inspect |

### AI Analysis
| Feature | Description |
|---------|-------------|
| TinyLlama 1.1 B | Local LLM for health predictions, benchmark analysis, anomaly detection |
| Rule-based analysis | Statistical outlier detection, threshold-based alerting |
| Per-tab AI panels | Integrated analysis on NVIDIA Benchmarks and Benchmarking tabs |

---

## Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│                     Browser (port 8050)                          │
│  ┌──────────┐ ┌────────┐ ┌────────┐ ┌──────┐ ┌──────────────┐  │
│  │ Overview  │ │ Stress │ │Bench-  │ │ NVIDIA│ │  Grafana /   │  │
│  │          │ │ Test   │ │marks   │ │ NGC  │ │  Telemetry   │  │
│  └──────────┘ └────────┘ └────────┘ └──────┘ └──────────────┘  │
└──────────────────────────┬───────────────────────────────────────┘
                           │ HTTP / WebSocket
┌──────────────────────────▼───────────────────────────────────────┐
│                    Dash Application (app.py)                      │
│  ┌─────────┐  ┌───────────┐  ┌──────────┐  ┌────────────────┐  │
│  │Callbacks │  │  Layouts   │  │  REST API │  │  Providers     │  │
│  │(17 mods) │  │ (18 mods)  │  │ (14 eps)  │  │ SLURM/K8s/    │  │
│  │          │  │            │  │           │  │ Standalone     │  │
│  └────┬─────┘  └───────────┘  └─────┬─────┘  └───────┬────────┘  │
│       │                              │                 │          │
│  ┌────▼─────────────────────────────▼─────────────────▼────────┐ │
│  │                    Data Layer                                │ │
│  │  health.py  cluster.py  loaders.py  parsers.py  cache.py    │ │
│  │  alerts.py  baselines.py  gpu_info.py  nvidia_history.py    │ │
│  └──────────────────────────┬──────────────────────────────────┘ │
│       │                      │                                    │
│  ┌────▼──────┐  ┌───────────▼──────────┐  ┌──────────────────┐  │
│  │ Predictor │  │  Benchmark Runners    │  │    Telemetry     │  │
│  │ TinyLlama │  │  _slurm.py (SSH/SCP)  │  │  151 metrics     │  │
│  │ health.py │  │  nvidia_common.py     │  │  6 collectors    │  │
│  │ stress.py │  │  (Apptainer detect)   │  │  DCGM, iDRAC,   │  │
│  │ bench.py  │  │  nvidia_hpl.py  ...   │  │  SFM, Omnia...   │  │
│  └───────────┘  └───────────┬──────────┘  └──────────────────┘  │
└──────────────────────────────┼────────────────────────────────────┘
                               │ SSH + sbatch
┌──────────────────────────────▼───────────────────────────────────┐
│                   SLURM Controller                               │
│  ┌──────────────────────────────────────────────────────────────┐│
│  │  sbatch nvidia_hpl.sbatch                                    ││
│  │    → srun -N2 --gres=gpu:4 --mpi=pmix \                     ││
│  │        apptainer exec --nv \                                 ││
│  │          nvcr.io/nvidia/hpc-benchmarks:25.02 \               ││
│  │          bash -lc './hpl.sh --dat HPL-B200-4GPUs.dat'        ││
│  └──────────────────────────────────────────────────────────────┘│
│  ┌──────────────────────────────────────────────────────────────┐│
│  │  Compute Nodes (GB200 / GH200)                               ││
│  │  ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌─────────┐           ││
│  │  │ node001 │ │ node002 │ │ node003 │ │  ...    │           ││
│  │  │ 4× GPU  │ │ 4× GPU  │ │ 4× GPU  │ │         │           ││
│  │  │ IB mlx5 │ │ IB mlx5 │ │ IB mlx5 │ │         │           ││
│  │  └─────────┘ └─────────┘ └─────────┘ └─────────┘           ││
│  └──────────────────────────────────────────────────────────────┘│
└──────────────────────────────────────────────────────────────────┘
```

---

## Prerequisites

| Requirement | Version | Notes |
|-------------|---------|-------|
| Python | 3.9+ (3.12 recommended) | Core runtime |
| RHEL/Rocky/Alma Linux | 9+ (or Ubuntu 22.04+) | Server OS |
| SLURM | 22+ | Job scheduler (`sinfo`, `sbatch`, `squeue`, `sacct`) |
| SSH | Any | Passwordless SSH to SLURM controller |
| Apptainer | 1.0+ (or Singularity 3.x) | Container runtime for NGC benchmarks |
| NVIDIA GPU Driver | 535+ | For GPU benchmarks |
| NVIDIA Container Toolkit | 1.14+ | GPU passthrough in containers |
| InfiniBand | Mellanox ConnectX-6/7 | For IB perftest (optional) |
| Grafana + Prometheus | 9+ / 2.x | Monitoring dashboards (optional) |
| Docker / Podman | 20.10+ | For standalone container benchmarks (optional) |

### Python Dependencies

```
dash >= 2.11.0
dash-bootstrap-components >= 1.4.0
plotly >= 5.15.0
pandas >= 2.0.0
ClusterShell
flask-compress            # HTTP compression (recommended)
python-dotenv             # .env file support (optional)
llama-cpp-python          # AI analysis (optional)
huggingface-hub           # Model download (optional)
prometheus-client         # Grafana metrics (optional)
```

---

## Quick Start

```bash
# 1. Clone
git clone <repo-url>
cd AI-Anomaly-Detection-for-Stateless-HPC-Nodes-

# 2. Install dependencies
pip install -r requirements.txt

# 3. (Optional) Install AI analysis support
pip install llama-cpp-python huggingface-hub

# 4. Configure
cp .env.example .env
# Edit .env — at minimum set:
#   HPC_SLURM_CONTROLLER=root@<your-controller>
#   HPC_CLUSTER_TYPE=slurm

# 5. Start the dashboard
python dashboard.py --port 8050

# 6. Open browser
#    http://<server-ip>:8050
```

---

## Configuration

All settings are driven by **environment variables** read from a `.env`
file (via `python-dotenv`) or the process environment.  See
[`.env.example`](.env.example) for the complete template.

### Core Settings

| Variable | Default | Description |
|----------|---------|-------------|
| `HPC_CLUSTER_TYPE` | `slurm` | Cluster back-end: `slurm`, `kubernetes`, or `standalone` |
| `HPC_SLURM_CONTROLLER` | `root@your-slurm-controller` | SSH target for SLURM head-node |
| `HPC_OMNIA_CORE` | `omnia_core` | Omnia core management node |
| `HPC_SLURM_REMOTE_DIR` | `/root/slurm_jobs` | Remote working directory on controller |
| `HPC_OUTPUTS_DIR` | `./outputs` | Local directory for benchmark result JSON |
| `HPC_IB_DEVICE` | `mlx5_0` | InfiniBand HCA device name |
| `HPC_SSH_TIMEOUT` | `60` | SSH command timeout (seconds) |

### NVIDIA Container Settings

| Variable | Default | Description |
|----------|---------|-------------|
| `HPC_NVIDIA_IMAGE` | `nvcr.io/nvidia/hpc-benchmarks:25.02` | NGC container image tag |
| `HPC_NVIDIA_SIF_IMAGE` | *(empty)* | Path to pre-pulled `.sif` image for Apptainer |
| `HPC_ROCE_IB_DEVICE` | `mlx5_1` | IB device for RoCE/RDMA in NGC benchmarks |
| `HPC_ROCE_GID_INDEX` | `1` | GID index for RoCE v2 transport |

### Credentials

| Variable | Default | Description |
|----------|---------|-------------|
| `IDRAC_USER` | `root` | iDRAC/BMC username |
| `IDRAC_PASS` | *(empty)* | iDRAC/BMC password (**required** for BMC operations) |
| `HPC_GRAFANA_ADMIN_PASS` | *(empty)* | Grafana admin password |
| `HPC_API_KEY` | *(empty)* | REST API key (empty = no auth) |

### Monitoring URLs

| Variable | Default | Description |
|----------|---------|-------------|
| `HPC_GRAFANA_URL` | `http://localhost:3000` | Grafana base URL |
| `HPC_PROMETHEUS_URL` | `http://localhost:9090` | Prometheus base URL |
| `HPC_EXPORTER_URL` | `http://localhost:9101` | HPC metrics exporter URL |

### SLURM Tuning

| Variable | Default | Description |
|----------|---------|-------------|
| `HPC_SLURM_POLL_INTERVAL` | `5` | Seconds between `squeue` polls |
| `HPC_SLURM_MAX_QUEUE_MIN` | `20` | Max minutes in PENDING before auto-cancel |
| `HPC_NODE_PREFIX` | `lmslurmnode` | Long prefix shortened in UI (e.g. `lmslurmnode003` → `n003`) |
| `HPC_CTRL_PREFIX` | `lmslurmcontroller` | Controller prefix (shortened to `ctrl`) |

### Kubernetes Settings

| Variable | Default | Description |
|----------|---------|-------------|
| `KUBECONFIG` | `~/.kube/config` | Path to kubeconfig |
| `HPC_K8S_NAMESPACE` | `default` | Default K8s namespace |
| `HPC_K8S_CONTEXT` | *(empty)* | K8s context (empty = current) |
| `HPC_K8S_JOB_IMAGE` | `ubuntu:22.04` | Default image for K8s benchmark jobs |

### Logging & Maintenance

| Variable | Default | Description |
|----------|---------|-------------|
| `HPC_LOG_LEVEL` | `INFO` | Python log level |
| `HPC_MAX_RESULTS` | `50` | Max result files per benchmark type |

---

## Containerised Benchmarks

The project uses **two containerisation strategies** depending on the
benchmark type and cluster configuration:

### 1. NVIDIA NGC Benchmarks via Apptainer/SLURM

The NVIDIA HPC-Benchmarks suite (HPL, HPL-MxP, HPCG, NCCL, OSU, STREAM)
runs inside the official **NGC container image**
(`nvcr.io/nvidia/hpc-benchmarks:25.02`) submitted as SLURM jobs.

**Container runtime auto-detection** (`benchmarks/nvidia_common.py`):

```
detect_container_runtime()
  1. Check for pyxis SLURM plugin  →  "enroot"
  2. Check for apptainer binary     →  "apptainer"
  3. Check for singularity binary   →  "singularity"
  4. Check for podman / docker      →  fallback
```

**Apptainer execution** (default on most HPC clusters):
```bash
# Generated sbatch script (simplified)
#!/bin/bash
#SBATCH --job-name=nvidia-hpl
#SBATCH -N 2
#SBATCH --ntasks-per-node=4
#SBATCH --gpus-per-node=4
#SBATCH --exclusive

# RoCE / RDMA environment
export UCX_NET_DEVICES="mlx5_1:1"
export UCX_TLS="rc_mlx5,dc_mlx5,ud_mlx5,sm,self,cuda_copy,cuda_ipc"
export NCCL_IB_HCA="mlx5_1"
export NVSHMEM_IB_DEVICES="mlx5_1"
# ... (full RoCE env block)

srun -N 2 --ntasks-per-node=4 --gres=gpu:4 --mpi=pmix \
    apptainer exec --nv \
    nvcr.io/nvidia/hpc-benchmarks:25.02 \
    bash -lc './hpl.sh --dat HPL-B200-4GPUs.dat'
```

**Pyxis/enroot execution** (alternative on clusters with the pyxis SLURM
plugin):
```bash
#SBATCH --container-image=nvcr.io/nvidia/hpc-benchmarks:25.02
srun -N 2 --ntasks-per-node=4 --gres=gpu:4 --mpi=pmix \
    --cpu-bind=none \
    --container-image=nvcr.io/nvidia/hpc-benchmarks:25.02 \
    bash -lc './hpl.sh --dat HPL-B200-4GPUs.dat'
```

**Workflow** (all NVIDIA benchmarks follow this pattern):

```
Dashboard UI  →  callbacks/nvidia_benchmarks.py
                     │
                     ▼
              benchmarks/nvidia_hpl.py  (or nvidia_hpcg, nvidia_nccl, ...)
                     │
                     ├─ detect_container_runtime()   # apptainer / enroot
                     ├─ detect_arch()                # aarch64 / x86_64
                     ├─ get_gpu_count_per_node()     # nvidia-smi -L | wc -l
                     ├─ build_roce_env()             # UCX + NCCL + NVSHMEM vars
                     ├─ build_sbatch_script()        # Generate .sbatch file
                     ├─ upload_sbatch_script()       # SCP to controller
                     ├─ submit_and_wait()            # sbatch + poll squeue
                     ├─ fetch_job_output()           # SCP stdout/stderr back
                     ├─ parse_hpl_output()           # Extract GFlops, residual, ...
                     └─ save_benchmark_json()        # Persist to outputs/
```

### 2. Docker/Podman Benchmarks (Standalone)

For standalone GPU benchmarking **outside SLURM** (e.g. single-node
validation), the `containers/` directory provides Docker-based HPL and
STREAM benchmarks:

```bash
# Build and run all containerised benchmarks
./run_containerized_benchmarks.sh all

# Or individually
./run_containerized_benchmarks.sh hpl
./run_containerized_benchmarks.sh stream

# ARM64 / aarch64 specific
./run_arm64_benchmarks.sh all
```

These use `docker-compose.yml` with NVIDIA Container Toolkit
(`runtime: nvidia`) and produce output compatible with the dashboard.

**Container directory structure:**
```
containers/
├── hpl/
│   ├── Dockerfile                    # CUDA 12.4 + HPL build
│   └── hpl_benchmark_container.sh    # Benchmark execution script
├── stream/
│   ├── Dockerfile                    # CUDA 12.4 + STREAM build
│   └── stream_benchmark_container.sh
└── README.md
```

---

## NVIDIA NGC Benchmarks (Apptainer + SLURM)

### Supported Benchmarks

| Benchmark | Module | Container Script | GPU Architecture |
|-----------|--------|-----------------|-----------------|
| HPL (GPU) | `benchmarks/nvidia_hpl.py` | `./hpl.sh` | GB200, GH200, H100, A100 |
| HPL (CPU) | `benchmarks/nvidia_hpl.py` | `./hpl-aarch64.sh` | Grace ARM CPU |
| HPL-MxP | `benchmarks/nvidia_hpl_mxp.py` | `./hpl-mxp.sh` | GB200, GH200 |
| HPCG | `benchmarks/nvidia_hpcg.py` | `./hpcg.sh` | All NVIDIA GPUs |
| NCCL | `benchmarks/nvidia_nccl.py` | NCCL tests | Multi-GPU/Multi-node |
| OSU MPI | `benchmarks/nvidia_osu.py` | OSU micro-benchmarks | Multi-node |
| STREAM | `benchmarks/nvidia_stream.py` | `./stream.sh` | All NVIDIA GPUs |

### Auto-Detection

All parameters are auto-detected from the cluster when not specified:

- **Container runtime**: `apptainer` / `singularity` / `enroot` (probed via SSH)
- **CPU architecture**: `aarch64` / `x86_64` (via `uname -m`)
- **GPUs per node**: counted via `nvidia-smi -L`
- **Idle nodes**: queried from `sinfo`
- **SLURM partition**: first available partition
- **Problem size (HPL)**: auto-scaled to 80% of aggregate GPU memory

### RoCE / RDMA Environment

For clusters with RDMA over Converged Ethernet (e.g. Mellanox ConnectX-7),
the benchmark scripts automatically inject UCX, NCCL, and NVSHMEM
environment variables:

```python
build_roce_env(ib_device="mlx5_1", gid_index=1, gpu_devices="0,1,2,3")
```

This configures:
- UCX transport layers (`rc_mlx5`, `dc_mlx5`, `cuda_copy`, `cuda_ipc`)
- NCCL IB HCA binding
- NVSHMEM IB device mapping
- CUDA visible devices

### Pre-Pulled SIF Images

For air-gapped clusters, pre-pull the NGC image as a `.sif` file:

```bash
apptainer pull hpc-benchmarks_25.02.sif \
    docker://nvcr.io/nvidia/hpc-benchmarks:25.02
```

Then set the environment variable:
```bash
HPC_NVIDIA_SIF_IMAGE=/shared/images/hpc-benchmarks_25.02.sif
```

---

## Dashboard Tabs

| Tab | Layout Module | Description |
|-----|--------------|-------------|
| **Overview** | `layouts/overview.py` | Cluster status cards, node health, utilisation timeline, event log |
| **Stress Testing** | `layouts/stress_test.py` | CPU stress test + max power stress test with thermal monitoring |
| **Hardware** | `layouts/hardware.py` | BMC/firmware inventory, node hardware details |
| **Benchmarks** | `layouts/benchmarks.py` | STREAM, HPL, FIO benchmarks; NVIDIA NGC suite (HPL, HPCG, NCCL, OSU) |
| **Pre-Install** | `layouts/pre_install.py` | Two-phase automated checklist (30+ checks, 12 categories) |
| **Grafana** | `layouts/grafana_dashboard.py` | Embedded Grafana monitoring dashboards |
| **Compare** | `layouts/compare.py` | Side-by-side benchmark run comparison with delta charts |
| **History** | `layouts/history.py` | Interactive job history timeline (Plotly) |
| **Telemetry** | `layouts/telemetry.py` | MARCE/NERSC 151-metric telemetry dashboard |
| **Setup** | `layouts/setup.py` | Interactive configuration wizard with env var reference |

### Lazy Tab Loading

Tabs are **lazy-loaded** for fast initial page render.  Only the Overview
tab is in the DOM on first load (~187 components).  Other tabs are
populated on first access via a server callback (5-9 ms per tab).
Subsequent tab switches are pure CSS display toggling with zero server
round-trips.

---

## REST API

All endpoints return JSON with CORS headers.  Optional API key
authentication via `HPC_API_KEY`.  All responses include `X-API-Version`
and `X-Request-Id` headers.

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/v1/health` | Service health (status, version, uptime, component checks) |
| `GET` | `/api/v1/metrics` | Prometheus-style metrics snapshot |
| `GET` | `/api/v1/cluster/status` | Full cluster status (job info + all nodes) |
| `GET` | `/api/v1/cluster/nodes` | Node list with status fields |
| `GET` | `/api/v1/cluster/nodes/<name>` | Detailed info for a specific node |
| `GET` | `/api/v1/cluster/jobs` | Historical job list |
| `GET` | `/api/v1/benchmarks/history` | Benchmark results grouped by type |
| `GET` | `/api/v1/benchmarks/compare` | Compare two runs (`?type=&run_a=&run_b=`) |
| `GET` | `/api/v1/alerts` | Current alerts with severity and timestamps |
| `GET` | `/api/v1/tasks` | Background task list with status |
| `GET` | `/api/v1/tasks/<id>` | Specific task status and result |
| `POST` | `/api/v1/tasks/<id>/cancel` | Cancel a running task |
| `GET` | `/api/v1/events` | Event bus history (`?topic=&limit=`) |
| `GET` | `/api/v1/openapi.json` | OpenAPI 3.0.3 specification |

### Authentication

When `HPC_API_KEY` is set:
- Header: `X-API-Key: <key>`
- Query: `?api_key=<key>`

### Examples

```bash
# Health check
curl http://localhost:8050/api/v1/health

# Cluster nodes
curl http://localhost:8050/api/v1/cluster/nodes

# Compare benchmark runs
curl "http://localhost:8050/api/v1/benchmarks/compare?type=stress&run_a=12345&run_b=67890"

# With API key
curl -H "X-API-Key: mykey" http://localhost:8050/api/v1/alerts
```

---

## AI Analysis (TinyLlama)

The `predictor/` package provides AI-powered analysis using a local
**TinyLlama 1.1 B** model (no cloud API calls, no data leaves the
cluster).

| Module | Function |
|--------|----------|
| `predictor/llm.py` | TinyLlama model loading (lazy, thread-safe singleton) |
| `predictor/health.py` | Health check analysis (rule-based + LLM) |
| `predictor/stress.py` | Stress test analysis |
| `predictor/benchmarks.py` | Benchmark performance analysis |
| `predictor/bmc.py` | BMC/iDRAC hardware analysis |
| `predictor/anomaly.py` | Anomaly injection for demo/simulation |
| `predictor/runner.py` | Orchestrator: `run_all_predictions()`, load/save |

The model is loaded lazily on first use (not at dashboard startup) to
avoid slowing page load.  All submodules are lazy-imported via
`__getattr__` to defer heavy dependencies.

### Install AI dependencies

```bash
pip install llama-cpp-python huggingface-hub
```

The TinyLlama GGUF model is auto-downloaded from Hugging Face on first
use.

---

## Telemetry Framework (MARCE / NERSC)

The `telemetry/` package implements a **151-metric registry** aligned with
the NERSC Statement of Work, organised by 20 categories with 6 collector
types:

| Collector | Source | Metrics |
|-----------|--------|---------|
| iDRAC/Redfish | `telemetry/collectors/idrac.py` | Power, thermal, fans, PSU health |
| DCGM | `telemetry/collectors/dcgm.py` | GPU utilisation, memory, ECC errors |
| InfiniBand SFM | `telemetry/collectors/sfm.py` | Port counters, link errors |
| Omnia | `telemetry/collectors/omnia.py` | Job metrics, node allocations |
| PowerScale | `telemetry/collectors/powerscale.py` | Storage I/O, capacity |
| OME | `telemetry/collectors/ome.py` | Dell OpenManage Enterprise |

A `CollectionEngine` orchestrates parallel collection from all registered
collectors using a thread pool.

---

## Provider Abstraction Layer

The `providers/` package abstracts the cluster scheduler so the dashboard
works across different HPC environments:

| Provider | Config Value | Description |
|----------|-------------|-------------|
| **SLURM** | `HPC_CLUSTER_TYPE=slurm` | Full SLURM integration via SSH (`sinfo`, `sbatch`, `squeue`, `sacct`) |
| **Kubernetes** | `HPC_CLUSTER_TYPE=kubernetes` | kubectl-based K8s integration (nodes, namespaces, jobs) |
| **Standalone** | `HPC_CLUSTER_TYPE=standalone` | No-op provider for local dev, CI/CD, or demo |

### Hardware Providers

| Provider | Description |
|----------|-------------|
| `providers/hardware/dell_idrac.py` | Dell iDRAC / Redfish REST API |
| `providers/hardware/generic_ipmi.py` | Generic IPMI (ipmitool) |

### Factory Pattern

```python
from providers.factory import get_provider
provider = get_provider()  # Auto-selects based on HPC_CLUSTER_TYPE
nodes = provider.get_nodes()
provider.submit_job(script_path)
```

---

## Cloud-Native Utility Patterns

The `utils/` package implements production-grade infrastructure patterns:

| Utility | Inspiration | Description |
|---------|-------------|-------------|
| `circuit_breaker.py` | Netflix Hystrix | Fault isolation for SSH and external calls |
| `retry.py` | AWS SDK | Exponential backoff with jitter |
| `metrics.py` | Prometheus client | Counter, Gauge, Histogram with registry |
| `rate_limiter.py` | API Gateway | Token bucket per-key rate limiting |
| `request_context.py` | OpenTelemetry | Correlation IDs for distributed tracing |
| `errors.py` | gRPC | Structured error categories (`HpcError` hierarchy) |
| `event_bus.py` | AWS SNS | Pub/sub event bus with history |
| `task_queue.py` | Celery | Background task runner with status tracking |
| `config_validator.py` | Spring Boot | Startup configuration validation |
| `shutdown.py` | Kubernetes | SIGTERM handling with cleanup hooks |
| `connection_pool.py` | Database pools | SSH connection pooling |
| `timing.py` | — | `@timed` decorator for performance logging |

---

## Pre-Install Checklist

The `checks/` package runs **30+ automated validation checks** across 12
modules in a **two-phase system**:

### Phase 1 — BMC / Head-Node (no OS on compute nodes required)
- Infrastructure readiness
- Storage configuration
- OS and system checks
- Credential and access validation
- Configuration file validation
- Server BIOS settings
- CSI telemetry

### Phase 2 — Compute Nodes (requires OS + SSH)
- Network configuration
- Software prerequisites
- Port and hardware checks
- Pre-provisioning validation

Checks are executed from the dashboard UI with progress reporting, or via
the CLI scripts in `scripts/`.

---

## Grafana + Prometheus Monitoring

### Metrics Exporter

A built-in Prometheus metrics exporter serves cluster metrics on port 9101:

```bash
python grafana/metrics_exporter.py
```

### Pre-Built Dashboards

Import the JSON dashboards from `grafana/dashboards/` into Grafana:

- `hpc_cluster_overview.json` — cluster-wide status, node utilisation,
  job throughput

### Prometheus Configuration

```yaml
scrape_configs:
  - job_name: 'hpc-dashboard'
    static_configs:
      - targets: ['localhost:9101']
    scrape_interval: 30s
```

---

## Deployment

### Direct (Development)

```bash
python dashboard.py --port 8050
```

### Systemd (Production)

```bash
sudo cp systemd/*.service systemd/*.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now hpc-dashboard.service
sudo systemctl enable --now hpc-metrics-exporter.service
sudo systemctl enable --now hpc-healthcheck.timer
```

### Docker

```bash
docker build -t hpc-dashboard .
docker run -d -p 8050:8050 --env-file .env \
    -v $(pwd)/outputs:/app/outputs \
    --restart unless-stopped \
    hpc-dashboard
```

### Docker Compose (Full Stack)

```bash
docker-compose up -d  # Dashboard + Prometheus + Grafana
```

See [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) for detailed instructions.

---

## Testing

The project includes a comprehensive test suite with **2,913 tests**
across 80+ test files:

```bash
# Run all tests
python -m pytest tests/ -v

# Quick smoke test
python -m pytest tests/test_smoke.py -v

# Specific module
python -m pytest tests/test_benchmarks.py -v

# Integration tests
python -m pytest tests/test_integration.py tests/test_integration_pipeline.py -v

# Cloud-pattern utilities
python -m pytest tests/test_circuit_breaker.py tests/test_retry.py tests/test_metrics.py -v

# Provider tests
python -m pytest tests/test_provider_factory.py tests/test_slurm_provider.py -v

# With coverage
python -m pytest tests/ --cov=. --cov-report=term-missing

# Lint
ruff check .
```

---

## Project Structure

```
Project Root
├── dashboard.py              Entry point (Dash app on port 8050)
├── app.py                    Dash instance, flask-compress, theme CSS
├── config.py                 Theme constants & Plotly chart layout
├── settings.py               Infrastructure config (35+ env vars)
├── state.py                  Background job state management
├── ssh_utils.py              SSH command execution helpers
├── .env.example              Environment variable template
├── Dockerfile                Dashboard container image
├── docker-compose.yml        Full-stack compose (dashboard + benchmarks)
├── pyproject.toml            Build config, dependencies, ruff, pytest
│
├── components/               UI Components
│   ├── header.py             Top bar with alert bell + cluster badge
│   ├── sidebar.py            Left navigation (10 tabs)
│   ├── ui_helpers.py         Cards, skeletons, badges, banners
│   ├── data_table.py         DataTable wrapper
│   └── cluster_info.py       Cluster info display
│
├── layouts/                  Tab Layouts (lazy-loaded, 18 modules)
│   ├── main.py               Root shell — lazy placeholders for non-overview tabs
│   ├── overview.py           Cluster overview (only tab in initial DOM)
│   ├── stress_test.py        Stress + max power testing
│   ├── hardware.py           BMC/firmware inventory
│   ├── benchmarks.py         STREAM, HPL, FIO + NVIDIA NGC suite
│   ├── nvidia_benchmarks.py  NVIDIA benchmark controls + results
│   ├── pre_install.py        Two-phase checklist
│   ├── grafana_dashboard.py  Grafana embed
│   ├── compare.py            Benchmark comparison (Run A vs B)
│   ├── history.py            Job history timeline
│   ├── telemetry.py          MARCE telemetry dashboard
│   ├── setup.py              Interactive configuration wizard
│   ├── alerts.py             Alert panel overlay
│   ├── ib_network.py         InfiniBand testing
│   ├── node_compare.py       Node-vs-node comparison
│   ├── bmc_config.py         BMC IP inventory management
│   ├── bmc_firmware.py       BMC firmware display
│   └── benchmarking.py       Legacy benchmarking tab
│
├── callbacks/                Dash Callbacks (17 modules)
│   ├── navigation.py         Tab switching (clientside) + lazy rendering
│   ├── overview.py           Cluster overview refresh
│   ├── stress_test.py        Stress test submit/poll
│   ├── max_power.py          Max power stress submit/poll
│   ├── nvidia_benchmarks.py  NVIDIA benchmark submit/poll/results
│   ├── ib_network.py         IB perftest & validation
│   ├── bmc_firmware.py       BMC collection
│   ├── bmc_config.py         BMC IP table management
│   ├── pre_install.py        Checklist runner (Phase 1 / Phase 2)
│   ├── grafana_dashboard.py  Grafana URL management
│   ├── comparison.py         Benchmark comparison logic
│   ├── history.py            Job history loading
│   ├── alerts.py             Alert panel & bell updates
│   ├── node_compare.py       Node comparison logic
│   ├── cluster_refresh.py    Cluster status refresh
│   ├── setup.py              Configuration save/load
│   └── overview_hw.py        Hardware detail callbacks
│
├── providers/                Provider Abstraction Layer
│   ├── base.py               ClusterProvider / HardwareProvider ABCs
│   ├── factory.py            get_provider() factory
│   ├── slurm.py              SLURM provider (SSH + sinfo/sbatch)
│   ├── kubernetes.py         Kubernetes provider (kubectl)
│   ├── standalone.py         Standalone (no-op) provider
│   └── hardware/
│       ├── base.py           HardwareProvider ABC
│       ├── dell_idrac.py     Dell iDRAC / Redfish
│       └── generic_ipmi.py   Generic IPMI (ipmitool)
│
├── benchmarks/               Benchmark Orchestrators
│   ├── _slurm.py             SSH/SCP/sbatch helpers (retry, timeout, scancel)
│   ├── _parsers.py           Shared log parsers
│   ├── nvidia_common.py      Apptainer/enroot detection, sbatch builders, RoCE env
│   ├── nvidia_hpl.py         NVIDIA HPL (GPU + CPU, auto problem-sizing)
│   ├── nvidia_hpl_mxp.py     NVIDIA HPL-MxP (mixed precision)
│   ├── nvidia_hpcg.py        NVIDIA HPCG
│   ├── nvidia_nccl.py        NVIDIA NCCL multi-GPU collectives
│   ├── nvidia_osu.py         NVIDIA OSU MPI micro-benchmarks
│   ├── nvidia_stream.py      NVIDIA STREAM (GPU memory bandwidth)
│   ├── nvidia_sanity.py      NVIDIA GPU sanity checks
│   ├── stress.py             CPU stress test orchestrator
│   ├── stream.py             STREAM memory bandwidth
│   ├── hpl.py                HPL LINPACK
│   ├── fio.py                FIO storage I/O
│   ├── perftest.py           IB bandwidth testing
│   ├── max_power.py          Max power stress test
│   ├── health.py             Health check collection
│   ├── runner.py             BenchmarkRunner abstraction (12 types)
│   └── k8s_templates.py      Kubernetes Job YAML generators
│
├── data/                     Data Loading, Caching & Parsing
│   ├── health.py             Health JSON loading + node consolidation
│   ├── parsers.py            Per-node field extractors (CPU, memory, storage, ...)
│   ├── cluster.py            Cluster status assembly (15s TTL cache)
│   ├── loaders.py            Result file loaders (perftest, BMC, IB, STREAM)
│   ├── alerts.py             Thread-safe AlertStore + cluster alert checker
│   ├── baselines.py          Benchmark pass/fail thresholds
│   ├── cache.py              TTL cache decorator (@cached)
│   ├── gpu_info.py           GPU hardware info (60s cache)
│   ├── nvidia_history.py     NVIDIA benchmark result history
│   └── rotation.py           Output file rotation/cleanup
│
├── predictor/                AI Analysis (lazy-loaded)
│   ├── llm.py                TinyLlama model interface (lazy MODEL_PATH)
│   ├── health.py             Health prediction
│   ├── stress.py             Stress analysis
│   ├── benchmarks.py         Benchmark analysis
│   ├── bmc.py                BMC analysis
│   ├── anomaly.py            Anomaly injection
│   └── runner.py             Orchestrator
│
├── checks/                   Pre-Install Checks (12 modules, 2 phases)
│   ├── adapters.py           Scheduler-specific check routing
│   ├── helpers.py            run_check_command() with provider routing
│   ├── config_files.py       Configuration validation
│   ├── credentials.py        Credential and access checks
│   ├── csi_telemetry.py      CSI telemetry checks
│   ├── infrastructure.py     Infrastructure readiness
│   ├── networking.py         Network configuration
│   ├── os_system.py          OS and system checks
│   ├── ports_hardware.py     Port and hardware checks
│   ├── pre_provision.py      Pre-provisioning validation
│   ├── server_bios.py        Server BIOS settings
│   ├── software.py           Software prerequisites
│   └── storage.py            Storage configuration
│
├── api/                      REST API
│   ├── routes.py             14 JSON endpoints
│   ├── middleware.py          Auth, rate limiting, CORS, request logging
│   └── openapi.py            OpenAPI 3.0.3 spec generator
│
├── utils/                    Cloud-Native Utilities
│   ├── circuit_breaker.py    Netflix Hystrix-style fault isolation
│   ├── retry.py              Exponential backoff retry
│   ├── metrics.py            Counter/Gauge/Histogram registry
│   ├── rate_limiter.py       Token bucket rate limiter
│   ├── request_context.py    Correlation ID propagation
│   ├── errors.py             Structured HpcError hierarchy
│   ├── event_bus.py          Pub/sub event bus
│   ├── task_queue.py         Background task queue
│   ├── config_validator.py   Startup validation
│   ├── shutdown.py           SIGTERM graceful shutdown
│   ├── connection_pool.py    SSH connection pooling
│   └── timing.py             @timed performance decorator
│
├── telemetry/                MARCE/NERSC Telemetry (151 metrics)
│   ├── registry.py           Metric definitions (20 categories, 6 collectors)
│   ├── collector.py          BaseCollector + CollectionEngine
│   ├── prometheus.py         Prometheus metric export
│   ├── engine_setup.py       Engine configuration
│   └── collectors/
│       ├── idrac.py          iDRAC / Redfish collector
│       ├── dcgm.py           NVIDIA DCGM collector
│       ├── sfm.py            InfiniBand SFM collector
│       ├── omnia.py          Omnia collector
│       ├── powerscale.py     PowerScale storage collector
│       └── ome.py            Dell OME collector
│
├── agents/                   Health Collection Agents
│   ├── collector.py          Multi-strategy collection (SSH/HTTP/kubectl/local)
│   ├── health_server.py      Stdlib-only HTTP health agent
│   └── k8s_daemonset.yaml    Kubernetes DaemonSet spec
│
├── grafana/                  Prometheus + Grafana Setup
│   ├── setup_grafana.sh      Grafana provisioning script
│   ├── metrics_exporter.py   Prometheus metrics exporter (port 9101)
│   ├── prometheus.yml        Prometheus scrape config
│   ├── dashboards/           Pre-built Grafana dashboard JSON
│   ├── provisioning/         Grafana datasource/dashboard provisioning
│   └── collectors/           Prometheus metric collectors
│
├── containers/               Docker Configs for GPU Benchmarks
│   ├── hpl/                  HPL container (Dockerfile + scripts)
│   ├── stream/               STREAM container (Dockerfile + scripts)
│   ├── README.md             Container usage guide
│   └── ARM64_README.md       ARM64-specific instructions
│
├── scripts/                  CLI Scripts
│   ├── precheck.py           Pre-deployment validation
│   ├── run_all.py            Run all benchmarks
│   └── run_perftest.py       IB perftest runner
│
├── submit_*.py               Standalone SLURM Job Submitters
│   ├── submit_healthcheck.py
│   ├── submit_hpl.py
│   ├── submit_max_power.py
│   ├── submit_perftest.py
│   ├── submit_stream.py
│   └── submit_stress_test.py
│
├── *.sh                      Shell Benchmark Scripts
│   ├── stress_test.sh
│   ├── max_power_stress.sh
│   ├── hpl_benchmark.sh
│   ├── stream_benchmark.sh
│   ├── fio_benchmark.sh
│   ├── ib_perftest.sh
│   └── job.sh
│
├── tests/                    Test Suite (2,913 tests, 80+ files)
├── systemd/                  Systemd service/timer files
├── docs/                     DEPLOYMENT.md
├── assets/                   CSS theme (theme.css)
├── outputs/                  Benchmark results (JSON, auto-created)
├── CHANGELOG.md              Detailed version history
├── AGENTS.md                 Project rules / build commands
└── IMPROVEMENT_PLAN.md       Development roadmap
```

---

## Changelog

See [`CHANGELOG.md`](CHANGELOG.md) for the full version history. Key
milestones:

| Version | Tests | Highlights |
|---------|-------|------------|
| 6.0.0 R1 | ~50 | Foundation: settings.py, security, logging |
| 6.0.0 R4 | 696 | Quality: dead code removal, type hints |
| 6.0.0 R8 | 1,407 | Cloud patterns: circuit breaker, retry, metrics |
| 6.0.0 R11 | 2,112 | Generic cluster: SLURM/K8s/Standalone providers |
| 6.0.0 R12 | 2,356 | Benchmark runner abstraction, K8s job templates |
| 6.0.0 R14 | 2,620 | Interactive setup, BMC config UI, two-phase checks |
| Current | 2,913 | Lazy tab loading, flask-compress, performance |

---

## License

Internal use — Dell HPC Solutions.
