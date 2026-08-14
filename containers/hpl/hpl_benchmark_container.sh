#!/bin/bash
# Containerized HPL Benchmark Script
# Optimized for NVIDIA GB200 GPU

set -e

hr() { printf '%*s\n' 80 | tr ' ' '='; }

echo "=== GPU HPL Benchmark Container ==="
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

# Determine matrix size based on GPU memory
MEMORY_MB=${GPU_MEMORY% MiB}
if [ $MEMORY_MB -gt 80000 ]; then
    MATRIX_SIZE=8192
elif [ $MEMORY_MB -gt 40000 ]; then
    MATRIX_SIZE=4096
elif [ $MEMORY_MB -gt 20000 ]; then
    MATRIX_SIZE=2048
else
    MATRIX_SIZE=1024
fi

echo "Selected matrix size: ${MATRIX_SIZE}x${MATRIX_SIZE}"

hr

# Compile GPU HPL
echo "Compiling GPU HPL benchmark..."
nvcc -O3 -arch=sm_${COMPUTE_CAP/./} \
     -I/usr/local/cuda/include \
     -L/usr/local/cuda/lib64 \
     -lcudart \
     hpl_gpu.c \
     -o hpl_gpu_benchmark

if [ $? -ne 0 ]; then
    echo "ERROR: Failed to compile GPU HPL benchmark"
    exit 1
fi

echo "Compilation successful!"

hr

# Run benchmarks with different matrix sizes
SIZES=($MATRIX_SIZE $((MATRIX_SIZE/2)) $((MATRIX_SIZE/4)))
RESULTS_FILE="/benchmark/outputs/hpl_results_$(date +%Y%m%d_%H%M%S).txt"

echo "Benchmark Results" > "$RESULTS_FILE"
echo "=================" >> "$RESULTS_FILE"
echo "Timestamp: $(date -Iseconds)" >> "$RESULTS_FILE"
echo "GPU: $GPU_NAME" >> "$RESULTS_FILE"
echo "GPU Memory: $GPU_MEMORY" >> "$RESULTS_FILE"
echo "" >> "$RESULTS_FILE"

for SIZE in "${SIZES[@]}"; do
    if [ $SIZE -lt 512 ]; then
        continue
    fi
    
    echo "Running HPL benchmark with matrix size ${SIZE}x${SIZE}..."
    
    # Run with shared memory optimization
    echo "--- Matrix Size: ${SIZE}x${SIZE} (Shared Memory) ---" | tee -a "$RESULTS_FILE"
    timeout 300 ./hpl_gpu_benchmark $SIZE 1 2>&1 | tee -a "$RESULTS_FILE"
    echo "" | tee -a "$RESULTS_FILE"
    
    # Run without shared memory optimization
    echo "--- Matrix Size: ${SIZE}x${SIZE} (No Shared Memory) ---" | tee -a "$RESULTS_FILE"
    timeout 300 ./hpl_gpu_benchmark $SIZE 0 2>&1 | tee -a "$RESULTS_FILE"
    echo "" | tee -a "$RESULTS_FILE"
    
    hr
done

# Extract and summarize results
echo "=== BENCHMARK SUMMARY ===" | tee -a "$RESULTS_FILE"
echo "Best GFLOPS achieved:" | tee -a "$RESULTS_FILE"
grep "Performance:" "$RESULTS_FILE" | sort -k2 -nr | head -3 | tee -a "$RESULTS_FILE"

echo "" | tee -a "$RESULTS_FILE"
echo "Benchmark completed successfully!" | tee -a "$RESULTS_FILE"
echo "Results saved to: $RESULTS_FILE"

# Copy results to mounted volume if available
if [ -d "/benchmark/outputs" ]; then
    cp "$RESULTS_FILE" "/benchmark/outputs/"
    echo "Results copied to /benchmark/outputs/"
fi

hr
echo "GPU HPL Benchmark Container Finished"
hr
