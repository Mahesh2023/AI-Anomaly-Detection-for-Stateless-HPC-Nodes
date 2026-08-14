"""
Tests for Belton-inspired benchmark enhancements.

Covers:
  benchmarks.nvidia_common — Apptainer support, RoCE env helpers
  benchmarks.nvidia_hpl    — GB200 config, builtin .dat, CPU-HPL NUMA affinity
  benchmarks.nvidia_sanity — Sanity check parser and runner
  benchmarks.runner        — Updated BenchmarkType enum
"""
from __future__ import annotations

import textwrap
from unittest.mock import patch

import pytest

# ═══════════════════════════════════════════════════════════════════════════
# RoCE / RDMA environment helpers (nvidia_common)
# ═══════════════════════════════════════════════════════════════════════════

class TestBuildRoceEnv:
    """Tests for benchmarks.nvidia_common.build_roce_env."""

    def test_default_env(self):
        from benchmarks.nvidia_common import build_roce_env
        env = build_roce_env()
        assert env["UCX_NET_DEVICES"] == "mlx5_1:1"
        assert env["NCCL_IB_HCA"] == "mlx5_1"
        assert env["NVSHMEM_IB_DEVICES"] == "mlx5_1"
        assert env["CUDA_VISIBLE_DEVICES"] == "0,1,2,3"
        assert env["UCX_TLS"] == "rc_mlx5,dc_mlx5,ud_mlx5,sm,self,cuda_copy,cuda_ipc"

    def test_custom_ib_device(self):
        from benchmarks.nvidia_common import build_roce_env
        env = build_roce_env(ib_device="mlx5_3")
        assert env["UCX_NET_DEVICES"] == "mlx5_3:1"
        assert env["NCCL_IB_HCA"] == "mlx5_3"
        assert env["NVSHMEM_IB_DEVICES"] == "mlx5_3"

    def test_custom_gid_index(self):
        from benchmarks.nvidia_common import build_roce_env
        env = build_roce_env(gid_index=2)
        assert env["UCX_IB_GID_INDEX"] == "2"
        assert env["NCCL_IB_GID_INDEX"] == "2"
        assert env["NVSHMEM_IB_GID_INDEX"] == "2"

    def test_custom_gpu_devices(self):
        from benchmarks.nvidia_common import build_roce_env
        env = build_roce_env(gpu_devices="0,1")
        assert env["CUDA_VISIBLE_DEVICES"] == "0,1"

    def test_overrides_trump_defaults(self):
        from benchmarks.nvidia_common import build_roce_env
        env = build_roce_env(overrides={"UCX_LOG_LEVEL": "warn", "CUSTOM_VAR": "x"})
        assert env["UCX_LOG_LEVEL"] == "warn"
        assert env["CUSTOM_VAR"] == "x"

    def test_ib_device_plus_overrides(self):
        from benchmarks.nvidia_common import build_roce_env
        env = build_roce_env(ib_device="mlx5_0", overrides={"NCCL_IB_HCA": "mlx5_99"})
        # Override wins over ib_device convenience
        assert env["NCCL_IB_HCA"] == "mlx5_99"
        assert env["UCX_NET_DEVICES"] == "mlx5_0:1"


class TestFormatEnvExports:
    """Tests for benchmarks.nvidia_common.format_env_exports."""

    def test_basic_format(self):
        from benchmarks.nvidia_common import format_env_exports
        result = format_env_exports({"FOO": "bar", "BAZ": "123"})
        assert 'export BAZ="123"' in result
        assert 'export FOO="bar"' in result

    def test_sorted_output(self):
        from benchmarks.nvidia_common import format_env_exports
        result = format_env_exports({"ZZZ": "1", "AAA": "2"})
        lines = result.strip().split("\n")
        assert lines[0].startswith('export AAA=')
        assert lines[1].startswith('export ZZZ=')

    def test_empty_dict(self):
        from benchmarks.nvidia_common import format_env_exports
        assert format_env_exports({}) == ""


# ═══════════════════════════════════════════════════════════════════════════
# Apptainer container runtime support (nvidia_common)
# ═══════════════════════════════════════════════════════════════════════════

