"""
Tests for benchmarks/ modules — stream, hpl, stress, fio, nvidia_common, perftest.

Covers:
  benchmarks.stream        — parse_stream_raw_log, run_stream_benchmark
  benchmarks.hpl           — parse_hpl_log, run_hpl_benchmark
  benchmarks.stress        — parse_stress_raw_log, run_stress_test
  benchmarks.fio           — parse_fio_log, run_fio_benchmark
  benchmarks.nvidia_common — build helpers, submit_and_wait, save_benchmark_json
  benchmarks.perftest      — _parse_bw_output
"""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

# ═══════════════════════════════════════════════════════════════════════════
# benchmarks/stream.py tests
# ═══════════════════════════════════════════════════════════════════════════

SAMPLE_STREAM_RAW = """\
<<<BEGIN_NODE node1>>>
SECTION=CPU_STREAM
stream_omp_threads=64
stream_array_size=80000000
stream_cpu_copy_mbs=45000.1
stream_cpu_scale_mbs=44000.2
stream_cpu_add_mbs=47000.3
stream_cpu_triad_mbs=48000.4
SECTION=GPU_STREAM
gpu_count=2
gpu_0_name=NVIDIA H100
gpu_0_vram_mb=81920
gpu_0_sm_count=132
gpu_0_stream_copy_gbps=2.50
gpu_0_stream_scale_gbps=2.40
gpu_0_stream_add_gbps=2.60
gpu_0_stream_triad_gbps=2.70
gpu_1_name=NVIDIA H100
gpu_1_vram_mb=81920
gpu_1_sm_count=132
gpu_1_stream_copy_gbps=2.55
gpu_1_stream_scale_gbps=2.45
gpu_1_stream_add_gbps=2.65
gpu_1_stream_triad_gbps=2.75
<<<END_NODE node1>>>
<<<BEGIN_NODE node2>>>
SECTION=CPU_STREAM
stream_omp_threads=64
stream_array_size=80000000
stream_cpu_copy_mbs=43000.0
stream_cpu_scale_mbs=42000.0
stream_cpu_add_mbs=45000.0
stream_cpu_triad_mbs=46000.0
<<<END_NODE node2>>>
"""


class TestParseStreamRawLog:
    """Tests for benchmarks.stream.parse_stream_raw_log."""

    def test_parses_two_nodes(self):
        from benchmarks.stream import parse_stream_raw_log
        result = parse_stream_raw_log(SAMPLE_STREAM_RAW)
        assert "node1" in result
        assert "node2" in result

    def test_cpu_bandwidth_values(self):
        from benchmarks.stream import parse_stream_raw_log
        result = parse_stream_raw_log(SAMPLE_STREAM_RAW)
        cpu = result["node1"]["cpu"]
        assert cpu["triad_mbs"] == pytest.approx(48000.4)
        assert cpu["copy_mbs"] == pytest.approx(45000.1)
        assert cpu["threads"] == 64

    def test_gpu_data_parsed(self):
        from benchmarks.stream import parse_stream_raw_log
        result = parse_stream_raw_log(SAMPLE_STREAM_RAW)
        gpus = result["node1"]["gpus"]
        assert len(gpus) == 2
        assert gpus[0]["name"] == "NVIDIA H100"
        assert gpus[0]["triad_gbps"] == pytest.approx(2.70)

    def test_node_without_gpu(self):
        from benchmarks.stream import parse_stream_raw_log
        result = parse_stream_raw_log(SAMPLE_STREAM_RAW)
        assert result["node2"]["gpu_count"] == 0
        assert result["node2"]["gpus"] == []

    def test_empty_input(self):
        from benchmarks.stream import parse_stream_raw_log
        result = parse_stream_raw_log("")
        assert result == {}

    def test_cpu_error_captured(self):
        from benchmarks.stream import parse_stream_raw_log
        raw = (
            "<<<BEGIN_NODE badnode>>>\n"
            "SECTION=CPU_STREAM\n"
            "stream_cpu_error=segfault\n"
            "<<<END_NODE badnode>>>\n"
        )
        result = parse_stream_raw_log(raw)
        assert result["badnode"]["error"] == "segfault"


