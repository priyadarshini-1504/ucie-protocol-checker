"""Protocol compliance checker for UCIe LTSSM transitions.

Attaches to a UCIeLTSSM instance as an observer and validates every
transition against:
  1. Spec-legal transition table (no illegal state jumps)
  2. Timeout constraints (state not held beyond spec limit)
  3. Retry limits (no infinite retraining loops)
  4. Mandatory sequencing (e.g., SBINIT_PARAM before MBINIT)

Violations are collected with severity levels and root-cause hints,
producing a structured report analogous to a UVM scoreboard summary.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto

from .ltssm import (
    LEGAL_TRANSITIONS,
    STATE_TIMEOUTS_US,
    LTSSMState,
    Transition,
    UCIeLTSSM,
)


class ViolationType(Enum):
    """Categories of protocol violations."""

    ILLEGAL_TRANSITION = auto()
    TIMEOUT_EXCEEDED = auto()
    RETRY_LIMIT = auto()
    MISSING_PREREQUISITE = auto()
    UNEXPECTED_RESET = auto()


class Severity(Enum):
    ERROR = "ERROR"
    WARNING = "WARNING"
    INFO = "INFO"


@dataclass
class Violation:
    """A single protocol violation detected during checking."""

    violation_type: ViolationType
    severity: Severity
    description: str
    transition: Transition
    hint: str = ""

    def __str__(self) -> str:
        parts = [
            f"[{self.severity.value}] {self.violation_type.name}",
            f"  At {self.transition.timestamp_us:.1f} us: "
            f"{self.transition.from_state.name} -> "
            f"{self.transition.to_state.name}",
            f"  {self.description}",
        ]
        if self.hint:
            parts.append(f"  Hint: {self.hint}")
        return "\n".join(parts)


@dataclass
class CheckerReport:
    """Summary of all protocol check results."""

    violations: list[Violation] = field(default_factory=list)
    transitions_checked: int = 0
    states_visited: set[LTSSMState] = field(default_factory=set)

    @property
    def error_count(self) -> int:
        return sum(1 for v in self.violations if v.severity == Severity.ERROR)

    @property
    def warning_count(self) -> int:
        return sum(1 for v in self.violations if v.severity == Severity.WARNING)

    @property
    def passed(self) -> bool:
        return self.error_count == 0

    def __str__(self) -> str:
        status = "PASS" if self.passed else "FAIL"
        lines = [
            f"=== Protocol Check Report: {status} ===",
            f"Transitions checked : {self.transitions_checked}",
            f"States visited      : {len(self.states_visited)}",
            f"Errors              : {self.error_count}",
            f"Warnings            : {self.warning_count}",
        ]
        if self.violations:
            lines.append("")
            lines.append("Violations:")
            for v in self.violations:
                lines.append(str(v))
                lines.append("")
        return "\n".join(lines)


# States that must be visited before certain target states
_PREREQUISITES: dict[LTSSMState, set[LTSSMState]] = {
    LTSSMState.MBINIT: {LTSSMState.SBINIT_DONE},
    LTSSMState.MBTRAIN: {LTSSMState.MBINIT},
    LTSSMState.ACTIVE: {LTSSMState.LINKINIT_PARAM},
}

_MAX_RETRIES_PER_STATE = 3


class ProtocolChecker:
    """Validates UCIe LTSSM transitions against protocol rules.

    Attach to a UCIeLTSSM instance to check transitions in real time,
    or call ``check_trace()`` to validate a recorded transition log.
    """

    def __init__(self) -> None:
        self._report = CheckerReport()
        self._retry_tracker: dict[LTSSMState, int] = {}
        self._ltssm: UCIeLTSSM | None = None

    def attach(self, ltssm: UCIeLTSSM) -> None:
        """Register as observer on a live LTSSM instance."""
        self._ltssm = ltssm
        ltssm.add_observer(self._on_transition)

    def check_trace(self, transitions: list[Transition]) -> CheckerReport:
        """Validate a complete transition trace after the fact."""
        self._report = CheckerReport()
        self._retry_tracker.clear()
        for t in transitions:
            self._on_transition(t)
        return self._report

    def report(self) -> CheckerReport:
        """Return the current checker report."""
        return self._report

    def _on_transition(self, t: Transition) -> None:
        """Check a single transition against all rules."""
        self._report.transitions_checked += 1
        self._report.states_visited.add(t.from_state)
        self._report.states_visited.add(t.to_state)

        self._check_legal(t)
        self._check_timeout(t)
        self._check_retries(t)
        self._check_prerequisites(t)
        self._check_unexpected_reset(t)

    def _check_legal(self, t: Transition) -> None:
        legal = LEGAL_TRANSITIONS.get(t.from_state, {})
        if t.to_state not in legal:
            legal_names = [s.name for s in legal]
            self._report.violations.append(Violation(
                violation_type=ViolationType.ILLEGAL_TRANSITION,
                severity=Severity.ERROR,
                description=(
                    f"Transition {t.from_state.name} -> {t.to_state.name} "
                    f"is not spec-legal."
                ),
                transition=t,
                hint=f"Legal targets from {t.from_state.name}: {legal_names}",
            ))

    def _check_timeout(self, t: Transition) -> None:
        timeout = STATE_TIMEOUTS_US.get(t.from_state)
        if timeout is not None and t.elapsed_in_state_us > timeout:
            self._report.violations.append(Violation(
                violation_type=ViolationType.TIMEOUT_EXCEEDED,
                severity=Severity.ERROR,
                description=(
                    f"Spent {t.elapsed_in_state_us:.1f} us in "
                    f"{t.from_state.name}, exceeding "
                    f"{timeout:.1f} us spec timeout."
                ),
                transition=t,
                hint=(
                    f"Check if {t.from_state.name} is stuck waiting for "
                    f"a handshake response from the remote side."
                ),
            ))

    def _check_retries(self, t: Transition) -> None:
        # Track backward transitions (retries)
        retraining_states = {
            LTSSMState.MBTRAIN, LTSSMState.MBTRAIN_DESKEW,
            LTSSMState.MBTRAIN_EYECHECK,
        }
        if t.to_state in retraining_states and t.from_state != LTSSMState.MBINIT_REPAIRVAL:
            count = self._retry_tracker.get(t.to_state, 0) + 1
            self._retry_tracker[t.to_state] = count

            if count > _MAX_RETRIES_PER_STATE:
                self._report.violations.append(Violation(
                    violation_type=ViolationType.RETRY_LIMIT,
                    severity=Severity.ERROR,
                    description=(
                        f"State {t.to_state.name} entered {count} times "
                        f"(max {_MAX_RETRIES_PER_STATE}). Possible infinite "
                        f"retraining loop."
                    ),
                    transition=t,
                    hint=(
                        "Check for persistent link quality issues causing "
                        "repeated training failures. Verify equalization "
                        "settings and channel margin."
                    ),
                ))
            elif count > 1:
                self._report.violations.append(Violation(
                    violation_type=ViolationType.RETRY_LIMIT,
                    severity=Severity.WARNING,
                    description=(
                        f"State {t.to_state.name} re-entered "
                        f"({count}/{_MAX_RETRIES_PER_STATE} retries)."
                    ),
                    transition=t,
                ))

    def _check_prerequisites(self, t: Transition) -> None:
        required = _PREREQUISITES.get(t.to_state)
        if required is None:
            return

        visited = self._report.states_visited
        missing = required - visited
        if missing:
            missing_names = [s.name for s in missing]
            self._report.violations.append(Violation(
                violation_type=ViolationType.MISSING_PREREQUISITE,
                severity=Severity.ERROR,
                description=(
                    f"Entering {t.to_state.name} without visiting "
                    f"prerequisite state(s): {missing_names}."
                ),
                transition=t,
                hint=(
                    "The training sequence skipped a required phase. "
                    "This may indicate a design bug in the LTSSM or "
                    "corrupted sideband communication."
                ),
            ))

    def _check_unexpected_reset(self, t: Transition) -> None:
        # Warn if we reset from states that are deep in training
        deep_states = {
            LTSSMState.MBTRAIN_EYECHECK,
            LTSSMState.LINKSPEED,
            LTSSMState.LINKINIT,
            LTSSMState.LINKINIT_PARAM,
        }
        if t.to_state == LTSSMState.RESET and t.from_state in deep_states:
            self._report.violations.append(Violation(
                violation_type=ViolationType.UNEXPECTED_RESET,
                severity=Severity.WARNING,
                description=(
                    f"Reset from {t.from_state.name} — training reached "
                    f"an advanced stage before failing."
                ),
                transition=t,
                hint=(
                    "Late-stage resets often indicate marginal signal "
                    "integrity or parameter mismatch that only manifests "
                    "at operational speed/voltage."
                ),
            ))
