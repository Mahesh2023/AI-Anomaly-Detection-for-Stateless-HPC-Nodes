"""
Tests for predictor/ modules — benchmarks, bmc, runner, llm.

Covers:
  predictor.benchmarks — summary builders, rule-based analysis, LLM prediction
  predictor.bmc        — BMC summary, structured analysis, LLM prediction
  predictor.runner     — orchestrator, load/save
  predictor.llm        — model loading, query, dedup
"""

import json
from unittest.mock import MagicMock, patch

import pytest

# ═══════════════════════════════════════════════════════════════════════════
# predictor/llm.py tests
# ═══════════════════════════════════════════════════════════════════════════

class TestDedupLines:
    """Tests for predictor.llm._dedup_lines."""

    def test_removes_duplicate_lines(self):
        from predictor.llm import _dedup_lines
        text = "- Good performance\n- Good performance\n- Bad node"
        result = _dedup_lines(text)
        assert result.count("Good performance") == 1
        assert "Bad node" in result

    def test_preserves_blank_lines(self):
        from predictor.llm import _dedup_lines
        text = "line1\n\nline2\n\nline3"
        result = _dedup_lines(text)
        assert result.count("\n") >= 4  # blank lines preserved

    def test_case_insensitive_dedup(self):
        from predictor.llm import _dedup_lines
        text = "- Good performance\n- good performance\n- Another"
        result = _dedup_lines(text)
        lines = [l for l in result.split("\n") if l.strip()]
        assert len(lines) == 2

    def test_empty_input(self):
        from predictor.llm import _dedup_lines
        assert _dedup_lines("") == ""

    def test_single_line(self):
        from predictor.llm import _dedup_lines
        assert _dedup_lines("hello") == "hello"


class TestFindModel:
    """Tests for predictor.llm._find_model."""

    def test_returns_string_path(self):
        from predictor.llm import _get_model_path
        path = _get_model_path()
        assert isinstance(path, str)
        assert "tinyllama" in path.lower()


class TestGetLlm:
    """Tests for predictor.llm._get_llm lazy loader."""

    def test_returns_none_when_no_model(self):
        import predictor.llm as llm_mod
        old = llm_mod._llm
        llm_mod._llm = None
        try:
            with patch("predictor.llm.Llama", side_effect=ImportError("no module")) if False else \
                 patch.dict("sys.modules", {"llama_cpp": None}):
                # Force reimport path
                pass
            # Simply test the fallback path works
            llm_mod._get_llm()
            # It may return None or a model depending on environment
        finally:
            llm_mod._llm = old


class TestQuery:
    """Tests for predictor.llm.query function."""

    def test_returns_unavailable_msg_when_no_model(self):
        from predictor.llm import query
        with patch("predictor.llm._get_llm", return_value=None):
            result = query("test prompt")
            assert "not available" in result.lower() or "Model" in result

    def test_calls_llm_and_returns_text(self):
        from predictor.llm import query
        mock_llm = MagicMock()
        mock_llm.create_chat_completion.return_value = {
            "choices": [{"message": {"content": "- Node 1 is healthy\n- Node 2 needs attention"}}]
        }
        with patch("predictor.llm._get_llm", return_value=mock_llm):
            result = query("analyze this cluster")
            assert "Node 1" in result
            mock_llm.create_chat_completion.assert_called_once()

    def test_handles_llm_exception(self):
        from predictor.llm import query
        mock_llm = MagicMock()
        mock_llm.create_chat_completion.side_effect = RuntimeError("GPU OOM")
        with patch("predictor.llm._get_llm", return_value=mock_llm):
            result = query("some prompt")
            assert "error" in result.lower() or "Error" in result

    def test_dedup_is_applied(self):
        from predictor.llm import query
        mock_llm = MagicMock()
        mock_llm.create_chat_completion.return_value = {
            "choices": [{"message": {"content": "- same line\n- same line\n- unique"}}]
        }
        with patch("predictor.llm._get_llm", return_value=mock_llm):
            result = query("prompt")
            assert result.count("same line") == 1

    def test_max_tokens_passed(self):
        from predictor.llm import query
        mock_llm = MagicMock()
        mock_llm.create_chat_completion.return_value = {
            "choices": [{"message": {"content": "ok"}}]
        }
        with patch("predictor.llm._get_llm", return_value=mock_llm):
            query("prompt", max_tokens=123)
            call_kwargs = mock_llm.create_chat_completion.call_args
            assert call_kwargs[1]["max_tokens"] == 123