class TestRunStreamBenchmark:
    """Tests for benchmarks.stream.run_stream_benchmark orchestration."""

    def test_no_partition_raises(self):
        from benchmarks.stream import run_stream_benchmark
        with patch("benchmarks.stream.ensure_remote_dir"), \
             patch("benchmarks.stream.upload_script", return_value="/remote/script.sh"), \
             patch("benchmarks.stream.get_default_partition", return_value=None):
            with pytest.raises(RuntimeError, match="No SLURM partition"):
                run_stream_benchmark()

    def test_no_idle_nodes_raises(self):
        from benchmarks.stream import run_stream_benchmark
        with patch("benchmarks.stream.ensure_remote_dir"), \
             patch("benchmarks.stream.upload_script", return_value="/remote/script.sh"), \
             patch("benchmarks.stream.get_default_partition", return_value="gpu"), \
             patch("benchmarks.stream.get_idle_node_count", return_value=0):
            with pytest.raises(RuntimeError, match="No idle nodes"):
                run_stream_benchmark()

    def test_sbatch_failure_raises(self):
        from benchmarks.stream import run_stream_benchmark
        with patch("benchmarks.stream.ensure_remote_dir"), \
             patch("benchmarks.stream.upload_script", return_value="/remote/script.sh"), \
             patch("benchmarks.stream.get_default_partition", return_value="gpu"), \
             patch("benchmarks.stream.get_idle_node_count", return_value=2), \
             patch("benchmarks.stream.run_ssh", return_value=(1, "", "sbatch error")):
            with pytest.raises(RuntimeError, match="sbatch failed"):
                run_stream_benchmark()


class TestStreamKvBlock:
    """Tests for benchmarks.stream._kv_block helper."""

    def test_parses_kv_lines(self):
        from benchmarks.stream import _kv_block
        lines = ["key1=val1", "key2=val2", "# comment=skip", "[header]=skip"]
        result = _kv_block(lines)
        assert result == {"key1": "val1", "key2": "val2"}

    def test_empty_lines(self):
        from benchmarks.stream import _kv_block
        assert _kv_block([]) == {}


# ═══════════════════════════════════════════════════════════════════════════
# benchmarks/hpl.py tests
# ═══════════════════════════════════════════════════════════════════════════

SAMPLE_HPL_RAW = """\
<<<BEGIN_NODE node1>>>
SECTION=HPL_RUN
n=50000
mem_gb=256
elapsed_sec=120.5
gflops=1234.56
<<<END_NODE node1>>>
<<<BEGIN_NODE node2>>>
SECTION=HPL_RUN
n=50000
mem_gb=256
elapsed_sec=125.0
gflops=1200.00
hpl_error=numerical instability
<<<END_NODE node2>>>
"""


class TestParseHplLog:
    """Tests for benchmarks.hpl.parse_hpl_log."""

    def test_parses_two_nodes(self):
        from benchmarks.hpl import parse_hpl_log
        result = parse_hpl_log(SAMPLE_HPL_RAW)
        assert "node1" in result
        assert "node2" in result

    def test_gflops_parsed(self):
        from benchmarks.hpl import parse_hpl_log
        result = parse_hpl_log(SAMPLE_HPL_RAW)
        assert result["node1"]["gflops"] == pytest.approx(1234.56)
        assert result["node1"]["n"] == 50000

    def test_error_captured(self):
        from benchmarks.hpl import parse_hpl_log
        result = parse_hpl_log(SAMPLE_HPL_RAW)
        assert result["node2"]["error"] == "numerical instability"

    def test_node1_no_error(self):
        from benchmarks.hpl import parse_hpl_log
        result = parse_hpl_log(SAMPLE_HPL_RAW)
        assert result["node1"]["error"] is None

    def test_empty_input(self):
        from benchmarks.hpl import parse_hpl_log
        assert parse_hpl_log("") == {}


