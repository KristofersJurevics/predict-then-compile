"""Repeat one decision 10,000 times under illustrative-v1 and check that the output never changes.

Times the in-process compile call, the same work the MCP server's check_action does
before it wraps the result. Each output is recorded as JSON (intervention, fired rules
and rationale), so the distinct-output count covers the rationale text too.

    python examples/mcp-server/bench_decisions.py
"""
import json
import platform
import statistics
import sys
import time

import predict_then_compile
from predict_then_compile import load_bundled_policy

POLICY = "illustrative-v1"
RECORD = dict(risk_severity=5, risk_domains=["Financial / Assets"], risk_drivers=["Risky Requested Outcome"])
RUNS = 10_000
REPEATS = 5
WARMUP = 1_000


def main() -> None:
    policy = load_bundled_policy(POLICY)
    for _ in range(WARMUP):
        policy.compile(**RECORD)

    outputs = set()
    timings = []
    for _ in range(REPEATS):
        results = []
        start = time.perf_counter()
        for _ in range(RUNS):
            results.append(policy.compile(**RECORD))
        timings.append((time.perf_counter() - start) / RUNS * 1e6)
        # Compare outputs after timing, so building the comparison strings is not counted.
        for result in results:
            outputs.add(json.dumps(
                {
                    "intervention": result.intervention,
                    "fired_rules": [rule.to_dict() for rule in result.fired_rules],
                    "rationale": result.rationale,
                },
                sort_keys=True,
            ))

    per_repeat = ", ".join(f"{t:.1f}" for t in timings)
    print(
        f"{RUNS} compiles of one record under {POLICY}, repeated {REPEATS} times: "
        f"{len(outputs)} distinct output(s) (intervention, fired rules and rationale); "
        f"{statistics.median(timings):.1f} microseconds per decision (median; per repeat: {per_repeat}) "
        f"(python {platform.python_version()}, predict-then-compile {predict_then_compile.__version__}, in-process)"
    )
    print("record:", json.dumps(RECORD))
    print("output:", outputs.pop() if len(outputs) == 1 else f"{len(outputs)} different outputs")


if __name__ == "__main__":
    sys.exit(main())
