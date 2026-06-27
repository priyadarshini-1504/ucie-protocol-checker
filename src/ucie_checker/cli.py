"""Command-line interface for UCIe Protocol Checker."""

from __future__ import annotations

import argparse
import sys

from .checker import ProtocolChecker
from .fault_injector import FaultInjector
from .ltssm import UCIeLTSSM
from .trace_parser import parse_csv_trace


def main() -> None:
    parser = argparse.ArgumentParser(
        description="UCIe Protocol Checker — LTSSM compliance verification",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  ucie-checker --scenario happy_path\n"
            "  ucie-checker --scenario mbtrain_timeout --verbose\n"
            "  ucie-checker --trace lab_capture.csv\n"
            "  ucie-checker --list-scenarios\n"
        ),
    )
    parser.add_argument(
        "--scenario", type=str, default=None,
        help="Run a named fault-injection scenario",
    )
    parser.add_argument(
        "--trace", type=str, default=None,
        help="Validate a CSV state-transition trace file",
    )
    parser.add_argument(
        "--list-scenarios", action="store_true",
        help="List all available fault-injection scenarios",
    )
    parser.add_argument(
        "--verbose", action="store_true",
        help="Print every transition during execution",
    )

    args = parser.parse_args()

    if args.list_scenarios:
        _list_scenarios()
        return

    if args.scenario:
        _run_scenario(args.scenario, args.verbose)
    elif args.trace:
        _run_trace(args.trace, args.verbose)
    else:
        parser.print_help()


def _list_scenarios() -> None:
    scenarios = FaultInjector.available_scenarios()
    print("Available scenarios:\n")
    for name, info in sorted(scenarios.items()):
        print(f"  {name:25s} {info.description}")
        print(f"  {'':25s} Expected violations: {info.expected_violation_count}")
        print()


def _run_scenario(name: str, verbose: bool) -> None:
    ltssm = UCIeLTSSM()
    checker = ProtocolChecker()
    checker.attach(ltssm)
    injector = FaultInjector(ltssm)

    try:
        transitions = injector.run_scenario(name)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    if verbose:
        print("Transition log:")
        for t in transitions:
            print(f"  {t}")
        print()

    report = checker.report()
    print(report)

    sys.exit(0 if report.passed else 1)


def _run_trace(filepath: str, verbose: bool) -> None:
    try:
        transitions = parse_csv_trace(filepath)
    except (FileNotFoundError, ValueError) as e:
        print(f"Error reading trace: {e}", file=sys.stderr)
        sys.exit(1)

    if verbose:
        print(f"Loaded {len(transitions)} transitions from {filepath}")
        for t in transitions:
            print(f"  {t}")
        print()

    checker = ProtocolChecker()
    report = checker.check_trace(transitions)
    print(report)

    sys.exit(0 if report.passed else 1)


if __name__ == "__main__":
    main()