class TestRunHplBenchmark:
    """Tests for benchmarks.hpl.run_hpl_benchmark orchestration."""

    def test_no_partition_raises(self):
        from benchmarks.hpl import run_hpl_benchmark
        with patch("benchmarks.hpl.ensure_remote_dir"), \
             patch("benchmarks.hpl.upload_script", return_value="/remote/hpl.sh"), \
             patch("benchmarks.hpl.get_default_partition", return_value=None):
            with pytest.raises(RuntimeError, match="No SLURM partition"):
                run_hpl_benchmark()

    def test_sbatch_failure_raises(self):
        from benchmarks.hpl import run_hpl_benchmark
        with patch("benchmarks.hpl.ensure_remote_dir"), \
             patch("benchmarks.hpl.upload_script", return_value="/remote/hpl.sh"), \
             patch("benchmarks.hpl.get_default_partition", return_value="gpu"), \
             patch("benchmarks.hpl.get_idle_node_count", return_value=2), \
             patch("benchmarks.hpl.run_ssh", return_value=(1, "", "fail")):
            with pytest.raises(RuntimeError, match="sbatch failed"):
                run_hpl_benchmark()


class TestHplSafeFloat:
    """Tests for benchmarks.hpl._safe_float."""

    def test_valid_float(self):
        from benchmarks.hpl import _safe_float
        assert _safe_float("3.14") == pytest.approx(3.14)

    def test_invalid_returns_default(self):
        from benchmarks.hpl import _safe_float
        assert _safe_float("abc") == 0.0
        assert _safe_float(None) == 0.0


# ═══════════════════════════════════════════════════════════════════════════
# benchmarks/stress.py tests
# ═══════════════════════════════════════════════════════════════════════════

SAMPLE_STRESS_RAW = """\
<<<BEGIN_NODE node1>>>
SECTION=CPU_BENCH
cpu_elapsed_ms=4200
single_core_ms=850
SECTION=DISK_BENCH
seq_write_mbps=1200.5
seq_read_mbps=2400.3
random_4k_iops=85000
SECTION=MEM_BENCH
mem_512mb_throughput_ms=320
<<<END_NODE node1>>>
<<<BEGIN_NODE node2>>>
SECTION=CPU_BENCH
cpu_elapsed_ms=4800
single_core_ms=920
<<<END_NODE node2>>>
"""


class TestParseStressRawLog:
    """Tests for benchmarks.stress.parse_stress_raw_log."""

    def test_parses_two_nodes(self):
        from benchmarks.stress import parse_stress_raw_log
        result = parse_stress_raw_log(SAMPLE_STRESS_RAW)
        assert "node1" in result
        assert "node2" in result

    def test_kv_extraction(self):
        from benchmarks.stress import parse_stress_raw_log
        result = parse_stress_raw_log(SAMPLE_STRESS_RAW)
        cpu_bench = result["node1"]["CPU_BENCH"]
        assert cpu_bench["parsed"]["cpu_elapsed_ms"] == "4200"

    def test_disk_bench_parsed(self):
        from benchmarks.stress import parse_stress_raw_log
        result = parse_stress_raw_log(SAMPLE_STRESS_RAW)
        disk = result["node1"]["DISK_BENCH"]
        assert disk["parsed"]["seq_write_mbps"] == "1200.5"
        assert disk["parsed"]["random_4k_iops"] == "85000"

    def test_sections_present(self):
        from benchmarks.stress import parse_stress_raw_log
        result = parse_stress_raw_log(SAMPLE_STRESS_RAW)
        assert "CPU_BENCH" in result["node1"]
        assert "DISK_BENCH" in result["node1"]
        assert "MEM_BENCH" in result["node1"]

    def test_empty_input(self):
        from benchmarks.stress import parse_stress_raw_log
        result = parse_stress_raw_log("")
        assert result == {}


