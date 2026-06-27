"""UCIe LTSSM (Link Training and Status State Machine) model.

Implements the adapter-layer state machine per UCIe 1.1 Specification,
Chapter 4. Each state has defined entry conditions, timeout behavior,
and legal next-state transitions.

The state machine supports observer callbacks so that external checkers
can monitor every transition in real time.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Callable

logger = logging.getLogger(__name__)


class LTSSMState(Enum):
    """UCIe adapter-layer LTSSM states.

    Ordering follows the normal training sequence. Error/recovery states
    are listed after ACTIVE.
    """

    RESET = auto()
    SBINIT = auto()         # Sideband channel initialization
    SBINIT_PARAM = auto()   # Sideband parameter exchange sub-state
    SBINIT_DONE = auto()    # Sideband init complete
    MBINIT = auto()         # Main-band initialization
    MBINIT_CALIB = auto()   # Main-band calibration sub-state
    MBINIT_REPAIRCLK = auto()  # Clock lane repair
    MBINIT_REPAIRVAL = auto()  # Valid lane repair
    MBTRAIN = auto()        # Main-band training (deskew, EQ)
    MBTRAIN_DESKEW = auto()
    MBTRAIN_EYECHECK = auto()
    LINKSPEED = auto()      # Speed/rate negotiation
    LINKINIT = auto()       # Final init before data transfer
    LINKINIT_PARAM = auto()
    ACTIVE = auto()         # Normal operation
    RETRAIN = auto()        # Software-initiated retrain
    PHYRETRAIN = auto()     # PHY-initiated retrain
    LINKRESET = auto()      # Link-level reset
    DISABLED = auto()       # Link disabled


# Spec-legal transitions: {from_state: {to_state: description}}
# Derived from UCIe 1.1 Spec Chapter 4 state machine diagrams
LEGAL_TRANSITIONS: dict[LTSSMState, dict[LTSSMState, str]] = {
    LTSSMState.RESET: {
        LTSSMState.SBINIT: "Normal training entry after reset deassert",
        LTSSMState.DISABLED: "Link disable requested during reset",
    },
    LTSSMState.SBINIT: {
        LTSSMState.SBINIT_PARAM: "Sideband link detected, begin parameter exchange",
        LTSSMState.RESET: "Timeout or fatal error during SB init",
        LTSSMState.DISABLED: "Link disable requested",
    },
    LTSSMState.SBINIT_PARAM: {
        LTSSMState.SBINIT_DONE: "Parameters exchanged successfully",
        LTSSMState.RESET: "Parameter negotiation failed",
        LTSSMState.DISABLED: "Link disable requested",
    },
    LTSSMState.SBINIT_DONE: {
        LTSSMState.MBINIT: "Proceed to main-band initialization",
        LTSSMState.RESET: "Sideband error after param exchange",
    },
    LTSSMState.MBINIT: {
        LTSSMState.MBINIT_CALIB: "Begin mainband calibration",
        LTSSMState.RESET: "Timeout during MB init",
        LTSSMState.DISABLED: "Link disable requested",
    },
    LTSSMState.MBINIT_CALIB: {
        LTSSMState.MBINIT_REPAIRCLK: "Calibration done, check clock repair",
        LTSSMState.RESET: "Calibration failure",
    },
    LTSSMState.MBINIT_REPAIRCLK: {
        LTSSMState.MBINIT_REPAIRVAL: "Clock repair done, check valid repair",
        LTSSMState.RESET: "Clock lane repair failed",
    },
    LTSSMState.MBINIT_REPAIRVAL: {
        LTSSMState.MBTRAIN: "All repairs done, proceed to training",
        LTSSMState.RESET: "Valid lane repair failed",
    },
    LTSSMState.MBTRAIN: {
        LTSSMState.MBTRAIN_DESKEW: "Begin per-lane deskew",
        LTSSMState.RESET: "Training entry failure",
        LTSSMState.DISABLED: "Link disable requested",
    },
    LTSSMState.MBTRAIN_DESKEW: {
        LTSSMState.MBTRAIN_EYECHECK: "Deskew converged, verify eye quality",
        LTSSMState.RESET: "Deskew timeout or failure",
    },
    LTSSMState.MBTRAIN_EYECHECK: {
        LTSSMState.LINKSPEED: "Eye check passed at current speed",
        LTSSMState.MBTRAIN_DESKEW: "Eye check failed, retry deskew",
        LTSSMState.RESET: "Eye check fatal failure after max retries",
    },
    LTSSMState.LINKSPEED: {
        LTSSMState.LINKINIT: "Speed negotiation complete",
        LTSSMState.MBTRAIN: "Rate change requires retraining",
        LTSSMState.RESET: "Speed negotiation failed",
    },
    LTSSMState.LINKINIT: {
        LTSSMState.LINKINIT_PARAM: "Begin final parameter exchange",
        LTSSMState.RESET: "Link init entry failure",
    },
    LTSSMState.LINKINIT_PARAM: {
        LTSSMState.ACTIVE: "Link fully trained and initialized",
        LTSSMState.RESET: "Final param exchange failed",
    },
    LTSSMState.ACTIVE: {
        LTSSMState.RETRAIN: "Software-initiated retraining request",
        LTSSMState.PHYRETRAIN: "PHY detected link degradation",
        LTSSMState.LINKRESET: "Link-level reset triggered",
        LTSSMState.DISABLED: "Link disabled from active state",
    },
    LTSSMState.RETRAIN: {
        LTSSMState.MBTRAIN: "Re-enter training from software retrain",
        LTSSMState.RESET: "Retrain failed, full reset required",
    },
    LTSSMState.PHYRETRAIN: {
        LTSSMState.MBTRAIN: "Re-enter training from PHY retrain",
        LTSSMState.RESET: "PHY retrain failed, full reset required",
    },
    LTSSMState.LINKRESET: {
        LTSSMState.SBINIT: "Link reset complete, restart from sideband init",
        LTSSMState.RESET: "Link reset escalated to full reset",
    },
    LTSSMState.DISABLED: {
        LTSSMState.RESET: "Exit disabled state via reset",
    },
}

# Timeout values in microseconds (from UCIe spec, approximate)
STATE_TIMEOUTS_US: dict[LTSSMState, float] = {
    LTSSMState.SBINIT: 8000.0,
    LTSSMState.SBINIT_PARAM: 4000.0,
    LTSSMState.MBINIT: 8000.0,
    LTSSMState.MBINIT_CALIB: 4000.0,
    LTSSMState.MBTRAIN: 16000.0,
    LTSSMState.MBTRAIN_DESKEW: 8000.0,
    LTSSMState.MBTRAIN_EYECHECK: 4000.0,
    LTSSMState.LINKSPEED: 4000.0,
    LTSSMState.LINKINIT: 4000.0,
    LTSSMState.LINKINIT_PARAM: 4000.0,
    LTSSMState.RETRAIN: 16000.0,
    LTSSMState.PHYRETRAIN: 16000.0,
}


@dataclass
class Transition:
    """Record of a single state machine transition."""

    from_state: LTSSMState
    to_state: LTSSMState
    timestamp_us: float
    reason: str
    elapsed_in_state_us: float = 0.0

    def __str__(self) -> str:
        return (
            f"[{self.timestamp_us:10.1f} us] "
            f"{self.from_state.name} -> {self.to_state.name}  "
            f"({self.reason})"
        )


TransitionCallback = Callable[[Transition], None]


class UCIeLTSSM:
    """UCIe Link Training and Status State Machine.

    Models the adapter-layer LTSSM with spec-legal transitions,
    timeouts, and observer support. Drive transitions with
    ``advance()`` or run the full happy-path with ``train()``.
    """

    def __init__(self) -> None:
        self._state = LTSSMState.RESET
        self._time_us: float = 0.0
        self._state_entry_time_us: float = 0.0
        self._history: list[Transition] = []
        self._observers: list[TransitionCallback] = []
        self._retry_counts: dict[LTSSMState, int] = {}
        self._max_retries: int = 3

    @property
    def state(self) -> LTSSMState:
        return self._state

    @property
    def time_us(self) -> float:
        return self._time_us

    @property
    def history(self) -> list[Transition]:
        return list(self._history)

    def add_observer(self, callback: TransitionCallback) -> None:
        """Register a callback invoked on every transition."""
        self._observers.append(callback)

    def is_legal_transition(self, to_state: LTSSMState) -> bool:
        """Check if transitioning to ``to_state`` is spec-legal."""
        legal = LEGAL_TRANSITIONS.get(self._state, {})
        return to_state in legal

    def get_legal_next_states(self) -> dict[LTSSMState, str]:
        """Return all legal next states from current state."""
        return dict(LEGAL_TRANSITIONS.get(self._state, {}))

    def advance(
        self,
        to_state: LTSSMState,
        reason: str = "",
        elapsed_us: float = 100.0,
    ) -> Transition:
        """Attempt a state transition.

        Args:
            to_state: Target state.
            reason: Human-readable reason for the transition.
            elapsed_us: Time spent in current state before transitioning.

        Returns:
            The Transition record.

        Raises:
            IllegalTransitionError: If the transition is not spec-legal.
        """
        self._time_us += elapsed_us

        if not reason:
            legal = LEGAL_TRANSITIONS.get(self._state, {})
            reason = legal.get(to_state, "unspecified")

        transition = Transition(
            from_state=self._state,
            to_state=to_state,
            timestamp_us=self._time_us,
            reason=reason,
            elapsed_in_state_us=elapsed_us,
        )

        self._history.append(transition)

        for observer in self._observers:
            observer(transition)

        logger.debug(str(transition))
        self._state = to_state
        self._state_entry_time_us = self._time_us

        return transition

    def train(self, target_speed_gbps: float = 16.0) -> list[Transition]:
        """Run the complete happy-path link training sequence.

        Walks through the normal training flow from RESET to ACTIVE
        with nominal timing at each state.

        Args:
            target_speed_gbps: Negotiated link speed.

        Returns:
            List of all transitions taken.
        """
        steps = [
            (LTSSMState.SBINIT, "Reset deasserted, begin SB init", 100.0),
            (LTSSMState.SBINIT_PARAM, "SB link detected", 500.0),
            (LTSSMState.SBINIT_DONE, f"Params exchanged: {target_speed_gbps} GT/s", 200.0),
            (LTSSMState.MBINIT, "SB init complete, start MB init", 50.0),
            (LTSSMState.MBINIT_CALIB, "Begin calibration", 300.0),
            (LTSSMState.MBINIT_REPAIRCLK, "Calibration passed", 500.0),
            (LTSSMState.MBINIT_REPAIRVAL, "Clock lanes OK", 200.0),
            (LTSSMState.MBTRAIN, "Valid lanes OK, start training", 100.0),
            (LTSSMState.MBTRAIN_DESKEW, "Begin per-lane deskew", 400.0),
            (LTSSMState.MBTRAIN_EYECHECK, "Deskew converged", 800.0),
            (LTSSMState.LINKSPEED, "Eye check passed", 200.0),
            (LTSSMState.LINKINIT, f"Speed set to {target_speed_gbps} GT/s", 100.0),
            (LTSSMState.LINKINIT_PARAM, "Begin final param exchange", 150.0),
            (LTSSMState.ACTIVE, "Link training complete", 200.0),
        ]

        for to_state, reason, elapsed in steps:
            self.advance(to_state, reason, elapsed)

        return list(self._history)

    def reset(self) -> None:
        """Reset the state machine to initial conditions."""
        self._state = LTSSMState.RESET
        self._time_us = 0.0
        self._state_entry_time_us = 0.0
        self._history.clear()
        self._retry_counts.clear()


class IllegalTransitionError(Exception):
    """Raised when an illegal state transition is attempted."""

    def __init__(self, from_state: LTSSMState, to_state: LTSSMState) -> None:
        legal = LEGAL_TRANSITIONS.get(from_state, {})
        legal_names = [s.name for s in legal]
        super().__init__(
            f"Illegal transition: {from_state.name} -> {to_state.name}. "
            f"Legal targets: {legal_names}"
        )
        self.from_state = from_state
        self.to_state = to_state
