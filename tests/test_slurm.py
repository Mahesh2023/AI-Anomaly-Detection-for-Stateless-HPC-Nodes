"""
tests/test_slurm.py — Tests for benchmarks/_slurm.py.

Covers: parse_job_id and dos2unix helpers.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from benchmarks._slurm import dos2unix, parse_job_id

# =====================================================================
# parse_job_id
# =====================================================================

class TestParseJobId:
    """Tests for parse_job_id."""

    def test_valid_sbatch_output(self):
        """Standard sbatch output should return the job ID string."""
        output = "Submitted batch job 12345\n"
        assert parse_job_id(output) == "12345"

    def test_multiline_output(self):
        """Should find the job ID even in multiline output."""
        output = (
            "sbatch: Partition set to 'batch'\n"
            "sbatch: Using default QOS\n"
            "Submitted batch job 67890\n"
        )
        assert parse_job_id(output) == "67890"

    def test_large_job_id(self):
        """Should handle very large job IDs."""
        output = "Submitted batch job 9999999\n"
        assert parse_job_id(output) == "9999999"

    def test_single_digit_id(self):
        """Should handle single-digit job IDs."""
        output = "Submitted batch job 1\n"
        assert parse_job_id(output) == "1"

    def test_raises_on_no_match(self):
        """Should raise RuntimeError when no job ID is found."""
        with pytest.raises(RuntimeError, match="Could not parse job ID"):
            parse_job_id("Error: sbatch failed\n")

    def test_raises_on_empty(self):
        """Should raise RuntimeError on empty string."""
        with pytest.raises(RuntimeError, match="Could not parse job ID"):
            parse_job_id("")

    def test_raises_on_partial_match(self):
        """Should raise if 'Submitted batch job' is present but no number follows."""
        with pytest.raises(RuntimeError, match="Could not parse job ID"):
            parse_job_id("Submitted batch job \n")

    def test_ignores_non_sbatch_numbers(self):
        """Numbers not in the sbatch pattern should not be matched."""
        with pytest.raises(RuntimeError, match="Could not parse job ID"):
            parse_job_id("Job 12345 is pending\n")

    def test_with_surrounding_text(self):
        """Job ID should be extracted even with surrounding text."""
        output = "INFO: Submitted batch job 54321 on partition batch\n"
        assert parse_job_id(output) == "54321"

    def test_returns_string_not_int(self):
        """Return value should be a string, not an integer."""
        output = "Submitted batch job 42\n"
        result = parse_job_id(output)
        assert isinstance(result, str)
        assert result == "42"


# =====================================================================
# dos2unix
# =====================================================================

class TestDos2Unix:
    """Tests for the dos2unix helper."""

    def test_converts_crlf_to_lf(self, tmp_path):
        """Should convert \\r\\n to \\n."""
        fp = tmp_path / "script.sh"
        fp.write_bytes(b"#!/bin/bash\r\necho hello\r\n")
        dos2unix(str(fp))
        assert fp.read_bytes() == b"#!/bin/bash\necho hello\n"

    def test_converts_cr_to_lf(self, tmp_path):
        """Should convert bare \\r (old Mac) to \\n."""
        fp = tmp_path / "script.sh"
        fp.write_bytes(b"line1\rline2\r")
        dos2unix(str(fp))
        assert fp.read_bytes() == b"line1\nline2\n"

    def test_leaves_lf_unchanged(self, tmp_path):
        """Already-Unix files should be unchanged."""
        fp = tmp_path / "script.sh"
        content = b"#!/bin/bash\necho hello\n"
        fp.write_bytes(content)
        dos2unix(str(fp))
        assert fp.read_bytes() == content

    def test_raises_on_missing_file(self, tmp_path):
        """Should raise FileNotFoundError for non-existent file."""
        with pytest.raises(FileNotFoundError):
            dos2unix(str(tmp_path / "nope.sh"))

    def test_empty_file(self, tmp_path):
        """Empty file should remain empty."""
        fp = tmp_path / "empty.sh"
        fp.write_bytes(b"")
        dos2unix(str(fp))
        assert fp.read_bytes() == b""

    def test_mixed_line_endings(self, tmp_path):
        """File with mixed \\r\\n and \\n should normalize all to \\n."""
        fp = tmp_path / "mixed.sh"
        fp.write_bytes(b"line1\r\nline2\nline3\r\nline4\n")
        dos2unix(str(fp))
        assert fp.read_bytes() == b"line1\nline2\nline3\nline4\n"
