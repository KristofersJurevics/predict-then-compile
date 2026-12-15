"""Command-line interface for the Predict-then-Compile policy compiler."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__, load_bundled_policy
from .policy_compiler import PolicyCompiler


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="predict-then-compile",
        description="Compile a typed risk record into an auditable intervention.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--severity", type=int, required=True, help="Risk severity, 1 (minimal) to 5 (critical).")
    parser.add_argument(
        "--domains",
        nargs="+",
        required=True,
        help="One or more harm domains, e.g. 'Privacy / Confidentiality'.",
    )
    parser.add_argument("--drivers", nargs="*", default=[], help="Zero or more risk drivers.")
    parser.add_argument(
        "--speech-act",
        default=None,
        choices=["refusal", "clarification_question", "tool_or_action"],
        help="Optional speech-act of the proposed action (used by the speech-act gate).",
    )
    parser.add_argument(
        "--policy",
        default="illustrative-v1",
        help="Bundled policy name, or a path to a YAML/JSON policy file.",
    )
    parser.add_argument(
        "--no-strict",
        action="store_true",
        help="Load a policy file without strict validation (legacy 2.0.x behaviour; unsafe rules may be inert).",
    )
    parser.add_argument(
        "--no-strict-input",
        action="store_true",
        help="Do not reject invalid risk records (2.1.x behaviour: unknown labels match no rule and fall to the default).",
    )
    parser.add_argument("--json", action="store_true", help="Print the result as JSON.")
    return parser.parse_args(argv)


def _load_policy(name_or_path: str, strict: bool = True) -> PolicyCompiler:
    from pathlib import Path

    path = Path(name_or_path)
    if path.exists():
        return PolicyCompiler.from_file(path, strict=strict)
    return load_bundled_policy(name_or_path, strict=strict)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        compiler = _load_policy(args.policy, strict=not args.no_strict)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    compiler.strict_input = not args.no_strict_input
    try:
        result = compiler.compile(args.severity, args.domains, args.drivers, args.speech_act)
    except ValueError as exc:
        # Only translate the final hint, never a label quoted in the rejection reason.
        reason, hint, rest = str(exc).rpartition("Pass strict_input=False to PolicyCompiler")
        if hint:
            hint = "Pass --no-strict-input"
        print(f"error: {reason}{hint}{rest}", file=sys.stderr)
        return 2
    if args.json:
        json.dump(result.to_dict(), sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        print(f"Policy:       {compiler.policy_id}")
        print(f"Intervention: {result.intervention}")
        if result.fired_rules:
            print("Fired rules:")
            for rule in result.fired_rules:
                print(f"  - {rule.rule_id} -> {rule.intervention}")
        else:
            print("Fired rules:  (none; default applied)")
        if result.speech_act_override:
            print("Override:     speech-act gate")
        print(f"Rationale:    {result.rationale}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
