/*
 * CPU STREAM Benchmark - OpenMP Implementation
 * Memory bandwidth benchmark for CPU memory
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <float.h>
#include <omp.h>
#include <time.h>

#define STREAM_ARRAY_SIZE  80000000LL
#define NTIMES             10
#define SCALAR             3.0

static double a[STREAM_ARRAY_SIZE], b[STREAM_ARRAY_SIZE], c[STREAM_ARRAY_SIZE];

double get_time() {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec / 1e9;
}

int main(void) {
    long long N = STREAM_ARRAY_SIZE;
    double scalar = SCALAR;
    double t[4][NTIMES];
    double mintime[4], bytes[4];
    
    bytes[0] = 2.0 * sizeof(double) * N;  /* Copy  */
    bytes[1] = 2.0 * sizeof(double) * N;  /* Scale */
    bytes[2] = 3.0 * sizeof(double) * N;  /* Add   */
    bytes[3] = 3.0 * sizeof(double) * N;  /* Triad */
    
    int nthreads = 1;
    #pragma omp parallel
    {
        #pragma omp single
        nthreads = omp_get_num_threads();
    }
    
    printf("stream_omp_threads=%d\n", nthreads);
    printf("stream_array_size=%lld\n", N);
    printf("stream_total_bytes=%lld\n", (long long)(3 * N * sizeof(double)));
    printf("stream_memory_per_array_mb=%.1f\n", (double)(N * sizeof(double)) / (1024*1024));
    
    /* Initialise arrays — first-touch with OpenMP for NUMA locality */
    #pragma omp parallel for schedule(static)
    for (long long i = 0; i < N; i++) {
        a[i] = 1.0; 
        b[i] = 2.0; 
        c[i] = 0.0;
    }
    
    /* Warmup pass (excluded from timing) */
    #pragma omp parallel for schedule(static)
    for (long long i = 0; i < N; i++) c[i] = a[i];
    
    for (int k = 0; k < NTIMES; k++) {
        /* Copy: c = a */
        t[0][k] = get_time();
        #pragma omp parallel for schedule(static)
        for (long long i = 0; i < N; i++) c[i] = a[i];
        t[0][k] = get_time() - t[0][k];
        
        /* Scale: b = scalar * c */
        t[1][k] = get_time();
        #pragma omp parallel for schedule(static)
        for (long long i = 0; i < N; i++) b[i] = scalar * c[i];
        t[1][k] = get_time() - t[1][k];
        
        /* Add: c = a + b */
        t[2][k] = get_time();
        #pragma omp parallel for schedule(static)
        for (long long i = 0; i < N; i++) c[i] = a[i] + b[i];
        t[2][k] = get_time() - t[2][k];
        
        /* Triad: a = b + scalar * c */
        t[3][k] = get_time();
        #pragma omp parallel for schedule(static)
        for (long long i = 0; i < N; i++) a[i] = b[i] + scalar * c[i];
        t[3][k] = get_time() - t[3][k];
    }
    
    for (int j = 0; j < 4; j++) {
        mintime[j] = DBL_MAX;
        for (int k = 1; k < NTIMES; k++)
            if (t[j][k] < mintime[j]) mintime[j] = t[j][k];
    }
    
    const char *keys[] = { "copy", "scale", "add", "triad" };
    for (int j = 0; j < 4; j++) {
        double bw = 1.0e-06 * bytes[j] / mintime[j];
        printf("stream_cpu_%s_mbs=%.1f\n", keys[j], bw);
    }
    
    /* Summary: Triad is the headline number */
    printf("stream_cpu_triad_peak_mbs=%.1f\n", 1.0e-06 * bytes[3] / mintime[3]);
    
    return 0;
}