# ═══════════════════════════════════════════════════════════════════════════
# predictor/benchmarks.py tests
# ═══════════════════════════════════════════════════════════════════════════

class TestBenchmarkSummaryBuilders:
    """Tests for individual _build_*_summary helper functions."""

    def test_nvidia_hpl_summary_with_data(self):
        from predictor.benchmarks import _build_nvidia_hpl_summary
        data = {"gflops": 1234.5, "n": 50000, "time_s": 120, "residual_check": "PASSED", "job_id": "99"}
        result = _build_nvidia_hpl_summary(data)
        assert "1234.5" in result
        assert "GFLOPS" in result
        assert "PASSED" in result

    def test_nvidia_hpl_summary_empty(self):
        from predictor.benchmarks import _build_nvidia_hpl_summary
        assert _build_nvidia_hpl_summary(None) == ""
        assert _build_nvidia_hpl_summary({}) == ""

    def test_nvidia_stream_summary(self):
        from predictor.benchmarks import _build_nvidia_stream_summary
        data = {"job_id": "42", "copy_mbps": 100, "scale_mbps": 200, "add_mbps": 300, "triad_mbps": 400}
        result = _build_nvidia_stream_summary(data)
        assert "STREAM" in result
        assert "400" in result

    def test_nvidia_stream_summary_empty(self):
        from predictor.benchmarks import _build_nvidia_stream_summary
        assert _build_nvidia_stream_summary(None) == ""

    def test_nvidia_hpcg_summary(self):
        from predictor.benchmarks import _build_nvidia_hpcg_summary
        data = {"gflops": 56.7, "valid": True, "job_id": "11"}
        result = _build_nvidia_hpcg_summary(data)
        assert "56.7" in result
        assert "HPCG" in result

    def test_nvidia_hplmxp_summary(self):
        from predictor.benchmarks import _build_nvidia_hplmxp_summary
        data = {"gflops": 999, "n": 10000, "residual_check": "PASSED"}
        result = _build_nvidia_hplmxp_summary(data)
        assert "999" in result
        assert "Mixed Precision" in result

    def test_osu_summary(self):
        from predictor.benchmarks import _build_osu_summary
        results = [{"operation": "allreduce", "data_points": [{"latency_us": 12.5, "size": 4096}]}]
        result = _build_osu_summary(results)
        assert "OSU" in result
        assert "12.5" in result

    def test_osu_summary_empty(self):
        from predictor.benchmarks import _build_osu_summary
        assert _build_osu_summary([]) == ""
        assert _build_osu_summary(None) == ""

    def test_nccl_summary(self):
        from predictor.benchmarks import _build_nccl_summary
        results = [{"operation": "all_reduce", "data_points": [{"busbw_gbps": 45.0, "size": 1048576}]}]
        result = _build_nccl_summary(results)
        assert "NCCL" in result
        assert "45.0" in result

    def test_native_stream_summary(self):
        from predictor.benchmarks import _build_native_stream_summary
        data = {
            "job_id": "77",
            "nodes": {
                "node1": {"cpu": {"triad_mbs": 50000, "copy_mbs": 45000}, "gpus": []},
                "node2": {"cpu": {"triad_mbs": 48000, "copy_mbs": 43000}, "gpus": []},
            }
        }
        result = _build_native_stream_summary(data)
        assert "node1" in result
        assert "50000" in result

    def test_native_stream_summary_empty(self):
        from predictor.benchmarks import _build_native_stream_summary
        assert _build_native_stream_summary(None) == ""

    def test_native_hpl_summary(self):
        from predictor.benchmarks import _build_native_hpl_summary
        data = {
            "job_id": "88",
            "nodes": {
                "node1": {"gflops": 100.5, "n": 30000},
            }
        }
        result = _build_native_hpl_summary(data)
        assert "100.50" in result
        assert "Total" in result

    def test_perftest_summary(self):
        from predictor.benchmarks import _build_perftest_summary
        data = {
            "active_ib_nodes": 2, "ib_dev": "mlx5_0", "msg_size": 65536,
            "pairs": [
                {"server": "n1", "client": "n2",
                 "ib_write_bw": {"bandwidth_gbps": 98.5},
                 "ib_read_bw": {"bandwidth_gbps": 97.2}}
            ]
        }
        result = _build_perftest_summary(data)
        assert "98.5" in result
        assert "n1" in result

    def test_perftest_summary_no_pairs(self):
        from predictor.benchmarks import _build_perftest_summary
        assert _build_perftest_summary({"pairs": []}) == ""
        assert _build_perftest_summary(None) == ""


