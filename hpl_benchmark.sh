#!/bin/bash
#SBATCH --job-name=hpl-bm
#SBATCH --time=00:30:00
#SBATCH --exclusive
#SBATCH --export=ALL

set -Eeuo pipefail

hr() { printf '%*s\n' 80 | tr ' ' '='; }

OUT_DIR="${REMOTE_DIR:-${SLURM_SUBMIT_DIR:-$PWD}}"
RAW_LOG="${OUT_DIR}/hpl_raw_${SLURM_JOB_ID}.log"

mkdir -p "${OUT_DIR}"
: > "${RAW_LOG}"

BATCH_HOST="$(scontrol show job ${SLURM_JOB_ID} | sed -n 's/.*BatchHost=\([^ ]*\).*/\1/p')"
: "${BATCH_HOST:?Failed to detect BatchHost}"

emit_section() {
    local node="$1"; shift
    local section="$1"; shift
    echo "<<<BEGIN_NODE ${node}>>>"
    echo "SECTION=${section}"
    cat
    echo "<<<END_NODE ${node}>>>"
}

# ── Per-node C DGEMM benchmark (no external libs needed) ──────────────────
hpl_node() {
    local host="${SLURMD_NODENAME:-$(hostname -s)}"
    local tmpd
    tmpd=$(mktemp -d /tmp/hpl_bm_XXXXXX)
    trap "rm -rf ${tmpd}" EXIT

    # Write DGEMM C source locally on this node
    cat > "${tmpd}/dgemm.c" << 'DGEMM_C_EOF'
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <time.h>
#include <omp.h>

static double wall_time(void) { return omp_get_wtime(); }

int main(int argc, char *argv[]) {
    long N = (argc > 1) ? atol(argv[1]) : 2048;
    long mem_kb = (argc > 2) ? atol(argv[2]) : 0;

    /* Cap N so we use at most 20% RAM (3 matrices of N*N doubles) */
    if (mem_kb > 0) {
        long max_n = (long)sqrt((double)(mem_kb * 1024 / 8) * 0.20 / 3.0);
        if (max_n < 512)  max_n = 512;
        if (max_n > 8192) max_n = 8192;
        if (N > max_n) N = max_n;
        /* Round down to multiple of 64 */
        N = (N / 64) * 64;
        if (N < 64) N = 64;
    }

    printf("n=%ld\n", N);
    printf("mem_kb=%ld\n", mem_kb);

    double *A = (double*)malloc(N * N * sizeof(double));
    double *B = (double*)malloc(N * N * sizeof(double));
    double *C = (double*)calloc(N * N, sizeof(double));
    if (!A || !B || !C) {
        printf("hpl_error=malloc_failed_N%ld\n", N);
        printf("gflops=0\n");
        printf("elapsed_sec=0\n");
        return 1;
    }

    /* Initialise */
    #pragma omp parallel for schedule(static)
    for (long i = 0; i < N * N; i++) {
        A[i] = (double)(i % 997 + 1) / 997.0;
        B[i] = (double)(i % 991 + 1) / 991.0;
    }

    /* Warm-up with small block */
    long W = (N > 256) ? 256 : N;
    for (long i = 0; i < W; i++)
        for (long k = 0; k < W; k++) {
            double aik = A[i*N+k];
            #pragma omp simd
            for (long j = 0; j < W; j++)
                C[i*N+j] += aik * B[k*N+j];
        }
    memset(C, 0, N * N * sizeof(double));

    /* Timed DGEMM: C = A * B */
    double t0 = wall_time();
    #pragma omp parallel for schedule(static)
    for (long i = 0; i < N; i++)
        for (long k = 0; k < N; k++) {
            double aik = A[i*N+k];
            #pragma omp simd
            for (long j = 0; j < N; j++)
                C[i*N+j] += aik * B[k*N+j];
        }
    double elapsed = wall_time() - t0;

    double gflops = 2.0 * (double)N * (double)N * (double)N / elapsed / 1e9;
    printf("gflops=%.3f\n", gflops);
    printf("elapsed_sec=%.3f\n", elapsed);
    printf("checksum=%.6f\n", C[0] + C[N*N-1]);  /* prevent dead-code elim */

    free(A); free(B); free(C);
    return 0;
}
DGEMM_C_EOF

    {
        echo "node=${host}"
        echo "timestamp=$(date -Iseconds)"
        local mem_kb
        mem_kb=$(awk '/MemTotal/ {print $2}' /proc/meminfo 2>/dev/null || echo 8388608)
        local ncpu
        ncpu=$(nproc 2>/dev/null || echo 4)
        echo "mem_kb=${mem_kb}"
        echo "ncpu=${ncpu}"

        if gcc -O3 -march=native -fopenmp -lm \
               "${tmpd}/dgemm.c" \
               -o "${tmpd}/dgemm" 2>"${tmpd}/build.err"; then
            export OMP_NUM_THREADS=${ncpu}
            export GOMP_SPINCOUNT=0
            timeout 300 "${tmpd}/dgemm" 2048 "${mem_kb}" 2>&1 \
                || echo "hpl_error=runtime_failure"
        else
            echo "hpl_error=compile_failed"
            head -5 "${tmpd}/build.err" | sed 's/^/compile_stderr=/'
        fi
    } | emit_section "${host}" "HPL_RUN"
}

# ── Run across all allocated nodes ────────────────────────────────────────
hr
echo "HPL Benchmark Job: ${SLURM_JOB_ID}  Partition: ${SLURM_JOB_PARTITION}  BatchHost: ${BATCH_HOST}"
echo "Nodes:"
scontrol show hostnames "${SLURM_NODELIST}" || true
hr

export OUT_DIR

SRUN_RC=0
if ! srun --ntasks-per-node=1 \
          --kill-on-bad-exit=0 \
          bash -lc "$(declare -f emit_section hpl_node); \
                    export OUT_DIR='${OUT_DIR}'; \
                    hpl_node 2>&1 | sed \"s|^|NODEPREFIX:\$(hostname -s):|\"" \
  | tee -a "${RAW_LOG}.tagged"; then
    SRUN_RC=$?
    echo "WARNING: srun returned ${SRUN_RC}" >&2
fi

# De-interleave tagged output
python3 - "${RAW_LOG}.tagged" "${RAW_LOG}" << 'PY_EOF'
import sys, re
from collections import OrderedDict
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
print(f'De-interleaved {len(node_lines)} node(s) -> {out}', flush=True)
PY_EOF

{
    echo "HPL Benchmark Summary — Job ${SLURM_JOB_ID}"
    echo "BatchHost : ${BATCH_HOST}"
    hr
    if [ -s "${RAW_LOG}" ]; then
        grep -E "^gflops=|^hpl_error=|^node=" "${RAW_LOG}" || true
    fi
} | tee "${OUT_DIR}/hpl_${SLURM_JOB_ID}.txt"

echo "HPL:END"