class TestBuildSrunPrefixApptainer:
    """Tests for build_srun_prefix with Apptainer/Singularity support."""

    def test_apptainer_runtime(self):
        from benchmarks.nvidia_common import build_srun_prefix
        result = build_srun_prefix(
            nodes=1, ntasks_per_node=1, gpus_per_node=4,
            container_image="/path/to/image.sif",
            container_runtime="apptainer",
        )
        assert "apptainer exec --nv" in result
        assert "/path/to/image.sif" in result
        assert "--container-image" not in result

    def test_singularity_runtime(self):
        from benchmarks.nvidia_common import build_srun_prefix
        result = build_srun_prefix(
            nodes=1, gpus_per_node=4,
            container_image="/images/bench.sif",
            container_runtime="singularity",
        )
        assert "singularity exec --nv" in result
        assert "/images/bench.sif" in result

    def test_apptainer_bind_mounts(self):
        from benchmarks.nvidia_common import build_srun_prefix
        result = build_srun_prefix(
            nodes=1, gpus_per_node=4,
            container_image="/img.sif",
            container_runtime="apptainer",
            bind_mounts=["/share_omnia:/share_omnia", "/data:/data"],
        )
        assert "-B /share_omnia:/share_omnia" in result
        assert "-B /data:/data" in result

    def test_enroot_fallback(self):
        from benchmarks.nvidia_common import build_srun_prefix
        result = build_srun_prefix(
            nodes=1, gpus_per_node=4,
            container_image="nvcr.io/nvidia/hpc-benchmarks:25.02",
        )
        # Default: pyxis-style
        assert "--container-image=nvcr.io/nvidia/hpc-benchmarks:25.02" in result
        assert "apptainer" not in result

    def test_gres_gpu_flag(self):
        from benchmarks.nvidia_common import build_srun_prefix
        result = build_srun_prefix(nodes=1, gpus_per_node=4)
        assert "--gres=gpu:4" in result

    def test_mpi_pmix(self):
        from benchmarks.nvidia_common import build_srun_prefix
        result = build_srun_prefix(nodes=1)
        assert "--mpi=pmix" in result

    def test_no_container(self):
        from benchmarks.nvidia_common import build_srun_prefix
        result = build_srun_prefix(nodes=2, ntasks_per_node=4)
        assert "--container-image" not in result
        assert "apptainer" not in result


class TestBuildSbatchScriptApptainer:
    """Tests for build_sbatch_script with Apptainer and RoCE support."""

    def test_apptainer_no_container_image_directive(self):
        from benchmarks.nvidia_common import build_sbatch_script
        with patch("benchmarks.nvidia_common.get_default_partition", return_value="gpu"):
            script = build_sbatch_script(
                "test", 1, 4, "echo hello",
                container_image="/img.sif",
                container_runtime="apptainer",
            )
            assert "#SBATCH --container-image" not in script
            assert "echo hello" in script

    def test_enroot_has_container_image_directive(self):
        from benchmarks.nvidia_common import build_sbatch_script
        with patch("benchmarks.nvidia_common.get_default_partition", return_value="gpu"):
            script = build_sbatch_script(
                "test", 1, 4, "echo hello",
                container_image="nvcr.io/test:latest",
            )
            assert "#SBATCH --container-image=nvcr.io/test:latest" in script

    def test_roce_env_true(self):
        from benchmarks.nvidia_common import build_sbatch_script
        with patch("benchmarks.nvidia_common.get_default_partition", return_value="gpu"):
            script = build_sbatch_script(
                "test", 1, 1, "cmd", roce_env=True,
            )
            assert "RoCE / RDMA environment" in script
            assert "UCX_NET_DEVICES" in script
            assert "NCCL_IB_HCA" in script
            assert "NVSHMEM_IB_DEVICES" in script

    def test_roce_env_dict_overrides(self):
        from benchmarks.nvidia_common import build_sbatch_script
        with patch("benchmarks.nvidia_common.get_default_partition", return_value="gpu"):
            script = build_sbatch_script(
                "test", 1, 1, "cmd",
                roce_env={"UCX_LOG_LEVEL": "error"},
            )
            assert 'UCX_LOG_LEVEL' in script

    def test_roce_env_false(self):
        from benchmarks.nvidia_common import build_sbatch_script
        with patch("benchmarks.nvidia_common.get_default_partition", return_value="gpu"):
            script = build_sbatch_script("test", 1, 1, "cmd", roce_env=False)
            assert "RoCE / RDMA environment" not in script