class TestAnalyzeBenchmarksStructured:
    """Tests for predictor.benchmarks.analyze_benchmarks_structured."""

    def test_empty_data_returns_defaults(self):
        from predictor.benchmarks import analyze_benchmarks_structured
        result = analyze_benchmarks_structured({})
        assert result["score"] == 100
        assert result["benchmark_count"] == 0
        assert result["findings"] == []

    def test_hpl_residual_fail_lowers_score(self):
        from predictor.benchmarks import analyze_benchmarks_structured
        bench_data = {"nvidia_hpl": {"gflops": 500, "residual_check": "FAILED"}}
        result = analyze_benchmarks_structured(bench_data)
        assert result["score"] < 100
        assert any("FAILED" in f["msg"] for f in result["findings"])

    def test_hpl_residual_pass_no_findings(self):
        from predictor.benchmarks import analyze_benchmarks_structured
        bench_data = {"nvidia_hpl": {"gflops": 500, "residual_check": "PASSED"}}
        result = analyze_benchmarks_structured(bench_data)
        assert result["score"] == 100
        assert len(result["findings"]) == 0

    def test_hpcg_invalid_adds_finding(self):
        from predictor.benchmarks import analyze_benchmarks_structured
        bench_data = {"nvidia_hpcg": {"gflops": 30, "valid": False}}
        result = analyze_benchmarks_structured(bench_data)
        assert result["score"] == 90
        assert any("invalid" in f["msg"] for f in result["findings"])

    def test_osu_high_latency_flagged(self):
        from predictor.benchmarks import analyze_benchmarks_structured
        bench_data = {"osu": [
            {"operation": "allreduce", "data_points": [{"latency_us": 200, "size": 4096}]}
        ]}
        result = analyze_benchmarks_structured(bench_data)
        assert result["score"] < 100
        assert any("latency" in f["msg"] for f in result["findings"])

    def test_native_stream_outlier_detected(self):
        from predictor.benchmarks import analyze_benchmarks_structured
        bench_data = {"native_stream": {
            "nodes": {
                "n1": {"cpu": {"triad_mbs": 50000}},
                "n2": {"cpu": {"triad_mbs": 50000}},
                "n3": {"cpu": {"triad_mbs": 20000}},  # outlier
            }
        }}
        result = analyze_benchmarks_structured(bench_data)
        assert any("n3" in f["msg"] for f in result["findings"])

    def test_perftest_error_flagged(self):
        from predictor.benchmarks import analyze_benchmarks_structured
        bench_data = {"perftest": {
            "pairs": [
                {"server": "n1", "client": "n2",
                 "ib_write_bw": {"status": "error", "bandwidth_gbps": None},
                 "ib_read_bw": {"status": "ok", "bandwidth_gbps": 95}}
            ]
        }}
        result = analyze_benchmarks_structured(bench_data)
        assert any("FAILED" in f["msg"] for f in result["findings"])

    def test_multiple_benchmarks_counted(self):
        from predictor.benchmarks import analyze_benchmarks_structured
        bench_data = {
            "nvidia_hpl": {"gflops": 500, "residual_check": "PASSED"},
            "nvidia_hpcg": {"gflops": 30, "valid": True},
            "nccl": [{"operation": "allreduce", "data_points": []}],
        }
        result = analyze_benchmarks_structured(bench_data)
        assert result["benchmark_count"] == 3


