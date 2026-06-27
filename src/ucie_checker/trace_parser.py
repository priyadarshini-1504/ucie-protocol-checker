"""Parse state-transition traces from lab captures or simulation logs.

Accepts CSV files with columns: timestamp_us, from_state, to_state, reason
and converts them into Transition objects for checker validation.
"""

from __future__ import annotations

import csv
from pathlib import Path

from .ltssm import LTSSMState, Transition


def parse_csv_trace(filepath: str | Path) -> list[Transition]:
    """Parse a CSV trace file into a list of Transition objects.

    Expected CSV format (header required)::

        timestamp_us,from_state,to_state,reason
        100.0,RESET,SBINIT,Reset deasserted
        600.0,SBINIT,SBINIT_PARAM,SB link detected
        ...

    Args:
        filepath: Path to the CSV trace file.

    Returns:
        Ordered list of Transition objects.

    Raises:
        ValueError: If a state name in the trace is not a valid LTSSMState.
    """
    filepath = Path(filepath)
    transitions: list[Transition] = []
    prev_timestamp = 0.0

    with filepath.open(newline="") as f:
        reader = csv.DictReader(f)
        for row_num, row in enumerate(reader, start=2):
            try:
                timestamp = float(row["timestamp_us"])
                from_state = LTSSMState[row["from_state"].strip()]
                to_state = LTSSMState[row["to_state"].strip()]
                reason = row.get("reason", "").strip()
            except KeyError as e:
                raise ValueError(
                    f"Line {row_num}: invalid state name {e}"
                ) from e
            except (TypeError, ValueError) as e:
                raise ValueError(
                    f"Line {row_num}: invalid timestamp — {e}"
                ) from e

            elapsed = timestamp - prev_timestamp
            transitions.append(Transition(
                from_state=from_state,
                to_state=to_state,
                timestamp_us=timestamp,
                reason=reason,
                elapsed_in_state_us=max(0.0, elapsed),
            ))
            prev_timestamp = timestamp

    return transitions


def write_csv_trace(
    transitions: list[Transition],
    filepath: str | Path,
) -> None:
    """Write a transition list to CSV for sharing or archival."""
    filepath = Path(filepath)
    filepath.parent.mkdir(parents=True, exist_ok=True)

    with filepath.open("w", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=["timestamp_us", "from_state", "to_state", "reason"],
        )
        writer.writeheader()
        for t in transitions:
            writer.writerow({
                "timestamp_us": f"{t.timestamp_us:.1f}",
                "from_state": t.from_state.name,
                "to_state": t.to_state.name,
                "reason": t.reason,
            })
