"""Tests for trace file parsing and writing."""

import tempfile
from pathlib import Path

import pytest

from ucie_checker.ltssm import LTSSMState, UCIeLTSSM
from ucie_checker.trace_parser import parse_csv_trace, write_csv_trace


class TestTraceRoundTrip:
    def test_write_then_read_preserves_data(self):
        ltssm = UCIeLTSSM()
        original = ltssm.train()

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False
        ) as f:
            trace_path = Path(f.name)

        try:
            write_csv_trace(original, trace_path)
            loaded = parse_csv_trace(trace_path)

            assert len(loaded) == len(original)
            for orig, load in zip(original, loaded):
                assert orig.from_state == load.from_state
                assert orig.to_state == load.to_state
                assert abs(orig.timestamp_us - load.timestamp_us) < 0.2
        finally:
            trace_path.unlink(missing_ok=True)


class TestParseErrors:
    def test_invalid_state_raises(self):
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False
        ) as f:
            f.write("timestamp_us,from_state,to_state,reason\n")
            f.write("100.0,RESET,BOGUS_STATE,test\n")
            trace_path = Path(f.name)

        try:
            with pytest.raises(ValueError, match="invalid state name"):
                parse_csv_trace(trace_path)
        finally:
            trace_path.unlink(missing_ok=True)

    def test_missing_file_raises(self):
        with pytest.raises(FileNotFoundError):
            parse_csv_trace("nonexistent_file.csv")