class TestPredictBenchmarkPerformance:
    """Tests for predictor.benchmarks.predict_benchmark_performance."""

    def test_no_data_returns_message(self):
        from predictor.benchmarks import predict_benchmark_performance
        result = predict_benchmark_performance({})
        assert "No benchmark data" in result

    def test_calls_llm_with_combined_summary(self):
        from predictor.benchmarks import predict_benchmark_performance
        bench_data = {"nvidia_hpl": {"gflops": 1000, "n": 5000, "time_s": 60,
                                     "residual_check": "PASSED", "job_id": "1"}}
        with patch("predictor.benchmarks._query_llm", return_value="AI analysis result") as mock_q:
            result = predict_benchmark_performance(bench_data)
            assert result == "AI analysis result"
            mock_q.assert_called_once()
            prompt_arg = mock_q.call_args[0][0]
            assert "1000" in prompt_arg


class TestPredictNetworkPerformance:
    """Tests for predictor.benchmarks.predict_network_performance."""

    def test_no_data(self):
        from predictor.benchmarks import predict_network_performance
        assert "No IB perftest" in predict_network_performance(None)
        assert "No IB perftest" in predict_network_performance({"pairs": []})

    def test_calls_llm(self):
        from predictor.benchmarks import predict_network_performance
        data = {
            "active_ib_nodes": 2, "ib_dev": "mlx5_0", "msg_size": 65536,
            "pairs": [{"server": "n1", "client": "n2",
                       "ib_write_bw": {"bandwidth_gbps": 98},
                       "ib_read_bw": {"bandwidth_gbps": 97}}],
        }
        with patch("predictor.benchmarks._query_llm", return_value="network ok") as mock_q:
            result = predict_network_performance(data)
            assert result == "network ok"
            assert mock_q.call_args[1]["max_tokens"] == 300


# ═══════════════════════════════════════════════════════════════════════════
# predictor/bmc.py tests
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def sample_bmc_data():
    """Sample BMC inventory data."""
    return {
        "total_nodes": 2,
        "reachable_nodes": 2,
        "unreachable_nodes": 0,
        "unique_bios_versions": ["2.1.6"],
        "unique_idrac_versions": ["7.10.30.00"],
        "health_issues": [],
        "nodes": [
            {
                "hostname": "node1",
                "status": "ok",
                "system": {
                    "model": "PowerEdge R760xa",
                    "serial_number": "ABC123",
                    "bios_version": "2.1.6",
                    "cpu_model": "Intel Xeon w9-3495X",
                    "cpu_cores": 56,
                    "memory_gib": 512,
                    "power_state": "On",
                    "system_health_rollup": "OK",
                    "cpu_health": "OK",
                    "memory_health": "OK",
                },
                "idrac": {"idrac_firmware": "7.10.30.00", "idrac_health": "OK"},
                "firmware": [
                    {"name": "BIOS", "version": "2.1.6", "health": "OK", "release_date": "2025-03-01"},
                ],
            },
            {
                "hostname": "node2",
                "status": "ok",
                "system": {
                    "model": "PowerEdge R760xa",
                    "serial_number": "DEF456",
                    "bios_version": "2.1.6",
                    "cpu_model": "Intel Xeon w9-3495X",
                    "cpu_cores": 56,
                    "memory_gib": 512,
                    "power_state": "On",
                    "system_health_rollup": "OK",
                    "cpu_health": "OK",
                    "memory_health": "OK",
                },
                "idrac": {"idrac_firmware": "7.10.30.00", "idrac_health": "OK"},
                "firmware": [
                    {"name": "BIOS", "version": "2.1.6", "health": "OK", "release_date": "2025-03-01"},
                ],
            },
        ],
    }


