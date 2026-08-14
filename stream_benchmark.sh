#!/bin/bash
#
# STREAM Memory-Bandwidth Benchmark — CPU (OpenMP) + NVIDIA GPU (CUDA)
#
# Measures sustained memory bandwidth using the classic STREAM Triad kernel
# (Copy / Scale / Add / Triad) on every allocated node, for both host
# DRAM and per-GPU HBM/GDDR.
#
#SBATCH --job-name=stream-bm
#SBATCH --time=00:30:00
#SBATCH --exclusive
#SBATCH --export=ALL

set -Eeuo pipefail

hr() { printf '%*s\n' 80 | tr ' ' '='; }

ON_ERR() {
  echo "ERR: Job ${SLURM_JOB_ID:-?} failed at line ${BASH_LINENO[0]:-?} (cmd: ${BASH_COMMAND:-?})" >&2
}
trap ON_ERR ERR

OUT_DIR="${REMOTE_DIR:-${SLURM_SUBMIT_DIR:-$PWD}}"
RAW_LOG="${OUT_DIR}/stream_raw_${SLURM_JOB_ID}.log"
SUMMARY="${OUT_DIR}/stream_${SLURM_JOB_ID}.txt"

mkdir -p "${OUT_DIR}"
: > "${RAW_LOG}"

BATCH_HOST="$(scontrol show job ${SLURM_JOB_ID} | sed -n 's/.*BatchHost=\([^ ]*\).*/\1/p')"
: "${BATCH_HOST:?Failed to detect BatchHost}"

have() { command -v "$1" &>/dev/null; }
ttl_run() { local t="$1"; shift; if have timeout; then timeout --preserve-status "${t}" "$@"; else "$@"; fi; }

emit_section() {
  local node="$1"; shift
  local section="$1"; shift
  echo "<<<BEGIN_NODE ${node}>>>"
  echo "SECTION=${section}"
  cat
  echo "<<<END_NODE ${node}>>>"
}

# ── Write CPU STREAM C source to shared dir ───────────────────────────────
cat > "${OUT_DIR}/stream_cpu.c" << 'STREAM_C_EOF'
/*
 * STREAM Benchmark — host DRAM bandwidth (OpenMP)
 * Kernels: Copy, Scale, Add, Triad
 * Reports best-of-10 bandwidth in MB/s for each kernel.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <float.h>
#include <omp.h>

#define STREAM_ARRAY_SIZE  80000000LL
#define NTIMES             10
#define SCALAR             3.0

static double a[STREAM_ARRAY_SIZE], b[STREAM_ARRAY_SIZE], c[STREAM_ARRAY_SIZE];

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

    /* Initialise arrays — first-touch with OpenMP for NUMA locality */
    #pragma omp parallel for schedule(static)
    for (long long i = 0; i < N; i++) {
        a[i] = 1.0; b[i] = 2.0; c[i] = 0.0;
    }

    /* Warmup pass (excluded from timing) */
    #pragma omp parallel for schedule(static)
    for (long long i = 0; i < N; i++) c[i] = a[i];

    for (int k = 0; k < NTIMES; k++) {

        /* Copy: c = a */
        t[0][k] = omp_get_wtime();
        #pragma omp parallel for schedule(static)
        for (long long i = 0; i < N; i++) c[i] = a[i];
        t[0][k] = omp_get_wtime() - t[0][k];

        /* Scale: b = scalar * c */
        t[1][k] = omp_get_wtime();
        #pragma omp parallel for schedule(static)
        for (long long i = 0; i < N; i++) b[i] = scalar * c[i];
        t[1][k] = omp_get_wtime() - t[1][k];

        /* Add: c = a + b */
        t[2][k] = omp_get_wtime();
        #pragma omp parallel for schedule(static)
        for (long long i = 0; i < N; i++) c[i] = a[i] + b[i];
        t[2][k] = omp_get_wtime() - t[2][k];

        /* Triad: a = b + scalar * c */
        t[3][k] = omp_get_wtime();
        #pragma omp parallel for schedule(static)
        for (long long i = 0; i < N; i++) a[i] = b[i] + scalar * c[i];
        t[3][k] = omp_get_wtime() - t[3][k];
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
    printf("stream_cpu_triad_peak_mbs=%.1f\n",
           1.0e-06 * bytes[3] / mintime[3]);
    return 0;
}
STREAM_C_EOF

