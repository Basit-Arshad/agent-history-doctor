"""Command-line interface for the offline conversation validator."""

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .validator import InputFormatError, ValidationReport, validate_history


def _read_payload(filename: str) -> object:
    try:
        if filename == "-":
            data = sys.stdin.read()
        else:
            data = Path(filename).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        # Keep input contents out of diagnostics, including invalid byte strings.
        raise InputFormatError(f"Cannot read input ({type(exc).__name__}).") from exc

    try:
        return json.loads(data, parse_constant=_reject_constant)
    except json.JSONDecodeError as exc:
        raise InputFormatError(
            f"Invalid JSON at line {exc.lineno}, column {exc.colno}."
        ) from exc
    except (ValueError, RecursionError) as exc:
        raise InputFormatError("Invalid or excessively nested JSON.") from exc


def _reject_constant(value: str) -> object:
    # JSON does not allow NaN or Infinity; Python's parser accepts them by default.
    raise ValueError("Non-standard JSON constant.")


def _render_text(report: ValidationReport) -> None:
    print("PASS: tool-call lifecycle checks passed." if report.ok else "FAIL: invalid history.")
    for finding in report.findings:
        print(f"  ERROR [{finding.code}] {finding.path}")
        print(f"    {finding.message}")
        if finding.call_id is not None:
            # Escape terminal control characters in untrusted identifiers.
            print(f"    Call ID: {json.dumps(finding.call_id, ensure_ascii=True)}")
        if finding.related_message_index is not None:
            print(f"    Related message: {finding.related_message_index}")
    print(
        f"Summary: messages={report.message_count} calls={report.tool_call_count} "
        f"responses={report.tool_response_count} pending_at_end={report.pending_call_count} "
        f"errors={len(report.findings)}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="agent-history-doctor",
        description="Check AI conversation tool-call lifecycles without any network requests.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="Validate a JSON conversation history.")
    check.add_argument("file", help="UTF-8 JSON file, or '-' to read standard input.")
    check.add_argument("--format", choices=("text", "json"), default="text")
    check.add_argument(
        "--allow-pending",
        action="store_true",
        help="Allow unresolved calls at the end of an intermediate capture.",
    )
    args = parser.parse_args(argv)

    try:
        payload = _read_payload(args.file)
        report = validate_history(payload, allow_pending=args.allow_pending)
    except InputFormatError as exc:
        if args.format == "json":
            print(json.dumps({"schema_version": 1, "input_error": str(exc)}, indent=2))
        else:
            print(f"Input error: {exc}", file=sys.stderr)
        return 2

    if args.format == "json":
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=True))
    else:
        _render_text(report)
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