class TestDetectContainerRuntimeApptainer:
    """Tests for detect_container_runtime with apptainer detection order."""

    def test_detects_apptainer(self):
        from benchmarks.nvidia_common import detect_container_runtime
        call_count = [0]

        def mock_ssh(cmd, **kwargs):
            call_count[0] += 1
            if "container-image" in cmd:
                return (0, "no", "")
            if "enroot" in cmd:
                return (0, "missing", "")
            if "apptainer" in cmd:
                return (0, "found", "")
            return (0, "missing", "")

        with patch("benchmarks.nvidia_common.run_ssh", side_effect=mock_ssh):
            assert detect_container_runtime() == "apptainer"


# ═══════════════════════════════════════════════════════════════════════════
# NVIDIA HPL — GB200 memory, builtin .dat, CPU-HPL NUMA
# ═══════════════════════════════════════════════════════════════════════════

class TestGpuMemGib:
    """Tests for GPU memory lookup in nvidia_hpl."""

    def test_gb200_memory(self):
        from benchmarks.nvidia_hpl import _guess_gpu_mem_gib
        assert _guess_gpu_mem_gib("aarch64_gb200") == 192.0

    def test_gh200_memory(self):
        from benchmarks.nvidia_hpl import _guess_gpu_mem_gib
        assert _guess_gpu_mem_gib("gh200") == 96.0

    def test_h100_memory(self):
        from benchmarks.nvidia_hpl import _guess_gpu_mem_gib
        assert _guess_gpu_mem_gib("x86_64_h100") == 80.0

    def test_unknown_defaults(self):
        from benchmarks.nvidia_hpl import _guess_gpu_mem_gib
        assert _guess_gpu_mem_gib("unknown_arch") == 80.0


class TestBuiltinDatForArch:
    """Tests for _builtin_dat_for_arch."""

    def test_gb200_has_builtin(self):
        from benchmarks.nvidia_hpl import _builtin_dat_for_arch
        path = _builtin_dat_for_arch("aarch64_gb200", 4)
        assert path is not None
        assert "HPL-B200-4GPUs.dat" in path

    def test_h100_no_builtin(self):
        from benchmarks.nvidia_hpl import _builtin_dat_for_arch
        assert _builtin_dat_for_arch("x86_64_h100", 8) is None

    def test_b200_has_builtin(self):
        from benchmarks.nvidia_hpl import _builtin_dat_for_arch
        path = _builtin_dat_for_arch("b200_test", 4)
        assert path is not None


class TestCpuBlockSize:
    """Tests for CPU-specific block size."""

    def test_cpu_block_size_is_448(self):
        from benchmarks.nvidia_hpl import DEFAULT_CPU_BLOCK_SIZE
        assert DEFAULT_CPU_BLOCK_SIZE == 448

    def test_gpu_block_size_is_512(self):
        from benchmarks.nvidia_hpl import DEFAULT_BLOCK_SIZE
        assert DEFAULT_BLOCK_SIZE == 512


class TestGraceCoresPerSocket:
    """Tests for Grace CPU constants."""

    def test_grace_cores(self):
        from benchmarks.nvidia_hpl import _GRACE_CORES_PER_SOCKET
        assert _GRACE_CORES_PER_SOCKET == 72


class TestHplMxpGb200:
    """Tests for GB200 memory in nvidia_hpl_mxp."""

    def test_gb200_in_mxp(self):
        from benchmarks.nvidia_hpl_mxp import _GPU_MEM_GIB
        assert _GPU_MEM_GIB["gb200"] == 192.0
        assert _GPU_MEM_GIB["b200"] == 192.0

    def test_h200_in_mxp(self):
        from benchmarks.nvidia_hpl_mxp import _GPU_MEM_GIB
        assert _GPU_MEM_GIB["h200"] == 141.0


# ═══════════════════════════════════════════════════════════════════════════
# NVIDIA Sanity — parser tests
# ═══════════════════════════════════════════════════════════════════════════