# ── Write GPU STREAM CUDA source to shared dir ────────────────────────────
cat > "${OUT_DIR}/stream_gpu.cu" << 'STREAM_CU_EOF'
/*
 * GPU STREAM Benchmark — NVIDIA HBM / GDDR bandwidth (CUDA)
 * Kernels: Copy, Scale, Add, Triad
 * Reports best-of-10 bandwidth in GB/s for each kernel.
 *
 * Array size: 64 M doubles = 512 MB per array (1.5 GB total).
 * Falls back to 16 M on OOM.
 */
#include <stdio.h>
#include <stdlib.h>
#include <float.h>
#include <cuda_runtime.h>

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

static void check(cudaError_t e, const char* msg) {
    if (e != cudaSuccess) {
        fprintf(stderr, "CUDA error at %s: %s\n", msg, cudaGetErrorString(e));
        exit(1);
    }
}

int main(void) {
    int dev = 0;
    cudaGetDevice(&dev);
    cudaDeviceProp prop;
    check(cudaGetDeviceProperties(&prop, dev), "getDeviceProperties");

    printf("gpu_name=%s\n", prop.name);
    printf("gpu_vram_mb=%lld\n", (long long)(prop.totalGlobalMem / (1024*1024)));
    printf("gpu_sm_count=%d\n", prop.multiProcessorCount);
    printf("gpu_clock_mhz=%d\n", prop.clockRate / 1000);
    printf("gpu_mem_clock_mhz=%d\n", prop.memoryClockRate / 1000);
    printf("gpu_mem_bus_bits=%d\n", prop.memoryBusWidth);

    /* Choose array size: try 64M, fall back to 16M */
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
        check(cudaMalloc(&da, N*sizeof(double)), "malloc_a_fallback");
        check(cudaMalloc(&db, N*sizeof(double)), "malloc_b_fallback");
        check(cudaMalloc(&dc, N*sizeof(double)), "malloc_c_fallback");
    }
    printf("gpu_array_nelems=%lld\n", N);

    /* Initialise */
    check(cudaMemset(da, 0, N*sizeof(double)), "memset_a");
    check(cudaMemset(db, 0, N*sizeof(double)), "memset_b");
    check(cudaMemset(dc, 0, N*sizeof(double)), "memset_c");

    long long blocks = (N + THREADS - 1) / THREADS;
    double scalar = 3.0;
    double bytes[4] = {
        2.0*sizeof(double)*N, 2.0*sizeof(double)*N,
        3.0*sizeof(double)*N, 3.0*sizeof(double)*N,
    };
    double mintime[4] = {DBL_MAX, DBL_MAX, DBL_MAX, DBL_MAX};

    cudaEvent_t t0, t1;
    check(cudaEventCreate(&t0), "evCreate0");
    check(cudaEventCreate(&t1), "evCreate1");

    /* Warmup */
    k_copy<<<blocks, THREADS>>>(da, db, N);
    cudaDeviceSynchronize();

    for (int k = 0; k < NTIMES; k++) {
        float ms;
#define TIME_KERNEL(idx, launch)                          \
        cudaEventRecord(t0);                              \
        launch;                                           \
        cudaEventRecord(t1);                              \
        cudaEventSynchronize(t1);                         \
        cudaEventElapsedTime(&ms, t0, t1);                \
        if (ms/1000.0 < mintime[idx]) mintime[idx] = ms/1000.0;

        TIME_KERNEL(0, k_copy <<<blocks,THREADS>>>(da, db, N));
        TIME_KERNEL(1, k_scale<<<blocks,THREADS>>>(da, db, scalar, N));
        TIME_KERNEL(2, k_add  <<<blocks,THREADS>>>(da, db, dc, N));
        TIME_KERNEL(3, k_triad<<<blocks,THREADS>>>(da, db, dc, scalar, N));
#undef TIME_KERNEL
    }

    const char *keys[] = { "copy", "scale", "add", "triad" };
    for (int j = 0; j < 4; j++) {
        double bw = 1.0e-09 * bytes[j] / mintime[j];
        printf("gpu_stream_%s_gbps=%.2f\n", keys[j], bw);
    }
    printf("gpu_stream_triad_peak_gbps=%.2f\n",
           1.0e-09 * bytes[3] / mintime[3]);

    cudaEventDestroy(t0);
    cudaEventDestroy(t1);
    cudaFree(da); cudaFree(db); cudaFree(dc);
    return 0;
}
STREAM_CU_EOF