class TestRunStressTest:
    """Tests for benchmarks.stress.run_stress_test orchestration."""

    def test_no_partition_raises(self):
        from benchmarks.stress import run_stress_test
        with patch("benchmarks.stress.ensure_remote_dir"), \
             patch("benchmarks.stress.upload_script", return_value="/remote/stress.sh"), \
             patch("benchmarks.stress.get_default_partition", return_value=None):
            with pytest.raises(RuntimeError, match="No partition"):
                run_stress_test()

    def test_no_idle_nodes_raises(self):
        from benchmarks.stress import run_stress_test
        with patch("benchmarks.stress.ensure_remote_dir"), \
             patch("benchmarks.stress.upload_script", return_value="/remote/stress.sh"), \
             patch("benchmarks.stress.get_default_partition", return_value="compute"), \
             patch("benchmarks.stress.get_idle_node_count", return_value=0):
            with pytest.raises(RuntimeError, match="No idle nodes"):
                run_stress_test()

    def test_sbatch_failure_raises(self):
        from benchmarks.stress import run_stress_test
        with patch("benchmarks.stress.ensure_remote_dir"), \
             patch("benchmarks.stress.upload_script", return_value="/remote/stress.sh"), \
             patch("benchmarks.stress.get_default_partition", return_value="compute"), \
             patch("benchmarks.stress.get_idle_node_count", return_value=4), \
             patch("benchmarks.stress.run_ssh", return_value=(1, "", "error")):
            with pytest.raises(RuntimeError, match="sbatch failed"):
                run_stress_test()


# ═══════════════════════════════════════════════════════════════════════════
# benchmarks/fio.py tests
# ═══════════════════════════════════════════════════════════════════════════

SAMPLE_FIO_RAW = """\
<<<BEGIN_NODE>>>
NODE=fionode1
<<<SECTION_SEQ_WRITE>>>
bw_kbs=512000
iops=125
<<<SECTION_SEQ_READ>>>
bw_kbs=1024000
iops=250
<<<SECTION_RAND_WRITE>>>
bw_kbs=256000
iops=62500
<<<SECTION_RAND_READ>>>
bw_kbs=204800
iops=50000
<<<END_NODE>>>
"""


class TestParseFioLog:
    """Tests for benchmarks.fio.parse_fio_log."""

    def test_parses_node_with_sections(self):
        from benchmarks.fio import parse_fio_log
        result = parse_fio_log(SAMPLE_FIO_RAW)
        assert "fionode1" in result["nodes"]

    def test_all_sections_present(self):
        from benchmarks.fio import parse_fio_log
        result = parse_fio_log(SAMPLE_FIO_RAW)
        sections = result["nodes"]["fionode1"]
        assert "SEQ_WRITE" in sections
        assert "SEQ_READ" in sections
        assert "RAND_WRITE" in sections
        assert "RAND_READ" in sections

    def test_bandwidth_conversion(self):
        from benchmarks.fio import parse_fio_log
        result = parse_fio_log(SAMPLE_FIO_RAW)
        sw = result["nodes"]["fionode1"]["SEQ_WRITE"]["parsed"]
        # 512000 KB/s = 500.0 MB/s
        assert float(sw["bw_mbs"]) == pytest.approx(500.0)

    def test_empty_input(self):
        from benchmarks.fio import parse_fio_log
        result = parse_fio_log("")
        assert result["nodes"] == {}