# Sample output based on real Belton sanity check logs
SAMPLE_SANITY_OUTPUT = textwrap.dedent("""\
    ===== SANITY START (rank=0) 2026-03-09T17:16:53-05:00 =====
    Hostname: snode1.chola.test
    Container: Ubuntu 24.04.3 LTS
    Uname: Linux snode1.chola.test 6.12.0-55.43.1.el10_0.aarch64

    ---- Environment (UCX/NCCL/NVSHMEM/CUDA) ----
    CUDA_VISIBLE_DEVICES=0,1,2,3
    NCCL_DEBUG=INFO
    UCX_NET_DEVICES=mlx5_1:1

    ---- GPU & Driver ----
    GPU 0: NVIDIA GB200 (UUID: GPU-abc123)
    GPU 1: NVIDIA GB200 (UUID: GPU-def456)
    GPU 2: NVIDIA GB200 (UUID: GPU-ghi789)
    GPU 3: NVIDIA GB200 (UUID: GPU-jkl012)
    Driver Version: 580.95.05   CUDA Version: 13.0

    ---- CUDA Toolkit ----
    nvcc: NVIDIA (R) Cuda compiler driver
    Cuda compilation tools, release 13.0, V13.0.76

    ---- UCX ----
    # UCX version: 1.20.0

    ---- NCCL ----
    NCCL SONAME: libnccl.so.2.27.7

    ---- NCCL quick self-test (1 GPU) ----
    # nGPU 1 minBytes 8388608 maxBytes 8388608
    #                      out-of-place                    in-place
    #   size  count   type   redop  root   time   algbw   busbw   error   time   algbw   busbw   error
    8388608     2M   float     sum    -1   0.01  1006.7  1006.7  0e+00   0.00  9295.9  9295.9  0e+00
    # Out of bounds values : 0 OK
    # Avg bus bandwidth : 5151.27

    ---- IB/RDMA Devices (verbs) ----
    hca_id: mlx5_0
    hca_id: mlx5_1
    hca_id: mlx5_2
    hca_id: mlx5_3

    ---- Kernel Modules (host kernel view) ----
    module present (/sys/module): mlx5_core
    module present (/sys/module): mlx5_ib
    module present (/sys/module): ib_uverbs
    module present (/sys/module): nvidia

    ---- PCI view (GPU & Mellanox) ----
    0001:00:00.0 3D controller [0302]: NVIDIA Corporation Device [10de:2900]

    ===== SUMMARY =====
    Sanity checks: OK (no issues detected).
    ===== SANITY END (rank=0) 2026-03-09T17:17:42-05:00 =====
""")

SAMPLE_SANITY_FAILED = textwrap.dedent("""\
    ===== SANITY START (rank=0) 2026-03-09T17:13:42-05:00 =====
    Hostname: snode1.chola.test
    Container: Ubuntu 24.04.3 LTS

    ---- GPU & Driver ----
    nvidia-smi: N/A
    CHECK FAILED: nvidia-smi not found

    ---- NCCL quick self-test (1 GPU) ----
    CHECK FAILED: NCCL quick test failed

    ===== SUMMARY =====
    Sanity checks found 3 issue(s).
    ===== SANITY END (rank=0) 2026-03-09T17:13:50-05:00 =====
""")


