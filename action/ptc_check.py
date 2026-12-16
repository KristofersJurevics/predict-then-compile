"""Compile risk records against a policy for the GitHub Action.

Reads its settings from environment variables set by action.yml, prints one line per
record, writes a job summary and a results file, and sets step outputs.
Exit codes: 0 all allowed (or fail is false), 1 a decision not in allow, 2 bad input.
"""
import json
import os
import sys
from pathlib import Path

from predict_then_compile import PolicyCompiler, load_bundled_policy


def gh_escape(text):
    return str(text).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def bail(message):
    print(f"::error::{gh_escape(message)}")
    sys.exit(2)


def set_output(name, value):
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{name}={value}\n")


def load_policy(name):
    if name.endswith((".yaml", ".yml", ".json")):
        if not Path(name).is_file():
            bail(f"policy file not found: {name}")
        return PolicyCompiler.from_file(name)  # strict validation is on by default
    return load_bundled_policy(name)


def main():
    records_path = os.environ.get("PTC_RECORDS", "").strip()
    policy_name = os.environ.get("PTC_POLICY", "").strip() or "illustrative-v1"
    allow_text = os.environ.get("PTC_ALLOW", "Proceed").replace(",", "\n")
    allow = {a.strip() for a in allow_text.splitlines() if a.strip()}
    fail_flag = os.environ.get("PTC_FAIL", "true").strip().lower()
    if fail_flag not in ("true", "false"):
        bail(f"fail must be 'true' or 'false', got '{fail_flag}'")
    fail = fail_flag == "true"

    if not records_path:
        bail("records is empty")
    if not Path(records_path).is_file():
        bail(f"records file not found: {records_path}")
    try:
        data = json.loads(Path(records_path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        bail(f"{records_path} is not valid JSON: {exc}")
    records = data if isinstance(data, list) else [data]
    if not records or not all(isinstance(r, dict) for r in records):
        bail("records must be a JSON object or a non-empty list of objects")

    try:
        policy = load_policy(policy_name)
    except (ValueError, OSError) as exc:
        bail(f"could not load policy '{policy_name}': {exc}")

    priority = list(policy.priority)  # most restrictive first
    unused = sorted(allow - set(priority))
    if unused:
        print(f"::warning::allow names interventions policy {policy.policy_id} never returns: {', '.join(unused)}")

    results, rows, blocked = [], [], 0
    for i, rec in enumerate(records):
        label = str(rec.get("id", f"record {i}"))
        try:
            result = policy.compile(
                rec.get("risk_severity"),
                rec.get("risk_domains", []),
                rec.get("risk_drivers", []),
                rec.get("speech_act"),
            )
        except (ValueError, TypeError) as exc:
            bail(f"{label}: invalid risk record: {exc}")
        out = result.to_dict()
        out["record"] = label
        results.append(out)
        decision = out["intervention"]
        rules = ", ".join(r["rule_id"] for r in out["fired_rules"]) or "none"
        allowed = decision in allow
        if not allowed:
            blocked += 1
            level = "error" if fail else "warning"
            print(f"::{level}::{gh_escape(f'{label}: {decision} (rules: {rules})')}")
        print(f"{label}: {decision} | rules: {rules}")
        rows.append(f"| {label} | {decision} | {rules} | {'yes' if allowed else 'no'} |")

    worst = min((r["intervention"] for r in results), key=priority.index)
    out_file = Path(os.environ.get("RUNNER_TEMP") or ".") / "ptc-results.json"
    out_file.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(f"### Predict-then-Compile: {policy.policy_id}\n\n")
            fh.write(f"Most restrictive decision: **{worst}**. Allowed: {', '.join(sorted(allow))}.\n\n")
            fh.write("| Record | Decision | Fired rules | Allowed |\n| --- | --- | --- | --- |\n")
            fh.write("\n".join(rows) + "\n")

    set_output("intervention", worst)
    set_output("blocked-count", blocked)
    set_output("results-file", out_file)
    print(f"policy {policy.policy_id}: {len(results)} record(s), {blocked} not allowed, most restrictive: {worst}")
    sys.exit(1 if (blocked and fail) else 0)


if __name__ == "__main__":
    main()