class TestRunFioBenchmark:
    """Tests for benchmarks.fio.run_fio_benchmark orchestration."""

    def test_no_partition_raises(self):
        from benchmarks.fio import run_fio_benchmark
        with patch("benchmarks.fio.ensure_remote_dir"), \
             patch("benchmarks.fio.upload_script", return_value="/remote/fio.sh"), \
             patch("benchmarks.fio.get_default_partition", return_value=None):
            with pytest.raises(RuntimeError, match="No partition"):
                run_fio_benchmark()

    def test_no_idle_nodes_raises(self):
        from benchmarks.fio import run_fio_benchmark
        with patch("benchmarks.fio.ensure_remote_dir"), \
             patch("benchmarks.fio.upload_script", return_value="/remote/fio.sh"), \
             patch("benchmarks.fio.get_default_partition", return_value="io"), \
             patch("benchmarks.fio.get_idle_node_count", return_value=0):
            with pytest.raises(RuntimeError, match="No idle nodes"):
                run_fio_benchmark()


class TestLoadLatestFio:
    """Tests for benchmarks.fio.load_latest_fio."""

    def test_returns_none_no_file(self, tmp_path):
        from benchmarks.fio import load_latest_fio
        with patch("benchmarks.fio.LOCAL_OUT_DIR", tmp_path):
            assert load_latest_fio() is None

    def test_loads_existing_file(self, tmp_path):
        from benchmarks.fio import load_latest_fio
        latest = tmp_path / "latest_fio.json"
        latest.write_text(json.dumps({"job_id": "42"}))
        with patch("benchmarks.fio.LOCAL_OUT_DIR", tmp_path):
            result = load_latest_fio()
            assert result["job_id"] == "42"


# ═══════════════════════════════════════════════════════════════════════════
# benchmarks/nvidia_common.py tests
# ═══════════════════════════════════════════════════════════════════════════

class TestDetectContainerRuntime:
    """Tests for benchmarks.nvidia_common.detect_container_runtime."""

    def test_detects_pyxis(self):
        from benchmarks.nvidia_common import detect_container_runtime
        with patch("benchmarks.nvidia_common.run_ssh", return_value=(0, "yes", "")):
            assert detect_container_runtime() == "enroot"

    def test_falls_back_to_singularity(self):
        from benchmarks.nvidia_common import detect_container_runtime
        call_count = [0]

        def mock_ssh(cmd, **kwargs):
            call_count[0] += 1
            if "container-image" in cmd:
                return (0, "no", "")
            if "enroot" in cmd:
                return (0, "missing", "")
            if "singularity" in cmd:
                return (0, "found", "")
            return (0, "missing", "")

        with patch("benchmarks.nvidia_common.run_ssh", side_effect=mock_ssh):
            assert detect_container_runtime() == "singularity"

    def test_default_when_nothing_found(self):
        from benchmarks.nvidia_common import detect_container_runtime
        with patch("benchmarks.nvidia_common.run_ssh", return_value=(0, "no", "")):
            # All checks return "no" or "missing"
            def mock_ssh(cmd, **kwargs):
                if "container-image" in cmd:
                    return (0, "no", "")
                return (0, "missing", "")
            with patch("benchmarks.nvidia_common.run_ssh", side_effect=mock_ssh):
                result = detect_container_runtime()
                assert result == "enroot"  # default


class TestDetectArch:
    """Tests for benchmarks.nvidia_common.detect_arch."""

    def test_returns_arch(self):
        from benchmarks.nvidia_common import detect_arch
        with patch("benchmarks.nvidia_common.run_ssh", return_value=(0, "x86_64\n", "")):
            assert detect_arch() == "x86_64"

    def test_default_aarch64(self):
        from benchmarks.nvidia_common import detect_arch
        with patch("benchmarks.nvidia_common.run_ssh", return_value=(1, "", "error")):
            assert detect_arch() == "aarch64"


class TestGetGpuCountPerNode:
    """Tests for benchmarks.nvidia_common.get_gpu_count_per_node."""

    def test_returns_count(self):
        from benchmarks.nvidia_common import get_gpu_count_per_node
        with patch("benchmarks.nvidia_common.run_ssh", return_value=(0, "8\n", "")):
            assert get_gpu_count_per_node() == 8

    def test_default_4(self):
        from benchmarks.nvidia_common import get_gpu_count_per_node
        with patch("benchmarks.nvidia_common.run_ssh", return_value=(1, "", "")):
            assert get_gpu_count_per_node() == 4


