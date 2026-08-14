/*
 * GPU HPL Benchmark - CUDA Implementation for NVIDIA GB200
 * Optimized for high-performance matrix multiplication
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <time.h>
#include <cuda_runtime.h>

#define CHECK_CUDA(call) \
    do { \
        cudaError_t error = call; \
        if (error != cudaSuccess) { \
            fprintf(stderr, "CUDA error at %s:%d - %s\n", __FILE__, __LINE__, cudaGetErrorString(error)); \
            exit(EXIT_FAILURE); \
        } \
    } while (0)

// CUDA kernel for DGEMM
__global__ void dgemm_kernel(double* A, double* B, double* C, int N) {
    int row = blockIdx.y * blockDim.y + threadIdx.y;
    int col = blockIdx.x * blockDim.x + threadIdx.x;
    
    if (row < N && col < N) {
        double sum = 0.0;
        for (int k = 0; k < N; k++) {
            sum += A[row * N + k] * B[k * N + col];
        }
        C[row * N + col] = sum;
    }
}

// Optimized CUDA kernel with shared memory
__global__ void dgemm_shared_kernel(double* A, double* B, double* C, int N) {
    __shared__ double tile_A[16][16];
    __shared__ double tile_B[16][16];
    
    int row = blockIdx.y * 16 + threadIdx.y;
    int col = blockIdx.x * 16 + threadIdx.x;
    
    double sum = 0.0;
    
    for (int tile = 0; tile < (N + 15) / 16; tile++) {
        // Load tiles into shared memory
        if (row < N && tile * 16 + threadIdx.x < N) {
            tile_A[threadIdx.y][threadIdx.x] = A[row * N + tile * 16 + threadIdx.x];
        } else {
            tile_A[threadIdx.y][threadIdx.x] = 0.0;
        }
        
        if (col < N && tile * 16 + threadIdx.y < N) {
            tile_B[threadIdx.y][threadIdx.x] = B[(tile * 16 + threadIdx.y) * N + col];
        } else {
            tile_B[threadIdx.y][threadIdx.x] = 0.0;
        }
        
        __syncthreads();
        
        // Compute partial dot product
        for (int k = 0; k < 16; k++) {
            sum += tile_A[threadIdx.y][k] * tile_B[k][threadIdx.x];
        }
        
        __syncthreads();
    }
    
    if (row < N && col < N) {
        C[row * N + col] = sum;
    }
}

double get_time() {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec / 1e9;
}

int main(int argc, char* argv[]) {
    int N = (argc > 1) ? atoi(argv[1]) : 2048;
    int use_shared = (argc > 2) ? atoi(argv[2]) : 1;
    
    printf("GPU HPL Benchmark - Matrix Size: %dx%d\n", N, N);
    printf("Using shared memory: %s\n", use_shared ? "Yes" : "No");
    
    // Get GPU info
    cudaDeviceProp prop;
    CHECK_CUDA(cudaGetDeviceProperties(&prop, 0));
    printf("GPU: %s\n", prop.name);
    printf("Compute Capability: %d.%d\n", prop.major, prop.minor);
    printf("Global Memory: %.2f GB\n", prop.totalGlobalMem / (1024.0 * 1024.0 * 1024.0));
    
    // Allocate host memory
    size_t matrix_size = N * N * sizeof(double);
    double *h_A = (double*)malloc(matrix_size);
    double *h_B = (double*)malloc(matrix_size);
    double *h_C = (double*)malloc(matrix_size);
    
    if (!h_A || !h_B || !h_C) {
        fprintf(stderr, "Host memory allocation failed\n");
        return EXIT_FAILURE;
    }
    
    // Initialize matrices
    for (int i = 0; i < N * N; i++) {
        h_A[i] = (double)(i % 997 + 1) / 997.0;
        h_B[i] = (double)(i % 991 + 1) / 991.0;
        h_C[i] = 0.0;
    }
    
    // Allocate device memory
    double *d_A, *d_B, *d_C;
    CHECK_CUDA(cudaMalloc(&d_A, matrix_size));
    CHECK_CUDA(cudaMalloc(&d_B, matrix_size));
    CHECK_CUDA(cudaMalloc(&d_C, matrix_size));
    
    // Copy data to device
    CHECK_CUDA(cudaMemcpy(d_A, h_A, matrix_size, cudaMemcpyHostToDevice));
    CHECK_CUDA(cudaMemcpy(d_B, h_B, matrix_size, cudaMemcpyHostToDevice));
    CHECK_CUDA(cudaMemset(d_C, 0, matrix_size));
    
    // Setup kernel launch parameters
    dim3 block(16, 16);
    dim3 grid((N + 15) / 16, (N + 15) / 16);
    
    printf("Grid size: %dx%d, Block size: %dx%d\n", grid.x, grid.y, block.x, block.y);
    
    // Warmup
    if (use_shared) {
        dgemm_shared_kernel<<<grid, block>>>(d_A, d_B, d_C, N);
    } else {
        dgemm_kernel<<<grid, block>>>(d_A, d_B, d_C, N);
    }
    CHECK_CUDA(cudaDeviceSynchronize());
    
    // Benchmark
    double start_time = get_time();
    
    const int iterations = 10;
    for (int iter = 0; iter < iterations; iter++) {
        if (use_shared) {
            dgemm_shared_kernel<<<grid, block>>>(d_A, d_B, d_C, N);
        } else {
            dgemm_kernel<<<grid, block>>>(d_A, d_B, d_C, N);
        }
    }
    
    CHECK_CUDA(cudaDeviceSynchronize());
    double end_time = get_time();
    
    // Copy results back
    CHECK_CUDA(cudaMemcpy(h_C, d_C, matrix_size, cudaMemcpyDeviceToHost));
    
    // Calculate performance
    double elapsed = end_time - start_time;
    double avg_time = elapsed / iterations;
    double gflops = (2.0 * N * N * N) / (avg_time * 1e9);
    
    printf("\n=== RESULTS ===\n");
    printf("Matrix Size: %d x %d\n", N, N);
    printf("Iterations: %d\n", iterations);
    printf("Total Time: %.3f seconds\n", elapsed);
    printf("Average Time: %.3f seconds\n", avg_time);
    printf("Performance: %.2f GFLOPS\n", gflops);
    printf("Checksum: %.6f\n", h_C[0] + h_C[N*N-1]);
    
    // Cleanup
    free(h_A);
    free(h_B);
    free(h_C);
    CHECK_CUDA(cudaFree(d_A));
    CHECK_CUDA(cudaFree(d_B));
    CHECK_CUDA(cudaFree(d_C));
    
    return EXIT_SUCCESS;
}