class TestParseSanityOutput:
    """Tests for benchmarks.nvidia_sanity.parse_sanity_output."""

    def test_healthy_system(self):
        from benchmarks.nvidia_sanity import parse_sanity_output
        result = parse_sanity_output(SAMPLE_SANITY_OUTPUT)
        assert result["passed"] is True
        assert result["fail_count"] == 0
        assert result["hostname"] == "snode1.chola.test"

    def test_gpu_detection(self):
        from benchmarks.nvidia_sanity import parse_sanity_output
        result = parse_sanity_output(SAMPLE_SANITY_OUTPUT)
        assert result["gpu_count"] == 4
        assert all("NVIDIA GB200" in name for name in result["gpu_names"])

    def test_driver_version(self):
        from benchmarks.nvidia_sanity import parse_sanity_output
        result = parse_sanity_output(SAMPLE_SANITY_OUTPUT)
        assert result["driver_version"] == "580.95.05"

    def test_nccl_version(self):
        from benchmarks.nvidia_sanity import parse_sanity_output
        result = parse_sanity_output(SAMPLE_SANITY_OUTPUT)
        assert result["nccl_version"] is not None
        assert "2.27" in result["nccl_version"]

    def test_nccl_test_passed(self):
        from benchmarks.nvidia_sanity import parse_sanity_output
        result = parse_sanity_output(SAMPLE_SANITY_OUTPUT)
        assert result["nccl_test_passed"] is True

    def test_ib_devices(self):
        from benchmarks.nvidia_sanity import parse_sanity_output
        result = parse_sanity_output(SAMPLE_SANITY_OUTPUT)
        assert len(result["ib_devices"]) == 4
        assert "mlx5_1" in result["ib_devices"]

    def test_kernel_modules(self):
        from benchmarks.nvidia_sanity import parse_sanity_output
        result = parse_sanity_output(SAMPLE_SANITY_OUTPUT)
        assert "mlx5_core" in result["modules_present"]
        assert "nvidia" in result["modules_present"]
        assert "ib_uverbs" in result["modules_present"]

    def test_failed_system(self):
        from benchmarks.nvidia_sanity import parse_sanity_output
        result = parse_sanity_output(SAMPLE_SANITY_FAILED)
        assert result["passed"] is False
        assert result["fail_count"] == 3

    def test_failed_nccl(self):
        from benchmarks.nvidia_sanity import parse_sanity_output
        result = parse_sanity_output(SAMPLE_SANITY_FAILED)
        assert result["nccl_test_passed"] is False

    def test_failed_hostname(self):
        from benchmarks.nvidia_sanity import parse_sanity_output
        result = parse_sanity_output(SAMPLE_SANITY_FAILED)
        assert result["hostname"] == "snode1.chola.test"

    def test_empty_input(self):
        from benchmarks.nvidia_sanity import parse_sanity_output
        result = parse_sanity_output("")
        assert result["passed"] is False
        assert result["gpu_count"] == 0
        assert result["gpu_names"] == []

    def test_raw_output_truncated(self):
        from benchmarks.nvidia_sanity import parse_sanity_output
        long_text = "x" * 10000
        result = parse_sanity_output(long_text)
        assert len(result["raw_output"]) == 3000


class TestRunNvidiaSanity:
    """Tests for benchmarks.nvidia_sanity.run_nvidia_sanity orchestration."""

    def test_sbatch_failure_raises(self):
        from benchmarks.nvidia_sanity import run_nvidia_sanity
        with patch("benchmarks.nvidia_sanity.get_default_partition", return_value="gpu"), \
             patch("benchmarks.nvidia_sanity.get_gpu_count_per_node", return_value=4), \
             patch("benchmarks.nvidia_sanity.upload_sbatch_script", return_value="/remote/s.sh"), \
             patch("benchmarks.nvidia_sanity.submit_and_wait", side_effect=RuntimeError("sbatch failed")), \
             pytest.raises(RuntimeError, match="sbatch failed"):
            run_nvidia_sanity()


# ═══════════════════════════════════════════════════════════════════════════
# BenchmarkType enum updates
# ═══════════════════════════════════════════════════════════════════════════

class TestBenchmarkTypeUpdates:
    """Tests for updated BenchmarkType enum."""

    def test_nvidia_sanity_exists(self):
        from benchmarks.runner import BenchmarkType
        assert BenchmarkType.NVIDIA_SANITY.value == "nvidia_sanity"

    def test_nvidia_hpl_cpu_exists(self):
        from benchmarks.runner import BenchmarkType
        assert BenchmarkType.NVIDIA_HPL_CPU.value == "nvidia_hpl_cpu"

    def test_total_count(self):
        from benchmarks.runner import BenchmarkType
        assert len(BenchmarkType) == 14


# ═══════════════════════════════════════════════════════════════════════════
# NVIDIA HPL output parser (with Belton GB200 real output)
# ═══════════════════════════════════════════════════════════════════════════

SAMPLE_GPU_HPL_OUTPUT = textwrap.dedent("""\
    ================================================================================
    HPL-NVIDIA 25.9.0  -- NVIDIA accelerated HPL benchmark -- NVIDIA
    ================================================================================
    --- DEVICE INFO ---
      Peak clock frequency: 2062 MHz
      SM version          : 100
      Number of SMs       : 152
    -------------------
    NVSHMEM v3.4.5
    NCCL INFO NCCL version 2.27.7+cuda13.0
    T/V                N    NB     P     Q               Time                 Gflops
    --------------------------------------------------------------------------------
    WR00C2R4      282624  2048     2     2             101.10              1.489e+05
    HPL_pdgesv() start time Mon Mar  7 17:56:35 2026
    ================================================================================
    T/V                N    NB     P     Q               Time                 Gflops
    --------------------------------------------------------------------------------
    WR00C2R4      282624  2048     2     2             101.10              1.489e+05
    ||Ax-b||_oo/(eps*(||A||_oo*||x||_oo+||b||_oo)*N)=        0.000166185478 ...... PASSED
""")

