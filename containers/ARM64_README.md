# ARM64 Containerized HPL and STREAM Benchmarks for NVIDIA GB200

This directory contains ARM64-optimized containerized versions of the HPL and STREAM benchmarks, specifically designed for NVIDIA GB200 GPUs on ARM nodes.

## ARM64 Specific Features

- **ARM64 Architecture**: Optimized for ARM64/aarch64 systems
- **ARM64 CUDA Base**: Uses `nvidia/cuda:12.4-devel-ubuntu22.04-arm64`
- **No x86 Dependencies**: Pure ARM64 toolchain and libraries
- **ARM64 Performance**: Optimized compilation flags for ARM processors

## Quick Start for ARM64

### 1. Check ARM64 Prerequisites
```bash
./run_arm64_benchmarks.sh check
```

### 2. Build ARM64 Containers
```bash
./run_arm64_benchmarks.sh build
```

### 3. Run All Benchmarks on ARM64
```bash
./run_arm64_benchmarks.sh all
```

### 4. View Results
```bash
./run_arm64_benchmarks.sh results
```

## ARM64 Architecture Verification

The system automatically detects ARM64 architecture:

```bash
# Check architecture
uname -m
# Should output: aarch64 or arm64
```

## Docker Installation for ARM64

```bash
# Install Docker for ARM64
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh
sudo usermod -aG docker $USER

# Install NVIDIA Container Toolkit for ARM64
distribution=$(. /etc/os-release;echo $ID$VERSION_ID)
curl -s -L https://nvidia.github.io/nvidia-docker/gpgkey | sudo apt-key add -
curl -s -L https://nvidia.github.io/nvidia-docker/$distribution/nvidia-docker.list | sudo tee /etc/apt/sources.list.d/nvidia-docker.list

sudo apt-get update && sudo apt-get install -y nvidia-docker2
sudo systemctl restart docker
```

## ARM64 Container Images

The containers use ARM64-specific base images:

- **HPL**: `nvidia/cuda:12.4-devel-ubuntu22.04-arm64`
- **STREAM**: `nvidia/cuda:12.4-devel-ubuntu22.04-arm64`

These images include:
- ARM64-optimized CUDA toolkit
- ARM64-compatible compilers (gcc, g++, gfortran)
- ARM64 OpenMPI libraries
- ARM64 Python packages

## Performance Considerations on ARM64

### ARM64 Processor Optimization
- Uses ARM64-specific compiler flags (`-march=native`)
- Optimized for ARM NEON SIMD instructions
- Memory access patterns optimized for ARM64 cache hierarchy

### GPU Compatibility
- NVIDIA GB200 GPUs are compatible with ARM64 hosts
- CUDA operations remain the same regardless of host architecture
- GPU memory bandwidth is unaffected by host CPU architecture

### Expected Performance
- **GPU Performance**: Same as x86 (GPU operations are architecture-independent)
- **CPU Performance**: May differ from x86 due to ARM64 characteristics
- **Memory Bandwidth**: Optimized for ARM64 memory controllers

## ARM64 Specific Files

- `run_arm64_benchmarks.sh` - ARM64-specific orchestration script
- `containers/hpl/Dockerfile` - ARM64 HPL container
- `containers/stream/Dockerfile` - ARM64 STREAM container

## Troubleshooting ARM64 Issues

### Common ARM64 Problems

1. **Wrong Architecture**: Ensure you're using ARM64 base images
2. **Missing ARM64 Packages**: Use ARM64-specific package repositories
3. **CUDA Compatibility**: Verify CUDA supports ARM64
4. **Performance**: May differ from x86 benchmarks

### Debug ARM64 Containers
```bash
# Check container architecture
docker run --rm nvidia/cuda:12.4-devel-ubuntu22.04-arm64 uname -m

# Check GPU access on ARM64
docker run --rm --gpus all nvidia/cuda:12.4-base-ubuntu22.04-arm64 nvidia-smi
```

## ARM64 vs x86 Differences

| Feature | ARM64 | x86 |
|---------|-------|-----|
| Base Image | `-arm64` suffix | standard |
| Compiler Flags | ARM64-specific | x86-specific |
| Instruction Set | ARM NEON | x86 SIMD |
| Memory Model | ARM64 | x86 |
| Performance | Different profile | Different profile |

## Validation on ARM64

Run the test script to verify ARM64 setup:

```bash
./test_container_setup.sh
```

This will verify:
- ARM64 file structure
- ARM64 Dockerfile syntax
- ARM64 CUDA code compatibility
- ARM64 docker-compose configuration

## Integration with Existing Dashboard

The ARM64 containers produce the same output format as the original scripts, ensuring compatibility with the HPC Anomaly Detection Dashboard regardless of the underlying architecture.

## Support for ARM64

For ARM64-specific issues:
1. Verify ARM64 architecture detection
2. Check ARM64 CUDA toolkit installation
3. Ensure ARM64 Docker images are used
4. Validate ARM64 GPU driver compatibility