# ── Per-node benchmark function ───────────────────────────────────────────
stream_node() {
    local host="${SLURMD_NODENAME:-$(hostname -s)}"
    local tmpd
    tmpd=$(mktemp -d /tmp/stream_bm_XXXXXX)
    trap "rm -rf ${tmpd}" EXIT

    # ── Write CPU STREAM C source locally on this node ───────────────────
    cat > "${tmpd}/stream_cpu.c" << 'STREAM_C_LOCAL'
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <float.h>
#include <omp.h>
#define STREAM_ARRAY_SIZE  80000000LL
#define NTIMES             10
#define SCALAR             3.0
static double a[STREAM_ARRAY_SIZE], b[STREAM_ARRAY_SIZE], c[STREAM_ARRAY_SIZE];
int main(void) {
    long long N = STREAM_ARRAY_SIZE;
    double scalar = SCALAR;
    double t[4][NTIMES];
    double mintime[4], bytes[4];
    bytes[0] = 2.0 * sizeof(double) * N;
    bytes[1] = 2.0 * sizeof(double) * N;
    bytes[2] = 3.0 * sizeof(double) * N;
    bytes[3] = 3.0 * sizeof(double) * N;
    int nthreads = 1;
    #pragma omp parallel
    {
        #pragma omp single
        nthreads = omp_get_num_threads();
    }
    printf("stream_omp_threads=%d\n", nthreads);
    printf("stream_array_size=%lld\n", N);
    printf("stream_total_bytes=%lld\n", (long long)(3 * N * sizeof(double)));
    #pragma omp parallel for schedule(static)
    for (long long i = 0; i < N; i++) { a[i] = 1.0; b[i] = 2.0; c[i] = 0.0; }
    #pragma omp parallel for schedule(static)
    for (long long i = 0; i < N; i++) c[i] = a[i];
    for (int k = 0; k < NTIMES; k++) {
        t[0][k] = omp_get_wtime();
        #pragma omp parallel for schedule(static)
        for (long long i = 0; i < N; i++) c[i] = a[i];
        t[0][k] = omp_get_wtime() - t[0][k];
        t[1][k] = omp_get_wtime();
        #pragma omp parallel for schedule(static)
        for (long long i = 0; i < N; i++) b[i] = scalar * c[i];
        t[1][k] = omp_get_wtime() - t[1][k];
        t[2][k] = omp_get_wtime();
        #pragma omp parallel for schedule(static)
        for (long long i = 0; i < N; i++) c[i] = a[i] + b[i];
        t[2][k] = omp_get_wtime() - t[2][k];
        t[3][k] = omp_get_wtime();
        #pragma omp parallel for schedule(static)
        for (long long i = 0; i < N; i++) a[i] = b[i] + scalar * c[i];
        t[3][k] = omp_get_wtime() - t[3][k];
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
    printf("stream_cpu_triad_peak_mbs=%.1f\n", 1.0e-06 * bytes[3] / mintime[3]);
    return 0;
}
STREAM_C_LOCAL

    # ── Write GPU STREAM CUDA source locally on this node ────────────────
    cat > "${tmpd}/stream_gpu.cu" << 'STREAM_CU_LOCAL'
#include <stdio.h>
#include <stdlib.h>
#include <float.h>
#include <cuda_runtime.h>
#define NTIMES        10
#define THREADS       256
#define ARRAY_LARGE   67108864LL
#define ARRAY_SMALL   16777216LL
__global__ void k_copy(double* __restrict__ a, const double* __restrict__ b, long long N)
    { long long i = (long long)blockIdx.x * THREADS + threadIdx.x; if (i < N) a[i] = b[i]; }
__global__ void k_scale(double* __restrict__ a, const double* __restrict__ b, double sc, long long N)
    { long long i = (long long)blockIdx.x * THREADS + threadIdx.x; if (i < N) a[i] = sc * b[i]; }
__global__ void k_add(double* __restrict__ a, const double* __restrict__ b, const double* __restrict__ c, long long N)
    { long long i = (long long)blockIdx.x * THREADS + threadIdx.x; if (i < N) a[i] = b[i] + c[i]; }
__global__ void k_triad(double* __restrict__ a, const double* __restrict__ b, const double* __restrict__ c, double sc, long long N)
    { long long i = (long long)blockIdx.x * THREADS + threadIdx.x; if (i < N) a[i] = b[i] + sc * c[i]; }
static void chk(cudaError_t e, const char* m)
    { if (e != cudaSuccess) { fprintf(stderr, "CUDA %s: %s\n", m, cudaGetErrorString(e)); exit(1); } }
int main(void) {
    int dev = 0; cudaGetDevice(&dev);
    cudaDeviceProp prop;
    chk(cudaGetDeviceProperties(&prop, dev), "getDevProp");
    printf("gpu_name=%s\n", prop.name);
    printf("gpu_vram_mb=%lld\n", (long long)(prop.totalGlobalMem/(1024*1024)));
    printf("gpu_sm_count=%d\n", prop.multiProcessorCount);
    long long N = ARRAY_LARGE;
    double *da=NULL, *db=NULL, *dc=NULL;
    int oom = (cudaMalloc(&da,N*sizeof(double))!=cudaSuccess ||
               cudaMalloc(&db,N*sizeof(double))!=cudaSuccess ||
               cudaMalloc(&dc,N*sizeof(double))!=cudaSuccess);
    if (oom) { if(da)cudaFree(da); if(db)cudaFree(db); if(dc)cudaFree(dc);
               N=ARRAY_SMALL;
               chk(cudaMalloc(&da,N*sizeof(double)),"mA");
               chk(cudaMalloc(&db,N*sizeof(double)),"mB");
               chk(cudaMalloc(&dc,N*sizeof(double)),"mC"); }
    printf("gpu_array_nelems=%lld\n", N);
    chk(cudaMemset(da,0,N*sizeof(double)),"msA");
    chk(cudaMemset(db,0,N*sizeof(double)),"msB");
    chk(cudaMemset(dc,0,N*sizeof(double)),"msC");
    long long blocks=(N+THREADS-1)/THREADS;
    double scalar=3.0;
    double bytes[4]={2.*sizeof(double)*N,2.*sizeof(double)*N,3.*sizeof(double)*N,3.*sizeof(double)*N};
    double mintime[4]={DBL_MAX,DBL_MAX,DBL_MAX,DBL_MAX};
    cudaEvent_t t0,t1;
    chk(cudaEventCreate(&t0),"ev0"); chk(cudaEventCreate(&t1),"ev1");
    k_copy<<<blocks,THREADS>>>(da,db,N); cudaDeviceSynchronize();
    for (int k=0;k<NTIMES;k++) {
        float ms;
#define TK(idx,launch) cudaEventRecord(t0); launch; cudaEventRecord(t1); \
        cudaEventSynchronize(t1); cudaEventElapsedTime(&ms,t0,t1); \
        if(ms/1000.<mintime[idx]) mintime[idx]=ms/1000.;
        TK(0,k_copy <<<blocks,THREADS>>>(da,db,N));
        TK(1,k_scale<<<blocks,THREADS>>>(da,db,scalar,N));
        TK(2,k_add  <<<blocks,THREADS>>>(da,db,dc,N));
        TK(3,k_triad<<<blocks,THREADS>>>(da,db,dc,scalar,N));
#undef TK
    }
    const char *keys[]={"copy","scale","add","triad"};
    for(int j=0;j<4;j++) printf("gpu_stream_%s_gbps=%.2f\n",keys[j],1e-9*bytes[j]/mintime[j]);
    printf("gpu_stream_triad_peak_gbps=%.2f\n",1e-9*bytes[3]/mintime[3]);
    cudaEventDestroy(t0); cudaEventDestroy(t1);
    cudaFree(da); cudaFree(db); cudaFree(dc);
    return 0;
}
STREAM_CU_LOCAL

    # ── CPU STREAM ────────────────────────────────────────────────────────
    {
        echo "node=${host}"
        echo "timestamp=$(date -Iseconds)"
        local ncpu; ncpu=$(nproc 2>/dev/null || echo 4)
        echo "cpu_logical_cores=${ncpu}"

        if gcc -O3 -march=native -fopenmp \
               "${tmpd}/stream_cpu.c" \
               -o "${tmpd}/stream_cpu" 2>"${tmpd}/cpu_build.err"; then
            export OMP_NUM_THREADS=${ncpu}
            export GOMP_SPINCOUNT=0
            ttl_run 300 "${tmpd}/stream_cpu" 2>&1 || echo "stream_cpu_error=runtime_failure"
        else
            echo "stream_cpu_error=compile_failed"
            cat "${tmpd}/cpu_build.err" | head -5 | sed 's/^/compile_stderr=/'
        fi
    } | emit_section "${host}" "CPU_STREAM"

    # ── GPU STREAM ────────────────────────────────────────────────────────
    {
        echo "node=${host}"

        # Detect GPUs
        local gpu_count=0
        if have nvidia-smi; then
            gpu_count=$(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | wc -l || echo 0)
        fi
        echo "gpu_count=${gpu_count}"

        if [ "${gpu_count}" -gt 0 ]; then
            # Collect per-GPU metadata from nvidia-smi
            while IFS=',' read -r idx gname mem_total drv cuda_ver; do
                idx="${idx// /}"; gname="${gname## }"; gname="${gname%% }"
                mem_total="${mem_total## }"; mem_total="${mem_total%% }"
                drv="${drv## }"; drv="${drv%% }"
                cuda_ver="${cuda_ver## }"; cuda_ver="${cuda_ver%% }"
                echo "gpu_${idx}_name=${gname}"
                echo "gpu_${idx}_mem_total_mib=${mem_total%% *}"
                echo "gpu_${idx}_driver=${drv}"
                echo "gpu_${idx}_cuda_runtime=${cuda_ver}"
            done < <(nvidia-smi \
                --query-gpu=index,name,memory.total,driver_version,cuda_version \
                --format=csv,noheader 2>/dev/null || true)

            # Try to find nvcc (check PATH, then common CUDA prefix paths)
            local nvcc_bin=""
            if have nvcc; then
                nvcc_bin="nvcc"
            else
                for pfx in /usr/local/cuda/bin /usr/local/cuda-*/bin \
                           /opt/cuda/bin /opt/cuda-*/bin; do
                    if [ -x "${pfx}/nvcc" ]; then
                        nvcc_bin="${pfx}/nvcc"
                        break
                    fi
                done
                # Try environment modules as last resort
                if [ -z "${nvcc_bin}" ] && have module; then
                    for mname in cuda cuda/12.4 cuda/12.2 cuda/12.0 \
                                 cuda/11.8 cuda/11.7 cuda/11.6; do
                        module load "${mname}" 2>/dev/null || true
                        if have nvcc; then nvcc_bin="nvcc"; break; fi
                    done
                fi
            fi

            if [ -n "${nvcc_bin}" ]; then
                echo "nvcc_path=$(which ${nvcc_bin} 2>/dev/null || echo ${nvcc_bin})"
                echo "nvcc_version=$(${nvcc_bin} --version 2>&1 | grep -o 'release [^,]*' | head -1 || echo unknown)"

                local nvcc_arch_flags=""
                # Detect compute capability and set architecture flag
                local cc
                cc=$(python3 -c "
import subprocess, re, sys
try:
    out = subprocess.check_output(['nvidia-smi','--query-gpu=compute_cap','--format=csv,noheader'],
                                   stderr=subprocess.DEVNULL, text=True).split()[0]
    major, minor = out.strip().split('.')
    print(f'-gencode arch=compute_{major}{minor},code=sm_{major}{minor}')
except Exception:
    print('')
" 2>/dev/null || echo "")
                [ -n "${cc}" ] && nvcc_arch_flags="${cc}"

                if ${nvcc_bin} -O3 ${nvcc_arch_flags} \
                       "${tmpd}/stream_gpu.cu" \
                       -o "${tmpd}/stream_gpu" 2>"${tmpd}/gpu_build.err"; then
                    # Run benchmark once per GPU
                    for gpu_idx in $(seq 0 $((gpu_count - 1))); do
                        echo "--- GPU ${gpu_idx} ---"
                        echo "gpu_bench_index=${gpu_idx}"
                        CUDA_VISIBLE_DEVICES="${gpu_idx}" \
                            ttl_run 120 "${tmpd}/stream_gpu" 2>&1 \
                            | sed "s/^gpu_/gpu_${gpu_idx}_/" \
                            || echo "gpu_${gpu_idx}_error=runtime_failure"
                    done
                else
                    echo "gpu_stream_error=compile_failed"
                    cat "${tmpd}/gpu_build.err" | head -10 | sed 's/^/compile_stderr=/'
                fi
            else
                echo "gpu_stream_error=nvcc_not_found"
                echo "gpu_note=install_cuda_toolkit_or_load_module"
                # Still report nvidia-smi stats
                nvidia-smi --query-gpu=index,name,memory.total,memory.used,utilization.gpu \
                    --format=csv,noheader 2>/dev/null \
                    | while IFS=',' read -r idx gname mtot mused util; do
                        idx="${idx// /}"
                        echo "gpu_${idx}_smi_mem_total=${mtot## }"
                        echo "gpu_${idx}_smi_util_pct=${util## }"
                    done || true
            fi
        else
            echo "gpu_stream_note=no_nvidia_gpu_detected"
        fi
    } | emit_section "${host}" "GPU_STREAM"

    # ── System snapshot after benchmark ──────────────────────────────────
    {
        echo "node=${host}"
        echo "loadavg=$(awk '{print $1,$2,$3}' /proc/loadavg 2>/dev/null)"
        echo "mem_free_kb=$(awk '/MemFree/ {print $2}' /proc/meminfo 2>/dev/null)"
        echo "mem_avail_kb=$(awk '/MemAvailable/ {print $2}' /proc/meminfo 2>/dev/null)"
        if have nvidia-smi; then
            nvidia-smi --query-gpu=index,temperature.gpu,power.draw,memory.used \
                --format=csv,noheader 2>/dev/null \
                | while IFS=',' read -r idx temp pwr mused; do
                    idx="${idx// /}"
                    echo "gpu_${idx}_temp_c=${temp## }"
                    echo "gpu_${idx}_power_w=${pwr## }"
                done || true
        fi
    } | emit_section "${host}" "POST_STREAM"
}

# ── Run across all allocated nodes ────────────────────────────────────────
hr
echo "STREAM Benchmark Job: ${SLURM_JOB_ID}  Partition: ${SLURM_JOB_PARTITION}  BatchHost: ${BATCH_HOST}"
echo "Nodes:"
scontrol show hostnames "${SLURM_NODELIST}" || true
hr

export OUT_DIR

SRUN_RC=0
if ! srun --ntasks-per-node=1 \
          --kill-on-bad-exit=1 \
          bash -lc "$(declare -f have ttl_run emit_section stream_node); \
                    export OUT_DIR='${OUT_DIR}'; export REMOTE_DIR='${OUT_DIR}'; \
                    stream_node 2>&1 | sed \"s|^|NODEPREFIX:\$(hostname -s):|\"" \
  | tee -a "${RAW_LOG}.tagged"; then
    SRUN_RC=$?
    echo "WARNING: srun returned ${SRUN_RC}" >&2
fi

# De-interleave node output into a clean sequential log
python3 - "${RAW_LOG}.tagged" "${RAW_LOG}" << 'PY_EOF'
import sys, re
from collections import defaultdict, OrderedDict
tagged, out = sys.argv[1], sys.argv[2]
node_lines = OrderedDict()
with open(tagged, 'r', errors='replace') as f:
    for line in f:
        m = re.match(r'^NODEPREFIX:([^:]+):(.*)', line.rstrip('\n'))
        if m:
            node = m.group(1)
            node_lines.setdefault(node, []).append(m.group(2))
with open(out, 'w') as fout:
    for node, lines in node_lines.items():
        for ln in lines:
            fout.write(ln + '\n')
print(f'De-interleaved {len(node_lines)} node(s) -> {out}')
PY_EOF

# Fallback if python3 step failed
if [ ! -s "${RAW_LOG}" ] && [ -s "${RAW_LOG}.tagged" ]; then
    sed 's/^NODEPREFIX:[^:]*://' "${RAW_LOG}.tagged" > "${RAW_LOG}"
fi

# Source files are local to each node's /tmp (cleaned up by trap in stream_node)

# Build summary
{
    echo "STREAM Benchmark Summary — Job ${SLURM_JOB_ID}"
    echo "BatchHost : ${BATCH_HOST}"
    echo "Raw Log   : ${RAW_LOG}"
    hr
    echo "Nodes tested: $(scontrol show hostnames ${SLURM_NODELIST} | wc -l)"
    echo "srun exit code: ${SRUN_RC}"
    hr
    if [ -s "${RAW_LOG}" ]; then
        grep -E "stream_cpu_triad_peak|stream_cpu_copy|gpu_stream_triad_peak|gpu_count" \
             "${RAW_LOG}" || true
    fi
} | tee "${SUMMARY}"

echo "STREAM:END"
