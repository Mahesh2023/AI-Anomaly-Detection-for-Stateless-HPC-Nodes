# STREAM Benchmark Container - Optimized for NVIDIA GB200 (ARM64)
FROM nvidia/cuda:12.4-devel-ubuntu22.04-arm64

# Install system dependencies
RUN apt-get update && apt-get install -y \
    build-essential \
    gcc \
    g++ \
    gfortran \
    openmpi-bin \
    libopenmpi-dev \
    python3 \
    python3-pip \
    wget \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
RUN pip3 install --no-cache-dir numpy pandas

# Set working directory
WORKDIR /benchmark

# Copy STREAM benchmark source
COPY stream_benchmark_container.sh /benchmark/
COPY stream_gpu.cu /benchmark/
COPY stream_cpu.c /benchmark/

# Make scripts executable
RUN chmod +x /benchmark/stream_benchmark_container.sh

# Create output directory
RUN mkdir -p /benchmark/outputs

# Set environment variables
ENV OMP_NUM_THREADS=1
ENV CUDA_VISIBLE_DEVICES=0

# Expose port for potential web interface
EXPOSE 8081

# Default command
CMD ["/benchmark/stream_benchmark_container.sh"]
