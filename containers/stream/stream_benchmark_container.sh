#!/bin/bash
# Containerized STREAM Benchmark Script
# Optimized for NVIDIA GB200 GPU

set -e

hr() { printf '%*s\n' 80 | tr ' ' '='; }

echo "=== GPU STREAM Benchmark Container ==="
echo "Timestamp: $(date -Iseconds)"
echo "Hostname: $(hostname)"
echo "GPU Info:"
nvidia-smi --query-gpu=name,memory.total,compute_cap --format=csv,noheader

hr

# Get GPU info
GPU_NAME=$(nvidia-smi --query-gpu=name --format=csv,noheader | head -1)
GPU_MEMORY=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader | head -1)
COMPUTE_CAP=$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader | head -1)

echo "Detected GPU: $GPU_NAME"
echo "GPU Memory: $GPU_MEMORY"
echo "Compute Capability: $COMPUTE_CAP"

# Get CPU info
CPU_CORES=$(nproc)
CPU_MODEL=$(grep 'model name' /proc/cpuinfo | head -1 | cut -d':' -f2 | xargs)
echo "CPU: $CPU_MODEL"
echo "CPU Cores: $CPU_CORES"

hr

# Compile GPU STREAM
echo "Compiling GPU STREAM benchmark..."
nvcc -O3 -arch=sm_${COMPUTE_CAP/./} \
     -I/usr/local/cuda/include \
     -L/usr/local/cuda/lib64 \
     -lcudart \
     stream_gpu.cu \
     -o stream_gpu_benchmark

if [ $? -ne 0 ]; then
    echo "ERROR: Failed to compile GPU STREAM benchmark"
    exit 1
fi

# Compile CPU STREAM
echo "Compiling CPU STREAM benchmark..."
gcc -O3 -march=native -fopenmp \
    stream_cpu.c \
    -o stream_cpu_benchmark

if [ $? -ne 0 ]; then
    echo "ERROR: Failed to compile CPU STREAM benchmark"
    exit 1
fi

echo "Compilation successful!"

hr

# Run benchmarks
RESULTS_FILE="/benchmark/outputs/stream_results_$(date +%Y%m%d_%H%M%S).txt"

echo "STREAM Memory Bandwidth Benchmark Results" > "$RESULTS_FILE"
echo "=========================================" >> "$RESULTS_FILE"
echo "Timestamp: $(date -Iseconds)" >> "$RESULTS_FILE"
echo "GPU: $GPU_NAME" >> "$RESULTS_FILE"
echo "GPU Memory: $GPU_MEMORY" >> "$RESULTS_FILE"
echo "CPU: $CPU_MODEL" >> "$RESULTS_FILE"
echo "CPU Cores: $CPU_CORES" >> "$RESULTS_FILE"
echo "" >> "$RESULTS_FILE"

# Run GPU STREAM
echo "=== GPU STREAM Benchmark ===" | tee -a "$RESULTS_FILE"
echo "Running GPU STREAM benchmark..." | tee -a "$RESULTS_FILE"
timeout 300 ./stream_gpu_benchmark 2>&1 | tee -a "$RESULTS_FILE"
echo "" | tee -a "$RESULTS_FILE"

hr

# Run CPU STREAM with different thread counts
echo "=== CPU STREAM Benchmark ===" | tee -a "$RESULTS_FILE"

for THREADS in 1 2 4 8 $CPU_CORES; do
    if [ $THREADS -gt $CPU_CORES ]; then
        continue
    fi
    
    echo "--- CPU STREAM with $THREADS threads ---" | tee -a "$RESULTS_FILE"
    export OMP_NUM_THREADS=$THREADS
    timeout 300 ./stream_cpu_benchmark 2>&1 | tee -a "$RESULTS_FILE"
    echo "" | tee -a "$RESULTS_FILE"
done

hr

# Extract and summarize results
echo "=== BENCHMARK SUMMARY ===" | tee -a "$RESULTS_FILE"
echo "GPU Results:" | tee -a "$RESULTS_FILE"
grep "gpu_stream_triad_peak_gbps" "$RESULTS_FILE" | tee -a "$RESULTS_FILE"

echo "" | tee -a "$RESULTS_FILE"
echo "CPU Results:" | tee -a "$RESULTS_FILE"
grep "stream_cpu_triad_peak_mbs" "$RESULTS_FILE" | tee -a "$RESULTS_FILE"

echo "" | tee -a "$RESULTS_FILE"
echo "Benchmark completed successfully!" | tee -a "$RESULTS_FILE"
echo "Results saved to: $RESULTS_FILE"

# Copy results to mounted volume if available
if [ -d "/benchmark/outputs" ]; then
    cp "$RESULTS_FILE" "/benchmark/outputs/"
    echo "Results copied to /benchmark/outputs/"
fi

hr
echo "GPU STREAM Benchmark Container Finished"
hr
