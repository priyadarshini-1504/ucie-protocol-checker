"""UCIe Protocol Checker — link training state machine verification.

Provides a reference model of the UCIe LTSSM (Link Training and Status
State Machine), a protocol compliance checker that validates transitions,
and a fault injector for exercising error-recovery paths.
"""

__version__ = "0.1.0"

from .ltssm import LTSSMState, UCIeLTSSM, Transition
from .checker import ProtocolChecker, Violation, ViolationType, CheckerReport
from .fault_injector import FaultInjector, FaultType

__all__ = [
    "LTSSMState",
    "UCIeLTSSM",
    "Transition",
    "ProtocolChecker",
    "Violation",
    "ViolationType",
    "CheckerReport",
    "FaultInjector",
    "FaultType",
]
