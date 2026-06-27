"""Tests for fault injection scenarios."""

import pytest

from ucie_checker.checker import ProtocolChecker, Severity
from ucie_checker.fault_injector import FaultInjector
from ucie_checker.ltssm import LTSSMState, UCIeLTSSM


class TestScenarioRegistry:
    def test_all_scenarios_are_listed(self):
        scenarios = FaultInjector.available_scenarios()
        assert "happy_path" in scenarios
        assert "mbtrain_timeout" in scenarios
        assert "illegal_jump" in scenarios
        assert "retrain_loop" in scenarios

    def test_unknown_scenario_raises(self):
        ltssm = UCIeLTSSM()
        injector = FaultInjector(ltssm)
        with pytest.raises(ValueError, match="Unknown scenario"):
            injector.run_scenario("nonexistent")


class TestHappyPathScenario:
    def test_happy_path_passes_checker(self):
        ltssm = UCIeLTSSM()
        checker = ProtocolChecker()
        checker.attach(ltssm)
        injector = FaultInjector(ltssm)

        injector.run_scenario("happy_path")
        report = checker.report()
        assert report.passed


class TestFaultScenarios:
    """Each fault scenario should produce the expected violations."""

    def test_mbtrain_timeout_produces_timeout_error(self):
        ltssm = UCIeLTSSM()
        checker = ProtocolChecker()
        checker.attach(ltssm)
        FaultInjector(ltssm).run_scenario("mbtrain_timeout")

        report = checker.report()
        assert not report.passed
        assert report.error_count >= 1

    def test_illegal_jump_produces_illegal_transition(self):
        ltssm = UCIeLTSSM()
        checker = ProtocolChecker()
        checker.attach(ltssm)
        FaultInjector(ltssm).run_scenario("illegal_jump")

        report = checker.report()
        assert not report.passed

    def test_retrain_loop_produces_retry_error(self):
        ltssm = UCIeLTSSM()
        checker = ProtocolChecker()
        checker.attach(ltssm)
        FaultInjector(ltssm).run_scenario("retrain_loop")

        report = checker.report()
        assert not report.passed

    def test_skip_sideband_produces_errors(self):
        ltssm = UCIeLTSSM()
        checker = ProtocolChecker()
        checker.attach(ltssm)
        FaultInjector(ltssm).run_scenario("skip_sideband")

        report = checker.report()
        assert not report.passed

    def test_late_reset_produces_warning(self):
        ltssm = UCIeLTSSM()
        checker = ProtocolChecker()
        checker.attach(ltssm)
        FaultInjector(ltssm).run_scenario("late_reset")

        report = checker.report()
        assert report.warning_count >= 1

    def test_param_mismatch_is_legal_recovery(self):
        ltssm = UCIeLTSSM()
        checker = ProtocolChecker()
        checker.attach(ltssm)
        FaultInjector(ltssm).run_scenario("param_mismatch")

        report = checker.report()
        assert report.passed

    def test_retrain_recovery_succeeds(self):
        ltssm = UCIeLTSSM()
        checker = ProtocolChecker()
        checker.attach(ltssm)
        FaultInjector(ltssm).run_scenario("retrain_recovery")

        report = checker.report()
        # Retrain from ACTIVE produces a warning (retry count) but no error
        assert report.error_count == 0
        assert ltssm.state == LTSSMState.ACTIVE