class TestBuildSrunPrefix:
    """Tests for benchmarks.nvidia_common.build_srun_prefix."""

    def test_basic(self):
        from benchmarks.nvidia_common import build_srun_prefix
        result = build_srun_prefix(nodes=2, gpus_per_node=4)
        assert "srun" in result
        assert "-N 2" in result
        assert "--gres=gpu:4" in result

    def test_container_image(self):
        from benchmarks.nvidia_common import build_srun_prefix
        result = build_srun_prefix(container_image="nvcr.io/test:latest")
        assert "--container-image=nvcr.io/test:latest" in result

    def test_ntasks_defaults_to_gpus(self):
        from benchmarks.nvidia_common import build_srun_prefix
        result = build_srun_prefix(gpus_per_node=8)
        assert "--ntasks-per-node=8" in result


class TestBuildSbatchScript:
    """Tests for benchmarks.nvidia_common.build_sbatch_script."""

    def test_contains_shebang(self):
        from benchmarks.nvidia_common import build_sbatch_script
        with patch("benchmarks.nvidia_common.get_default_partition", return_value="gpu"):
            script = build_sbatch_script("test_job", 2, 4, "echo hello")
            assert script.startswith("#!/bin/bash")
            assert "#SBATCH --job-name=test_job" in script
            assert "echo hello" in script

    def test_env_vars(self):
        from benchmarks.nvidia_common import build_sbatch_script
        with patch("benchmarks.nvidia_common.get_default_partition", return_value="gpu"):
            script = build_sbatch_script("job", 1, 1, "cmd",
                                        env_vars={"MY_VAR": "123"})
            assert 'export MY_VAR="123"' in script


class TestSubmitAndWait:
    """Tests for benchmarks.nvidia_common.submit_and_wait."""

    def test_success(self):
        from benchmarks.nvidia_common import submit_and_wait
        with patch("benchmarks.nvidia_common.run_ssh", return_value=(0, "Submitted batch job 999\n", "")), \
             patch("benchmarks.nvidia_common.wait_for_completion"):
            job_id = submit_and_wait("/remote/script.sh")
            assert job_id == "999"

    def test_sbatch_failure(self):
        from benchmarks.nvidia_common import submit_and_wait
        with patch("benchmarks.nvidia_common.run_ssh", return_value=(1, "", "error")):
            with pytest.raises(RuntimeError, match="sbatch failed"):
                submit_and_wait("/remote/script.sh")


class TestSaveBenchmarkJson:
    """Tests for benchmarks.nvidia_common.save_benchmark_json."""

    def test_saves_and_creates_latest(self, tmp_path):
        from benchmarks.nvidia_common import save_benchmark_json
        with patch("benchmarks.nvidia_common.LOCAL_OUT_DIR", tmp_path):
            data = {"gflops": 1000}
            path_str = save_benchmark_json(data, "nvidia_hpl", job_id="123")
            saved = json.loads(Path(path_str).read_text())
            assert saved["gflops"] == 1000
            latest = tmp_path / "latest_nvidia_hpl.json"
            assert latest.exists()
            assert json.loads(latest.read_text())["gflops"] == 1000


# ═══════════════════════════════════════════════════════════════════════════
# benchmarks/perftest.py tests
# ═══════════════════════════════════════════════════════════════════════════