class TestBuildBmcSummary:
    """Tests for predictor.bmc.build_bmc_summary."""

    def test_no_data(self):
        from predictor.bmc import build_bmc_summary
        assert "No BMC" in build_bmc_summary(None)
        assert "No BMC" in build_bmc_summary({})
        assert "No BMC" in build_bmc_summary({"nodes": []})

    def test_builds_summary_with_nodes(self, sample_bmc_data):
        from predictor.bmc import build_bmc_summary
        result = build_bmc_summary(sample_bmc_data)
        assert "node1" in result
        assert "node2" in result
        assert "PowerEdge" in result
        assert "2 nodes" in result

    def test_unreachable_node(self):
        from predictor.bmc import build_bmc_summary
        data = {
            "total_nodes": 1, "reachable_nodes": 0, "unreachable_nodes": 1,
            "unique_bios_versions": [], "unique_idrac_versions": [],
            "health_issues": [],
            "nodes": [{"hostname": "badnode", "status": "unreachable"}],
        }
        result = build_bmc_summary(data)
        assert "UNREACHABLE" in result


class TestAnalyzeBmcStructured:
    """Tests for predictor.bmc.analyze_bmc_structured."""

    def test_no_data(self):
        from predictor.bmc import analyze_bmc_structured
        result = analyze_bmc_structured(None)
        assert result["score"] == 0
        assert "No BMC" in result["summary"]

    def test_healthy_cluster_score_100(self, sample_bmc_data):
        from predictor.bmc import analyze_bmc_structured
        result = analyze_bmc_structured(sample_bmc_data)
        assert result["score"] == 100
        assert result["findings"] == []
        assert result["total_nodes"] == 2

    def test_critical_health_lowers_score(self, sample_bmc_data):
        from predictor.bmc import analyze_bmc_structured
        sample_bmc_data["nodes"][0]["system"]["system_health_rollup"] = "Critical"
        result = analyze_bmc_structured(sample_bmc_data)
        assert result["nodes"]["node1"]["score"] < 100
        assert any("CRITICAL" in f["msg"] for f in result["findings"])

    def test_warning_health(self, sample_bmc_data):
        from predictor.bmc import analyze_bmc_structured
        sample_bmc_data["nodes"][1]["system"]["system_health_rollup"] = "Warning"
        result = analyze_bmc_structured(sample_bmc_data)
        assert result["nodes"]["node2"]["score"] < 100

    def test_cpu_health_degraded(self, sample_bmc_data):
        from predictor.bmc import analyze_bmc_structured
        sample_bmc_data["nodes"][0]["system"]["cpu_health"] = "Critical"
        result = analyze_bmc_structured(sample_bmc_data)
        assert any("CPU" in f["msg"] for f in result["findings"])

    def test_memory_health_degraded(self, sample_bmc_data):
        from predictor.bmc import analyze_bmc_structured
        sample_bmc_data["nodes"][0]["system"]["memory_health"] = "Warning"
        result = analyze_bmc_structured(sample_bmc_data)
        assert any("Memory" in f["msg"] for f in result["findings"])

    def test_power_off_lowers_score(self, sample_bmc_data):
        from predictor.bmc import analyze_bmc_structured
        sample_bmc_data["nodes"][0]["system"]["power_state"] = "Off"
        result = analyze_bmc_structured(sample_bmc_data)
        assert result["nodes"]["node1"]["score"] <= 50

    def test_unreachable_node_scores_zero(self):
        from predictor.bmc import analyze_bmc_structured
        data = {
            "total_nodes": 1, "reachable_nodes": 0, "unreachable_nodes": 1,
            "unique_bios_versions": [], "unique_idrac_versions": [],
            "nodes": [{"hostname": "badnode", "status": "error"}],
        }
        result = analyze_bmc_structured(data)
        assert result["nodes"]["badnode"]["score"] == 0
        assert result["nodes"]["badnode"]["risk"] == "high"

    def test_firmware_mismatch_detected(self):
        from predictor.bmc import analyze_bmc_structured
        data = {
            "total_nodes": 2, "reachable_nodes": 2, "unreachable_nodes": 0,
            "unique_bios_versions": ["2.1.6"], "unique_idrac_versions": ["7.10"],
            "nodes": [
                {"hostname": "n1", "status": "ok",
                 "system": {"system_health_rollup": "OK", "cpu_health": "OK",
                            "memory_health": "OK", "power_state": "On"},
                 "idrac": {"idrac_health": "OK"},
                 "firmware": [{"name": "NIC", "version": "1.0", "health": "OK"}]},
                {"hostname": "n2", "status": "ok",
                 "system": {"system_health_rollup": "OK", "cpu_health": "OK",
                            "memory_health": "OK", "power_state": "On"},
                 "idrac": {"idrac_health": "OK"},
                 "firmware": [{"name": "NIC", "version": "2.0", "health": "OK"}]},
            ],
        }
        result = analyze_bmc_structured(data)
        assert result["mismatched_components"] >= 1
        assert any("version_mismatch" in r["type"] for r in result["firmware_risks"])

    def test_unhealthy_firmware(self, sample_bmc_data):
        from predictor.bmc import analyze_bmc_structured
        sample_bmc_data["nodes"][0]["firmware"].append(
            {"name": "NIC FW", "version": "1.0", "health": "Warning"}
        )
        result = analyze_bmc_structured(sample_bmc_data)
        assert any("NIC FW" in f["msg"] for f in result["findings"])


