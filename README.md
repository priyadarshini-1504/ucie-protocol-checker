# UCIe Protocol Checker

A Python-based protocol compliance checker and verification environment for
the UCIe (Universal Chiplet Interconnect Express) link training state machine
(LTSSM).

Models the UCIe adapter layer state machine per the UCIe 1.1 specification,
checks protocol-legal transitions, detects violations, and supports fault
injection for validating error-recovery paths.

Designed to serve as both a standalone protocol-compliance tool and a reference
model that maps to SystemVerilog/UVM scoreboard implementations.

## What This Does

- **State Machine Model** — Full UCIe LTSSM: RESET → SBINIT → MBINIT →
  MBTRAIN → LINKSPEED → LINKINIT → ACTIVE, plus error/retry states
- **Protocol Checker** — Validates every transition against the spec-legal
  transition table; flags illegal jumps, timeout violations, and missing
  handshakes
- **Fault Injection** — Simulate training failures: stuck states, timeout
  expiry, parameter negotiation mismatches, retrain triggers
- **Trace Analysis** — Parse and validate recorded state-transition logs from
  lab captures or simulation dumps
- **Reporting** — Structured violation reports with root-cause hints

## Architecture

```
┌──────────────┐    ┌──────────────────┐    ┌─────────────────┐
│ UCIe LTSSM   │───▶│ Protocol Checker  │───▶│ Violation Report│
│ State Machine│    │ (transition rules)│    │ (structured log)│
└──────────────┘    └──────────────────┘    └─────────────────┘
       │                    ▲
       ▼                    │
┌──────────────┐    ┌──────────────────┐
│ Fault Inject │    │ Trace Parser      │
│ (scenarios)  │    │ (lab/sim logs)    │
└──────────────┘    └──────────────────┘
```

## Quick Start

```bash
pip install -e ".[dev]"

# Run the happy-path link training scenario
python -m ucie_checker.cli --scenario happy_path

# Inject a timeout fault during MBTRAIN
python -m ucie_checker.cli --scenario mbtrain_timeout --verbose

# Validate a state-transition trace file
python -m ucie_checker.cli --trace my_trace.csv
```

## Python API

```python
from ucie_checker import UCIeLTSSM, ProtocolChecker, FaultInjector

# Create state machine and checker
ltssm = UCIeLTSSM()
checker = ProtocolChecker()

# Run link training with checker attached
checker.attach(ltssm)
ltssm.train()

# Check for violations
report = checker.report()
print(f"Violations: {len(report.violations)}")
for v in report.violations:
    print(f"  [{v.severity}] {v.description}")
```

## Mapping to Hardware Verification

This model directly corresponds to RTL verification constructs:

| Python Concept | SystemVerilog/UVM Equivalent |
|---------------|------------------------------|
| `UCIeLTSSM` class | DUT adapter-layer FSM |
| `ProtocolChecker` | UVM scoreboard / protocol checker |
| `FaultInjector` | Stimulus generator with error injection |
| `Violation` dataclass | UVM `uvm_error` / assertion failure |
| Trace parser | Post-simulation log analysis |

## UCIe LTSSM States (per UCIe 1.1 Spec)

| State | Purpose |
|-------|---------|
| RESET | Power-on / warm reset entry point |
| SBINIT | Sideband initialization (parameter exchange) |
| MBINIT | Main-band initialization (lane alignment) |
| MBTRAIN | Main-band training (equalization, deskew) |
| LINKSPEED | Speed negotiation and rate change |
| LINKINIT | Final link initialization before active |
| ACTIVE | Normal data transfer |
| RETRAIN | Re-enter training from ACTIVE on error |
| PHYRETRAIN | PHY-level retraining |
| LINKRESET | Link-level reset |
| DISABLED | Link disabled (low power or fatal error) |

## Roadmap

- [ ] CXL.io/CXL.cache state machine extension
- [ ] PCIe LTSSM model (shares concepts with UCIe)
- [ ] Waveform dump (VCD) for viewing in GTKWave
- [ ] Coverage metrics (state coverage, transition coverage, corner cases)
- [ ] SystemVerilog reference model generator

## References

- UCIe 1.1 Specification (2023)
- UCIe PHY Layer specification, Chapter 4: Link Training
- CXL 3.0 Specification, Chapter 7: Physical Layer