SAMPLE_CPU_HPL_OUTPUT = textwrap.dedent("""\
    ================================================================================
    HPL-NVIDIA 25.9.0  -- NVIDIA accelerated HPL benchmark -- NVIDIA
    ================================================================================
    HPLinpack 2.3  --  High-Performance Linpack benchmark
    Prog=   5.00%  N_left=266992  Time=376.44  GF=5538.13  GF_per=2769.06
    T/V                N    NB     P     Q               Time                 Gflops
    --------------------------------------------------------------------------------
    WR00C2R4      280880   448     1     2            2690.94              5.490e+03
    ||Ax-b||_oo/(eps*(||A||_oo*||x||_oo+||b||_oo)*N)=        0.003447973930 ...... PASSED
""")


class TestParseHplOutputBelton:
    """Tests for parse_hpl_output with Belton-style GPU and CPU HPL logs."""

    def test_gpu_hpl_gflops(self):
        from benchmarks.nvidia_hpl import parse_hpl_output
        result = parse_hpl_output(SAMPLE_GPU_HPL_OUTPUT)
        assert result["gflops"] == pytest.approx(148900.0, rel=0.01)

    def test_gpu_hpl_params(self):
        from benchmarks.nvidia_hpl import parse_hpl_output
        result = parse_hpl_output(SAMPLE_GPU_HPL_OUTPUT)
        assert result["n"] == 282624
        assert result["nb"] == 2048
        assert result["p"] == 2
        assert result["q"] == 2

    def test_gpu_hpl_residual_passed(self):
        from benchmarks.nvidia_hpl import parse_hpl_output
        result = parse_hpl_output(SAMPLE_GPU_HPL_OUTPUT)
        assert result["residual_check"] == "PASSED"

    def test_gpu_hpl_time(self):
        from benchmarks.nvidia_hpl import parse_hpl_output
        result = parse_hpl_output(SAMPLE_GPU_HPL_OUTPUT)
        assert result["time_s"] == pytest.approx(101.10)

    def test_cpu_hpl_gflops(self):
        from benchmarks.nvidia_hpl import parse_hpl_output
        result = parse_hpl_output(SAMPLE_CPU_HPL_OUTPUT)
        assert result["gflops"] == pytest.approx(5490.0, rel=0.01)

    def test_cpu_hpl_params(self):
        from benchmarks.nvidia_hpl import parse_hpl_output
        result = parse_hpl_output(SAMPLE_CPU_HPL_OUTPUT)
        assert result["n"] == 280880
        assert result["nb"] == 448
        assert result["p"] == 1
        assert result["q"] == 2

    def test_cpu_hpl_time(self):
        from benchmarks.nvidia_hpl import parse_hpl_output
        result = parse_hpl_output(SAMPLE_CPU_HPL_OUTPUT)
        assert result["time_s"] == pytest.approx(2690.94)


# ═══════════════════════════════════════════════════════════════════════════
# NVIDIA STREAM parser (with Belton GB200 real output)
# ═══════════════════════════════════════════════════════════════════════════

SAMPLE_GPU_STREAM_OUTPUT = textwrap.dedent("""\
    ======================================================================================
    NVIDIA-STREAM 25.9.0  -- NVIDIA accelerated STREAM benchmark -- NVIDIA
    ======================================================================================
    There are 4 devices supporting CUDA
    Device 0: "NVIDIA GB200"   152 SMs(10.0) Memory: 3996MHz x 7936-bit = 7928.1 GB/s PEAK  ECC is ON

    Device Selected 0: "NVIDIA GB200"
     STREAM Benchmark implementation in CUDA
     Array size (double)=1308622848*8*8 (79872 MB)

    STREAM tests: COPY SCALE ADD TRIAD

    Function      Rate (MB/s)   Avg time     Min time     Max time
    Copy:      7278213.6851       0.0029       0.0029       0.0029
    Scale:     7283317.8495       0.0029       0.0029       0.0029
    Add:       7478870.8934       0.0042       0.0042       0.0042
    Triad:     7483375.2806       0.0042       0.0042       0.0042
""")