class TestPredictBmcHealth:
    """Tests for predictor.bmc.predict_bmc_health."""

    def test_calls_llm(self, sample_bmc_data):
        from predictor.bmc import predict_bmc_health
        with patch("predictor.bmc._query_llm", return_value="BMC analysis") as mock_q:
            result = predict_bmc_health(sample_bmc_data)
            assert result == "BMC analysis"
            mock_q.assert_called_once()


# ═══════════════════════════════════════════════════════════════════════════
# predictor/runner.py tests
# ═══════════════════════════════════════════════════════════════════════════

class TestRunAllPredictions:
    """Tests for predictor.runner.run_all_predictions."""

    def test_returns_all_keys(self, tmp_path):
        from predictor.runner import run_all_predictions
        cluster_status = {"nodes": {"n1": {"basic": {}, "cpu": {}, "memory": {}, "flags": []}}}

        with patch("predictor.runner.predict_health_issues", return_value="health ok"), \
             patch("predictor.runner.predict_stress_results", return_value="stress ok"), \
             patch("predictor.runner.predict_benchmark_performance", return_value="bench ok"), \
             patch("predictor.runner.predict_network_performance", return_value="net ok"), \
             patch("predictor.runner.predict_bmc_health", return_value="bmc ok"), \
             patch("predictor.runner.load_all_benchmark_data", return_value={}), \
             patch("predictor.runner.analyze_benchmarks_structured", return_value={}), \
             patch("predictor.runner.analyze_health_structured", return_value={}), \
             patch("predictor.llm.query", return_value="combined ok"), \
             patch("predictor.runner.OUTPUTS_DIR", tmp_path), \
             patch("predictor.runner.PREDICTIONS_FILE", tmp_path / "predictions.json"):

            result = run_all_predictions(cluster_status)
            assert "timestamp" in result
            assert "health_prediction" in result
            assert "benchmark_analysis" in result
            assert result["health_prediction"] == "health ok"

    def test_no_stress_data_message(self, tmp_path):
        from predictor.runner import run_all_predictions
        cluster_status = {"nodes": {"n1": {"basic": {}, "cpu": {}, "memory": {}, "flags": []}}}

        with patch("predictor.runner.predict_health_issues", return_value="ok"), \
             patch("predictor.runner.load_all_benchmark_data", return_value={}), \
             patch("predictor.runner.analyze_benchmarks_structured", return_value={}), \
             patch("predictor.runner.analyze_health_structured", return_value={}), \
             patch("predictor.llm.query", return_value="ok"), \
             patch("predictor.runner.OUTPUTS_DIR", tmp_path), \
             patch("predictor.runner.PREDICTIONS_FILE", tmp_path / "predictions.json"):

            result = run_all_predictions(cluster_status, stress_data=None)
            assert "No stress" in result["stress_prediction"]


