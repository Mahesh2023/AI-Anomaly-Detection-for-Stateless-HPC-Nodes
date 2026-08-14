# Containerized HPL and STREAM Benchmarks for NVIDIA GB200

This directory contains containerized versions of the HPL and STREAM benchmarks, optimized for NVIDIA GB200 GPUs.

## Overview

The containerized benchmarks provide:
- **HPL (High Performance Linpack)**: GPU-accelerated matrix multiplication benchmark
- **STREAM**: Memory bandwidth benchmark for both GPU and CPU
- **Docker containers**: Isolated, reproducible benchmark environment
- **Automated builds**: Easy deployment with Docker Compose

## Directory Structure

```
containers/
├── hpl/
│   ├── Dockerfile                    # HPL container definition
│   ├── hpl_gpu.c                    # GPU HPL implementation
│   └── hpl_benchmark_container.sh   # HPL benchmark script
├── stream/
│   ├── Dockerfile                    # STREAM container definition
│   ├── stream_gpu.cu                # GPU STREAM implementation
│   ├── stream_cpu.c                 # CPU STREAM implementation
│   └── stream_benchmark_container.sh # STREAM benchmark script
├── runner/
│   └── Dockerfile                    # Combined benchmark runner (optional)
├── docker-compose.yml               # Container orchestration
└── run_containerized_benchmarks.sh  # Main script to run benchmarks
```

## Prerequisites

1. **NVIDIA GPU Driver**: Latest drivers for GB200
2. **Docker**: Version 20.10 or later
3. **Docker Compose**: Version 2.0 or later
4. **NVIDIA Container Toolkit**: For GPU access in containers

```bash
# Install NVIDIA Container Toolkit
distribution=$(. /etc/os-release;echo $ID$VERSION_ID)
curl -s -L https://nvidia.github.io/nvidia-docker/gpgkey | sudo apt-key add -
curl -s -L https://nvidia.github.io/nvidia-docker/$distribution/nvidia-docker.list | sudo tee /etc/apt/sources.list.d/nvidia-docker.list

sudo apt-get update && sudo apt-get install -y nvidia-docker2
sudo systemctl restart docker
```

## Quick Start

### 1. Check Prerequisites
```bash
./run_containerized_benchmarks.sh check
```

### 2. Build Containers
```bash
./run_containerized_benchmarks.sh build
```

### 3. Run All Benchmarks
```bash
./run_containerized_benchmarks.sh all
```

### 4. View Results
```bash
./run_containerized_benchmarks.sh results
```

## Individual Benchmarks

### HPL Benchmark Only
```bash
./run_containerized_benchmarks.sh hpl
```

### STREAM Benchmark Only
```bash
./run_containerized_benchmarks.sh stream
```

## Manual Docker Commands

### Build Individual Containers
```bash
# Build HPL container
docker-compose build hpl-benchmark

# Build STREAM container
docker-compose build stream-benchmark
```

### Run Benchmarks Manually
```bash
# Run HPL benchmark
docker-compose --profile hpl up -d
docker-compose exec hpl-benchmark /benchmark/hpl_benchmark_container.sh

# Run STREAM benchmark
docker-compose --profile stream up -d
docker-compose exec stream-benchmark /benchmark/stream_benchmark_container.sh
```

## Container Features

### HPL Container
- **GPU-optimized**: CUDA implementation for GB200
- **Adaptive sizing**: Automatically selects matrix size based on GPU memory
- **Multiple algorithms**: Tests both shared memory and naive implementations
- **Comprehensive results**: Detailed performance metrics and GPU information

### STREAM Container
- **Dual benchmark**: Tests both GPU and CPU memory bandwidth
- **Multi-threaded**: Tests various CPU thread counts
- **GPU efficiency**: Calculates theoretical vs actual bandwidth
- **Detailed metrics**: Memory bandwidth for all STREAM kernels

## Results

Results are saved to the `outputs/` directory:
- `hpl_results_YYYYMMDD_HHMMSS.txt`: HPL benchmark results
- `stream_results_YYYYMMDD_HHMMSS.txt`: STREAM benchmark results

### Sample HPL Output
```
=== RESULTS ===
Matrix Size: 4096 x 4096
Iterations: 10
Total Time: 45.234 seconds
Average Time: 4.523 seconds
Performance: 151.23 GFLOPS
Checksum: 123456.789012
```

### Sample STREAM Output
```
gpu_stream_triad_peak_gbps=1234.56
stream_cpu_triad_peak_mbs=45678.90
gpu_efficiency_percent=87.5
```

## Troubleshooting

### Common Issues

1. **GPU not detected**: Ensure NVIDIA drivers and container toolkit are installed
2. **Out of memory**: Reduce matrix size in the benchmark script
3. **Compilation errors**: Check CUDA toolkit version compatibility
4. **Permission denied**: Ensure Docker daemon is running and user has permissions

### Debug Mode
```bash
# Run containers with debugging
docker-compose --profile hpl up --build
docker-compose logs hpl-benchmark
```

### Clean Up
```bash
./run_containerized_benchmarks.sh cleanup
```

## Performance Optimization

### For GB200
- The benchmarks automatically detect GB200 capabilities
- Matrix sizes are optimized for GB200 memory capacity
- CUDA kernels use appropriate compute capability flags

### Customization
You can modify the benchmark parameters in the container scripts:
- Matrix sizes
- Number of iterations
- Thread counts
- Memory allocation strategies

## Integration with Dashboard

The containerized benchmarks produce output in the same format as the original scripts, making them compatible with the existing HPC Anomaly Detection Dashboard.

## Security Considerations

- Containers run with minimal privileges
- GPU access is limited to compute capabilities
- No network access required for benchmarks
- Results are written to mounted volumes only

## Support

For issues or questions:
1. Check the troubleshooting section
2. Review container logs
3. Verify GPU and driver compatibility
4. Ensure sufficient system resources