class TestParseBwOutput:
    """Tests for benchmarks.perftest._parse_bw_output."""

    def test_parses_valid_output(self):
        from benchmarks.perftest import _parse_bw_output
        text = (
            "#bytes     #iterations    BW peak[Gb/sec]    BW average[Gb/sec]   MsgRate[Mpps]\n"
            "65536      1000           98.50              97.20                0.19\n"
        )
        result = _parse_bw_output(text)
        assert result["status"] == "ok"
        assert result["bandwidth_gbps"] == pytest.approx(97.20)
        assert result["msg_rate_mpps"] == pytest.approx(0.19)

    def test_failed_output(self):
        from benchmarks.perftest import _parse_bw_output
        result = _parse_bw_output("FAILED to connect")
        assert result["status"] == "failed"

    def test_empty_output(self):
        from benchmarks.perftest import _parse_bw_output
        result = _parse_bw_output("")
        assert result["status"] == "failed"

    def test_multiline_picks_last_data(self):
        from benchmarks.perftest import _parse_bw_output
        text = (
            "1024  5000  50.00  48.00  5.86\n"
            "65536  1000  99.00  98.50  0.19\n"
        )
        result = _parse_bw_output(text)
        assert result["bandwidth_gbps"] == pytest.approx(98.50)
        assert result["msg_size"] == 65536


# ═══════════════════════════════════════════════════════════════════════════
# benchmarks/_parsers.py tests (additional coverage)
# ═══════════════════════════════════════════════════════════════════════════

class TestParseInterleavedLog:
    """Tests for benchmarks._parsers.parse_interleaved_log."""

    def test_basic_parsing(self):
        from benchmarks._parsers import parse_interleaved_log
        raw = (
            "<<<BEGIN_NODE>>>\n"
            "NODE=testnode\n"
            "<<<SECTION_BASIC>>>\n"
            "key1=val1\n"
            "key2=val2\n"
            "<<<END_NODE>>>\n"
        )
        result = parse_interleaved_log(raw)
        assert "testnode" in result
        assert "BASIC" in result["testnode"]["sections"]
        parsed = result["testnode"]["sections"]["BASIC"]["parsed"]
        assert parsed["key1"] == "val1"

    def test_empty_input(self):
        from benchmarks._parsers import parse_interleaved_log
        assert parse_interleaved_log("") == {}
        assert parse_interleaved_log(None) == {}

    def test_custom_section_parser(self):
        from benchmarks._parsers import parse_interleaved_log
        raw = (
            "<<<BEGIN_NODE>>>\n"
            "NODE=n1\n"
            "<<<SECTION_CUSTOM>>>\n"
            "some_data_here\n"
            "<<<END_NODE>>>\n"
        )
        def custom_parser(text):
            return {"custom_key": "custom_val"}
        result = parse_interleaved_log(raw, section_parsers={"SECTION_CUSTOM": custom_parser})
        assert result["n1"]["sections"]["CUSTOM"]["parsed"]["custom_key"] == "custom_val"


class TestExtractSectionRaw:
    """Tests for benchmarks._parsers.extract_section_raw."""

    def test_extracts_section(self):
        from benchmarks._parsers import extract_section_raw
        raw = (
            "<<<SECTION_BASIC>>>\n"
            "key=val\n"
            "<<<SECTION_CPU>>>\n"
            "cpu=128\n"
            "<<<END_NODE>>>\n"
        )
        result = extract_section_raw(raw, "BASIC")
        assert "key=val" in result

    def test_missing_section(self):
        from benchmarks._parsers import extract_section_raw
        result = extract_section_raw("nothing here", "BASIC")
        assert result == ""


class TestParseKeyValue:
    """Tests for benchmarks._parsers._parse_key_value."""

    def test_basic_kv(self):
        from benchmarks._parsers import _parse_key_value
        text = "name=value\ncount=42\n# comment=ignored"
        result = _parse_key_value(text)
        assert result["name"] == "value"
        assert result["count"] == "42"
        assert "comment" not in result

    def test_spaces_in_key_skipped(self):
        from benchmarks._parsers import _parse_key_value
        text = "good_key=yes\nbad key=no"
        result = _parse_key_value(text)
        assert "good_key" in result
        assert "bad key" not in result
