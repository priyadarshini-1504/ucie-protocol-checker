"""Fault injection for UCIe LTSSM verification scenarios.

Provides pre-built failure scenarios that exercise error-recovery paths
in the LTSSM. Each scenario drives the state machine through a specific
failure mode and verifies the protocol checker catches the violation.

This is the verification-environment equivalent of a UVM stimulus generator
with error injection sequences.
"""

from __future__ import annotations

from enum import Enum, auto
from dataclasses import dataclass

from .ltssm import LTSSMState, Transition, UCIeLTSSM


class FaultType(Enum):
    """Categories of injectable faults."""

    TIMEOUT = auto()            # State held beyond spec timeout
    ILLEGAL_JUMP = auto()       # Force an illegal state transition
    RETRAIN_LOOP = auto()       # Repeated retraining cycles
    SKIP_PREREQUISITE = auto()  # Jump past required training phases
    LATE_RESET = auto()         # Reset from deep in training sequence
    PARAM_MISMATCH = auto()     # Parameter negotiation failure


@dataclass
class FaultScenario:
    """A named fault injection scenario with expected violations."""

    name: str
    fault_type: FaultType
    description: str
    expected_violation_count: int


class FaultInjector:
    """Drive the LTSSM through specific failure scenarios.

    Each ``run_*`` method injects a fault into the training sequence
    and returns the transitions for checker validation.
    """

    def __init__(self, ltssm: UCIeLTSSM) -> None:
        self._ltssm = ltssm

    def run_scenario(self, scenario_name: str) -> list[Transition]:
        """Run a named scenario. Returns the transition history."""
        scenarios = {
            "happy_path": self.run_happy_path,
            "mbtrain_timeout": self.run_mbtrain_timeout,
            "illegal_jump": self.run_illegal_jump,
            "retrain_loop": self.run_retrain_loop,
            "skip_sideband": self.run_skip_sideband,
            "late_reset": self.run_late_reset,
            "param_mismatch": self.run_param_mismatch,
            "retrain_recovery": self.run_retrain_recovery,
        }

        runner = scenarios.get(scenario_name)
        if runner is None:
            raise ValueError(
                f"Unknown scenario '{scenario_name}'. "
                f"Available: {sorted(scenarios)}"
            )

        self._ltssm.reset()
        runner()
        return self._ltssm.history

    @staticmethod
    def available_scenarios() -> dict[str, FaultScenario]:
        """Return metadata for all available scenarios."""
        return {
            "happy_path": FaultScenario(
                name="happy_path",
                fault_type=FaultType.TIMEOUT,  # N/A
                description="Normal training flow, no faults injected",
                expected_violation_count=0,
            ),
            "mbtrain_timeout": FaultScenario(
                name="mbtrain_timeout",
                fault_type=FaultType.TIMEOUT,
                description="MBTRAIN_DESKEW exceeds spec timeout before reset",
                expected_violation_count=1,
            ),
            "illegal_jump": FaultScenario(
                name="illegal_jump",
                fault_type=FaultType.ILLEGAL_JUMP,
                description="Direct jump from SBINIT to ACTIVE (skipping training)",
                expected_violation_count=2,  # illegal + missing prerequisite
            ),
            "retrain_loop": FaultScenario(
                name="retrain_loop",
                fault_type=FaultType.RETRAIN_LOOP,
                description="Repeated eye-check failures causing 5 retrain cycles",
                expected_violation_count=3,  # warnings + error at limit
            ),
            "skip_sideband": FaultScenario(
                name="skip_sideband",
                fault_type=FaultType.SKIP_PREREQUISITE,
                description="Jump from RESET directly to MBINIT",
                expected_violation_count=2,
            ),
            "late_reset": FaultScenario(
                name="late_reset",
                fault_type=FaultType.LATE_RESET,
                description="Reset triggered during LINKINIT_PARAM",
                expected_violation_count=1,
            ),
            "param_mismatch": FaultScenario(
                name="param_mismatch",
                fault_type=FaultType.PARAM_MISMATCH,
                description="Parameter negotiation fails during SBINIT_PARAM",
                expected_violation_count=0,  # spec-legal failure path
            ),
            "retrain_recovery": FaultScenario(
                name="retrain_recovery",
                fault_type=FaultType.RETRAIN_LOOP,
                description="Single retrain from ACTIVE that succeeds",
                expected_violation_count=0,
            ),
        }

    def run_happy_path(self) -> None:
        """Normal training: RESET -> ... -> ACTIVE."""
        self._ltssm.train()

    def run_mbtrain_timeout(self) -> None:
        """MBTRAIN_DESKEW exceeds its timeout before falling back to RESET."""
        ltssm = self._ltssm
        ltssm.advance(LTSSMState.SBINIT, "Reset deassert", 100)
        ltssm.advance(LTSSMState.SBINIT_PARAM, "SB detected", 500)
        ltssm.advance(LTSSMState.SBINIT_DONE, "Params OK", 200)
        ltssm.advance(LTSSMState.MBINIT, "To MB init", 50)
        ltssm.advance(LTSSMState.MBINIT_CALIB, "Calibration", 300)
        ltssm.advance(LTSSMState.MBINIT_REPAIRCLK, "Calib done", 500)
        ltssm.advance(LTSSMState.MBINIT_REPAIRVAL, "Clk OK", 200)
        ltssm.advance(LTSSMState.MBTRAIN, "To training", 100)
        ltssm.advance(LTSSMState.MBTRAIN_DESKEW, "Begin deskew", 400)
        # Deskew hangs — exceed 8000 us timeout
        ltssm.advance(LTSSMState.RESET, "Deskew timeout", 12000.0)

    def run_illegal_jump(self) -> None:
        """Illegal: jump from SBINIT directly to ACTIVE."""
        ltssm = self._ltssm
        ltssm.advance(LTSSMState.SBINIT, "Reset deassert", 100)
        ltssm.advance(LTSSMState.ACTIVE, "ILLEGAL: skip all training", 50)

    def run_retrain_loop(self) -> None:
        """Eye check repeatedly fails, causing excessive retraining."""
        ltssm = self._ltssm
        # Get to MBTRAIN normally
        ltssm.advance(LTSSMState.SBINIT, "Reset deassert", 100)
        ltssm.advance(LTSSMState.SBINIT_PARAM, "SB detected", 500)
        ltssm.advance(LTSSMState.SBINIT_DONE, "Params OK", 200)
        ltssm.advance(LTSSMState.MBINIT, "To MB init", 50)
        ltssm.advance(LTSSMState.MBINIT_CALIB, "Calibration", 300)
        ltssm.advance(LTSSMState.MBINIT_REPAIRCLK, "Calib done", 500)
        ltssm.advance(LTSSMState.MBINIT_REPAIRVAL, "Clk OK", 200)
        ltssm.advance(LTSSMState.MBTRAIN, "To training", 100)
        ltssm.advance(LTSSMState.MBTRAIN_DESKEW, "Deskew start", 400)
        ltssm.advance(LTSSMState.MBTRAIN_EYECHECK, "Deskew done", 800)

        # Fail eye check 5 times (exceeds max retries of 3)
        for i in range(5):
            ltssm.advance(
                LTSSMState.MBTRAIN_DESKEW,
                f"Eye check failed (attempt {i + 1})", 300,
            )
            ltssm.advance(LTSSMState.MBTRAIN_EYECHECK, "Re-deskew done", 600)

        ltssm.advance(LTSSMState.RESET, "Retry limit exceeded", 100)

    def run_skip_sideband(self) -> None:
        """Skip sideband init entirely — jump RESET -> MBINIT."""
        ltssm = self._ltssm
        ltssm.advance(LTSSMState.MBINIT, "ILLEGAL: skip sideband", 100)

    def run_late_reset(self) -> None:
        """Train almost to completion, then reset from LINKINIT_PARAM."""
        ltssm = self._ltssm
        ltssm.advance(LTSSMState.SBINIT, "Reset deassert", 100)
        ltssm.advance(LTSSMState.SBINIT_PARAM, "SB detected", 500)
        ltssm.advance(LTSSMState.SBINIT_DONE, "Params OK", 200)
        ltssm.advance(LTSSMState.MBINIT, "To MB init", 50)
        ltssm.advance(LTSSMState.MBINIT_CALIB, "Calibration", 300)
        ltssm.advance(LTSSMState.MBINIT_REPAIRCLK, "Calib done", 500)
        ltssm.advance(LTSSMState.MBINIT_REPAIRVAL, "Clk OK", 200)
        ltssm.advance(LTSSMState.MBTRAIN, "To training", 100)
        ltssm.advance(LTSSMState.MBTRAIN_DESKEW, "Deskew start", 400)
        ltssm.advance(LTSSMState.MBTRAIN_EYECHECK, "Deskew done", 800)
        ltssm.advance(LTSSMState.LINKSPEED, "Eye passed", 200)
        ltssm.advance(LTSSMState.LINKINIT, "Speed set", 100)
        ltssm.advance(LTSSMState.LINKINIT_PARAM, "Final params", 150)
        # Unexpected reset at the last stage
        ltssm.advance(LTSSMState.RESET, "Fatal error in final params", 50)

    def run_param_mismatch(self) -> None:
        """Parameter negotiation fails — spec-legal recovery via RESET."""
        ltssm = self._ltssm
        ltssm.advance(LTSSMState.SBINIT, "Reset deassert", 100)
        ltssm.advance(LTSSMState.SBINIT_PARAM, "SB detected", 500)
        ltssm.advance(LTSSMState.RESET, "Param negotiation failed", 200)

    def run_retrain_recovery(self) -> None:
        """Successful retrain from ACTIVE state."""
        ltssm = self._ltssm
        # Train to ACTIVE normally
        ltssm.train()
        # Software-initiated retrain
        ltssm.advance(LTSSMState.RETRAIN, "SW retrain request", 100)
        ltssm.advance(LTSSMState.MBTRAIN, "Re-enter training", 50)
        ltssm.advance(LTSSMState.MBTRAIN_DESKEW, "Re-deskew", 400)
        ltssm.advance(LTSSMState.MBTRAIN_EYECHECK, "Deskew done", 800)
        ltssm.advance(LTSSMState.LINKSPEED, "Eye passed", 200)
        ltssm.advance(LTSSMState.LINKINIT, "Speed confirmed", 100)
        ltssm.advance(LTSSMState.LINKINIT_PARAM, "Final params", 150)
        ltssm.advance(LTSSMState.ACTIVE, "Retrain complete", 200)
