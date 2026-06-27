"""Tests for UCIe protocol compliance checker."""

import pytest

from ucie_checker.checker import (
    CheckerReport,
    ProtocolChecker,
    Severity,
    ViolationType,
)
from ucie_checker.ltssm import LTSSMState, UCIeLTSSM


class TestHappyPathCheck:
    def test_happy_path_has_no_errors(self):
        ltssm = UCIeLTSSM()
        checker = ProtocolChecker()
        checker.attach(ltssm)
        ltssm.train()
        report = checker.report()
        assert report.passed
        assert report.error_count == 0

    def test_happy_path_visits_all_major_states(self):
        ltssm = UCIeLTSSM()
        checker = ProtocolChecker()
        checker.attach(ltssm)
        ltssm.train()
        report = checker.report()
        required = {LTSSMState.RESET, LTSSMState.SBINIT, LTSSMState.MBINIT,
                    LTSSMState.MBTRAIN, LTSSMState.ACTIVE}
        assert required.issubset(report.states_visited)


class TestIllegalTransition:
    def test_illegal_jump_detected(self):
        ltssm = UCIeLTSSM()
        checker = ProtocolChecker()
        checker.attach(ltssm)

        ltssm.advance(LTSSMState.SBINIT, "normal", 100)
        ltssm.advance(LTSSMState.ACTIVE, "illegal jump", 50)

        report = checker.report()
        assert not report.passed
        illegal = [v for v in report.violations
                   if v.violation_type == ViolationType.ILLEGAL_TRANSITION]
        assert len(illegal) >= 1


class TestTimeoutViolation:
    def test_timeout_detected(self):
        ltssm = UCIeLTSSM()
        checker = ProtocolChecker()
        checker.attach(ltssm)

        ltssm.advance(LTSSMState.SBINIT, "normal", 100)
        ltssm.advance(LTSSMState.SBINIT_PARAM, "SB detected", 500)
        # SBINIT_PARAM timeout is 4000 us — exceed it
        ltssm.advance(LTSSMState.SBINIT_DONE, "late completion", 5000)

        report = checker.report()
        timeouts = [v for v in report.violations
                    if v.violation_type == ViolationType.TIMEOUT_EXCEEDED]
        assert len(timeouts) == 1
        assert timeouts[0].severity == Severity.ERROR


class TestRetryLimit:
    def test_excessive_retries_detected(self):
        ltssm = UCIeLTSSM()
        checker = ProtocolChecker()
        checker.attach(ltssm)

        # Get to eye check normally
        ltssm.advance(LTSSMState.SBINIT, "start", 100)
        ltssm.advance(LTSSMState.SBINIT_PARAM, "param", 500)
        ltssm.advance(LTSSMState.SBINIT_DONE, "done", 200)
        ltssm.advance(LTSSMState.MBINIT, "mb", 50)
        ltssm.advance(LTSSMState.MBINIT_CALIB, "cal", 300)
        ltssm.advance(LTSSMState.MBINIT_REPAIRCLK, "clk", 500)
        ltssm.advance(LTSSMState.MBINIT_REPAIRVAL, "val", 200)
        ltssm.advance(LTSSMState.MBTRAIN, "train", 100)
        ltssm.advance(LTSSMState.MBTRAIN_DESKEW, "deskew", 400)
        ltssm.advance(LTSSMState.MBTRAIN_EYECHECK, "eye", 800)

        # Fail eye check 4 times (exceeds max 3)
        for _ in range(4):
            ltssm.advance(LTSSMState.MBTRAIN_DESKEW, "eye fail", 300)
            ltssm.advance(LTSSMState.MBTRAIN_EYECHECK, "retry", 600)

        report = checker.report()
        retry_violations = [v for v in report.violations
                            if v.violation_type == ViolationType.RETRY_LIMIT]
        errors = [v for v in retry_violations if v.severity == Severity.ERROR]
        assert len(errors) >= 1


class TestMissingPrerequisite:
    def test_skip_sideband_detected(self):
        ltssm = UCIeLTSSM()
        checker = ProtocolChecker()
        checker.attach(ltssm)

        ltssm.advance(LTSSMState.MBINIT, "skip SB", 100)

        report = checker.report()
        prereq = [v for v in report.violations
                  if v.violation_type == ViolationType.MISSING_PREREQUISITE]
        assert len(prereq) >= 1


class TestTraceValidation:
    def test_check_trace_method(self):
        ltssm = UCIeLTSSM()
        transitions = ltssm.train()

        checker = ProtocolChecker()
        report = checker.check_trace(transitions)
        assert report.passed
        assert report.transitions_checked == len(transitions)


class TestCheckerReport:
    def test_report_str_contains_status(self):
        report = CheckerReport()
        assert "PASS" in str(report)

    def test_report_str_shows_fail(self):
        ltssm = UCIeLTSSM()
        checker = ProtocolChecker()
        checker.attach(ltssm)
        ltssm.advance(LTSSMState.ACTIVE, "illegal", 100)
        report = checker.report()
        assert "FAIL" in str(report)