SAMPLE_CPU_STREAM_OUTPUT = textwrap.dedent("""\
    ======================================================================================
    NVIDIA-STREAM 25.9.0  -- NVIDIA accelerated STREAM benchmark -- NVIDIA
    ======================================================================================
    This system uses 8 bytes per array element.
    Array size = 120000000 (elements)
    Number of Threads requested = 72

    Function    Best Rate MB/s  Avg time     Min time     Max time
    Copy:          305202.1     0.006513     0.006291     0.009817
    Scale:         303557.0     0.006489     0.006325     0.009389
    Add:           306254.5     0.009579     0.009404     0.013028
    Triad:         307165.6     0.009614     0.009376     0.012883
""")


class TestParseStreamOutputBelton:
    """Tests for parse_stream_output with Belton GB200 output."""

    def test_gpu_stream_copy(self):
        from benchmarks.nvidia_stream import parse_stream_output
        result = parse_stream_output(SAMPLE_GPU_STREAM_OUTPUT)
        assert result["copy_mbps"] == pytest.approx(7278213.69, rel=0.01)

    def test_gpu_stream_triad(self):
        from benchmarks.nvidia_stream import parse_stream_output
        result = parse_stream_output(SAMPLE_GPU_STREAM_OUTPUT)
        assert result["triad_mbps"] == pytest.approx(7483375.28, rel=0.01)

    def test_gpu_stream_best_rate(self):
        from benchmarks.nvidia_stream import parse_stream_output
        result = parse_stream_output(SAMPLE_GPU_STREAM_OUTPUT)
        assert result["best_rate"] == pytest.approx(7483375.28, rel=0.01)

    def test_cpu_stream_copy(self):
        from benchmarks.nvidia_stream import parse_stream_output
        result = parse_stream_output(SAMPLE_CPU_STREAM_OUTPUT)
        assert result["copy_mbps"] == pytest.approx(305202.1, rel=0.01)

    def test_cpu_stream_triad(self):
        from benchmarks.nvidia_stream import parse_stream_output
        result = parse_stream_output(SAMPLE_CPU_STREAM_OUTPUT)
        assert result["triad_mbps"] == pytest.approx(307165.6, rel=0.01)

    def test_cpu_stream_all_kernels(self):
        from benchmarks.nvidia_stream import parse_stream_output
        result = parse_stream_output(SAMPLE_CPU_STREAM_OUTPUT)
        assert result["copy_mbps"] is not None
        assert result["scale_mbps"] is not None
        assert result["add_mbps"] is not None
        assert result["triad_mbps"] is not None


# ═══════════════════════════════════════════════════════════════════════════
# Settings — new Apptainer / RoCE settings
# ═══════════════════════════════════════════════════════════════════════════

class TestSettingsApptainer:
    """Tests for new settings related to Apptainer and RoCE."""

    def test_sif_image_setting_exists(self):
        import settings
        assert hasattr(settings, "NVIDIA_HPC_SIF_IMAGE")

    def test_roce_ib_device_setting(self):
        import settings
        assert hasattr(settings, "ROCE_IB_DEVICE")
        assert settings.ROCE_IB_DEVICE == "mlx5_1"

    def test_roce_gid_index_setting(self):
        import settings
        assert hasattr(settings, "ROCE_GID_INDEX")
        assert settings.ROCE_GID_INDEX == "1"


# ═══════════════════════════════════════════════════════════════════════════
# __init__.py exports
# ═══════════════════════════════════════════════════════════════════════════

class TestBenchmarkExports:
    """Tests for benchmarks/__init__.py exports."""

    def test_sanity_exports(self):
        from benchmarks import parse_sanity_output, run_nvidia_sanity
        assert callable(run_nvidia_sanity)
        assert callable(parse_sanity_output)

    def test_hpl_cpu_export(self):
        from benchmarks import run_nvidia_hpl_cpu
        assert callable(run_nvidia_hpl_cpu)
