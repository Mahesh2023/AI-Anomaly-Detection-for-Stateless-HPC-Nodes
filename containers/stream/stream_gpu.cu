/*
 * GPU STREAM Benchmark - CUDA Implementation for NVIDIA GB200
 * Memory bandwidth benchmark for GPU memory
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <float.h>
#include <cuda_runtime.h>

#define CHECK_CUDA(call) \
    do { \
        cudaError_t error = call; \
        if (error != cudaSuccess) { \
            fprintf(stderr, "CUDA error at %s:%d - %s\n", __FILE__, __LINE__, cudaGetErrorString(error)); \
            exit(EXIT_FAILURE); \
        } \
    } while (0)

#define NTIMES        10
#define THREADS       256
#define ARRAY_LARGE   67108864LL   /* 64 M × 8 B = 512 MB */
#define ARRAY_SMALL   16777216LL   /* 16 M × 8 B = 128 MB */

__global__ void k_copy(double* __restrict__ a,
                       const double* __restrict__ b, long long N) {
    long long i = (long long)blockIdx.x * THREADS + threadIdx.x;
    if (i < N) a[i] = b[i];
}

__global__ void k_scale(double* __restrict__ a,
                        const double* __restrict__ b, double sc, long long N) {
    long long i = (long long)blockIdx.x * THREADS + threadIdx.x;
    if (i < N) a[i] = sc * b[i];
}

__global__ void k_add(double* __restrict__ a,
                      const double* __restrict__ b,
                      const double* __restrict__ c, long long N) {
    long long i = (long long)blockIdx.x * THREADS + threadIdx.x;
    if (i < N) a[i] = b[i] + c[i];
}

__global__ void k_triad(double* __restrict__ a,
                        const double* __restrict__ b,
                        const double* __restrict__ c, double sc, long long N) {
    long long i = (long long)blockIdx.x * THREADS + threadIdx.x;
    if (i < N) a[i] = b[i] + sc * c[i];
}

double get_time() {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec / 1e9;
}