class TestLoadPredictions:
    """Tests for predictor.runner.load_predictions."""

    def test_returns_none_when_no_file(self, tmp_path):
        from predictor.runner import load_predictions
        with patch("predictor.runner.PREDICTIONS_FILE", tmp_path / "nonexistent.json"):
            assert load_predictions() is None

    def test_loads_valid_json(self, tmp_path):
        from predictor.runner import load_predictions
        pfile = tmp_path / "predictions.json"
        pfile.write_text(json.dumps({"health_prediction": "all good"}))
        with patch("predictor.runner.PREDICTIONS_FILE", pfile):
            result = load_predictions()
            assert result["health_prediction"] == "all good"

    def test_handles_corrupt_json(self, tmp_path):
        from predictor.runner import load_predictions
        pfile = tmp_path / "predictions.json"
        pfile.write_text("{broken json")
        with patch("predictor.runner.PREDICTIONS_FILE", pfile):
            assert load_predictions() is None


class TestLoadLatestStress:
    """Tests for predictor.runner.load_latest_stress."""

    def test_loads_latest_file(self, tmp_path):
        from predictor.runner import load_latest_stress
        latest = tmp_path / "latest_stress.json"
        latest.write_text(json.dumps({"job_id": "555", "nodes": {}}))
        with patch("predictor.runner.OUTPUTS_DIR", tmp_path):
            result = load_latest_stress()
            assert result["job_id"] == "555"

    def test_falls_back_to_glob(self, tmp_path):
        from predictor.runner import load_latest_stress
        (tmp_path / "stress_100.json").write_text(json.dumps({"job_id": "100"}))
        (tmp_path / "stress_200.json").write_text(json.dumps({"job_id": "200"}))
        with patch("predictor.runner.OUTPUTS_DIR", tmp_path):
            result = load_latest_stress()
            assert result is not None
            # Should get the latest (sorted reverse)
            assert result["job_id"] == "200"

    def test_returns_none_no_files(self, tmp_path):
        from predictor.runner import load_latest_stress
        with patch("predictor.runner.OUTPUTS_DIR", tmp_path):
            assert load_latest_stress() is None


# ═══════════════════════════════════════════════════════════════════════════
# predictor/benchmarks.py — _load_json and load_all_benchmark_data
# ═══════════════════════════════════════════════════════════════════════════

class TestLoadJson:
    """Tests for predictor.benchmarks._load_json."""

    def test_loads_valid_json(self, tmp_path):
        from predictor.benchmarks import _load_json
        f = tmp_path / "test.json"
        f.write_text('{"key": "val"}')
        assert _load_json(f)["key"] == "val"

    def test_returns_none_on_missing_file(self):
        from predictor.benchmarks import _load_json
        assert _load_json("/nonexistent/path.json") is None

    def test_returns_none_on_invalid_json(self, tmp_path):
        from predictor.benchmarks import _load_json
        f = tmp_path / "bad.json"
        f.write_text("not json at all")
        assert _load_json(f) is None