int main(void) {
    int dev = 0;
    CHECK_CUDA(cudaGetDevice(&dev));
    
    cudaDeviceProp prop;
    CHECK_CUDA(cudaGetDeviceProperties(&prop, dev));
    
    printf("gpu_name=%s\n", prop.name);
    printf("gpu_vram_mb=%lld\n", (long long)(prop.totalGlobalMem / (1024*1024)));
    printf("gpu_sm_count=%d\n", prop.multiProcessorCount);
    printf("gpu_clock_mhz=%d\n", prop.clockRate / 1000);
    printf("gpu_mem_clock_mhz=%d\n", prop.memoryClockRate / 1000);
    printf("gpu_mem_bus_bits=%d\n", prop.memoryBusWidth);
    printf("gpu_compute_cap=%d.%d\n", prop.major, prop.minor);
    
    // Choose array size: try 64M, fall back to 16M
    long long N = ARRAY_LARGE;
    double *da = NULL, *db = NULL, *dc = NULL;
    int oom = (cudaMalloc(&da, N*sizeof(double)) != cudaSuccess ||
               cudaMalloc(&db, N*sizeof(double)) != cudaSuccess ||
               cudaMalloc(&dc, N*sizeof(double)) != cudaSuccess);
    if (oom) {
        if (da) cudaFree(da);
        if (db) cudaFree(db);
        if (dc) cudaFree(dc);
        N = ARRAY_SMALL;
        CHECK_CUDA(cudaMalloc(&da, N*sizeof(double)));
        CHECK_CUDA(cudaMalloc(&db, N*sizeof(double)));
        CHECK_CUDA(cudaMalloc(&dc, N*sizeof(double)));
    }
    printf("gpu_array_nelems=%lld\n", N);
    printf("gpu_memory_per_array_mb=%.1f\n", (double)(N * sizeof(double)) / (1024*1024));
    
    // Initialise
    CHECK_CUDA(cudaMemset(da, 0, N*sizeof(double)));
    CHECK_CUDA(cudaMemset(db, 0, N*sizeof(double)));
    CHECK_CUDA(cudaMemset(dc, 0, N*sizeof(double)));
    
    long long blocks = (N + THREADS - 1) / THREADS;
    double scalar = 3.0;
    double bytes[4] = {
        2.0*sizeof(double)*N, 2.0*sizeof(double)*N,
        3.0*sizeof(double)*N, 3.0*sizeof(double)*N,
    };
    double mintime[4] = {DBL_MAX, DBL_MAX, DBL_MAX, DBL_MAX};
    
    cudaEvent_t t0, t1;
    CHECK_CUDA(cudaEventCreate(&t0));
    CHECK_CUDA(cudaEventCreate(&t1));
    
    // Warmup
    k_copy<<<blocks, THREADS>>>(da, db, N);
    CHECK_CUDA(cudaDeviceSynchronize());
    
    for (int k = 0; k < NTIMES; k++) {
        float ms;
        
        // Copy kernel
        CHECK_CUDA(cudaEventRecord(t0));
        k_copy<<<blocks, THREADS>>>(da, db, N);
        CHECK_CUDA(cudaEventRecord(t1));
        CHECK_CUDA(cudaEventSynchronize(t1));
        CHECK_CUDA(cudaEventElapsedTime(&ms, t0, t1));
        if (ms/1000.0 < mintime[0]) mintime[0] = ms/1000.0;
        
        // Scale kernel
        CHECK_CUDA(cudaEventRecord(t0));
        k_scale<<<blocks, THREADS>>>(da, db, scalar, N);
        CHECK_CUDA(cudaEventRecord(t1));
        CHECK_CUDA(cudaEventSynchronize(t1));
        CHECK_CUDA(cudaEventElapsedTime(&ms, t0, t1));
        if (ms/1000.0 < mintime[1]) mintime[1] = ms/1000.0;
        
        // Add kernel
        CHECK_CUDA(cudaEventRecord(t0));
        k_add<<<blocks, THREADS>>>(da, db, dc, N);
        CHECK_CUDA(cudaEventRecord(t1));
        CHECK_CUDA(cudaEventSynchronize(t1));
        CHECK_CUDA(cudaEventElapsedTime(&ms, t0, t1));
        if (ms/1000.0 < mintime[2]) mintime[2] = ms/1000.0;
        
        // Triad kernel
        CHECK_CUDA(cudaEventRecord(t0));
        k_triad<<<blocks, THREADS>>>(da, db, dc, scalar, N);
        CHECK_CUDA(cudaEventRecord(t1));
        CHECK_CUDA(cudaEventSynchronize(t1));
        CHECK_CUDA(cudaEventElapsedTime(&ms, t0, t1));
        if (ms/1000.0 < mintime[3]) mintime[3] = ms/1000.0;
    }
    
    const char *keys[] = { "copy", "scale", "add", "triad" };
    for (int j = 0; j < 4; j++) {
        double bw = 1.0e-09 * bytes[j] / mintime[j];
        printf("gpu_stream_%s_gbps=%.2f\n", keys[j], bw);
    }
    printf("gpu_stream_triad_peak_gbps=%.2f\n", 1.0e-09 * bytes[3] / mintime[3]);
    
    // Calculate theoretical bandwidth
    double theoretical_bw = (prop.memoryClockRate * 1e6 * prop.memoryBusWidth * 2) / (8.0 * 1e9);
    printf("gpu_theoretical_bandwidth_gbps=%.2f\n", theoretical_bw);
    printf("gpu_efficiency_percent=%.1f\n", (1.0e-09 * bytes[3] / mintime[3]) / theoretical_bw * 100.0);
    
    CHECK_CUDA(cudaEventDestroy(t0));
    CHECK_CUDA(cudaEventDestroy(t1));
    CHECK_CUDA(cudaFree(da));
    CHECK_CUDA(cudaFree(db));
    CHECK_CUDA(cudaFree(dc));
    
    return 0;
}
