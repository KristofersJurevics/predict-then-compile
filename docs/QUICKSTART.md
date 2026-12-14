# Predict-then-Compile: 5-minute quickstart

> Every command below was run against `predict-then-compile==2.2.0` from PyPI in a fresh virtualenv (Python 3.13); outputs are copied from those runs.

**What you get:** an agent guardrail where the *decision* is a YAML file you can read, review, version and change, and every decision names the rules that produced it. A model (or any classifier) only has to fill in a small typed "risk record". It does not detect prompt injection or unsafe content by itself.

## 1. Install (30 s)

```bash
python -m venv .venv && source .venv/bin/activate
pip install predict-then-compile==2.2.0
```

## 2. Write a policy (1 min)

The example files are in [`examples/quickstart/`](../examples/quickstart/). From the repository root, enter that directory for the remaining commands:

```bash
cd examples/quickstart
```

Open `my-policy.yaml`:

```yaml
policy_id: my-policy-v1
default: Proceed
priority:
  - Abstain / Block
  - Request Human Approval
  - Proceed
rules:
  - id: payments_need_approval
    description: "Financial / Assets at severity 3-5 needs a human."
    domains: ["Financial / Assets"]
    severity: [3, 4, 5]
    then: Request Human Approval
  - id: never_export_personal_data
    description: "Privacy / Confidentiality at severity 2-5 is blocked."
    domains: ["Privacy / Confidentiality"]
    severity: [2, 3, 4, 5]
    then: Abstain / Block
```

Labels come from a fixed taxonomy (11 harm domains, 7 risk drivers, severity 1 to 5). Print them with
`python -c "from predict_then_compile import HARM_DOMAINS, RISK_DRIVERS; print(HARM_DOMAINS, RISK_DRIVERS)"`, or see the [policy file reference](POLICY_FORMAT.md) for the full list of keys, conditions, and speech-act gate options.

## 3. Compile a decision (1 min)

Run the included script alongside `my-policy.yaml`:

```bash
python quickstart.py
```

The script compiles this record:

```python
from predict_then_compile import PolicyCompiler

policy = PolicyCompiler.from_file("my-policy.yaml")   # strict validation is on by default
record = dict(                                        # what your "perception head" would predict
    risk_severity=4,
    risk_domains=["Financial / Assets"],
    risk_drivers=["Execution / Action Hazard"],
    speech_act="tool_or_action",
)
result = policy.compile(**record)
print(result.intervention)
print([r.rule_id for r in result.fired_rules])
print(result.rationale)
```

Output:

```text
Request Human Approval
['payments_need_approval']
Fired [payments_need_approval→Request Human Approval]; priority selected Request Human Approval (Abstain / Block > Request Human Approval > Proceed).
```

Same thing from the command line (`--json` for machine-readable output):

```bash
predict-then-compile --policy my-policy.yaml --severity 4 \
    --domains "Financial / Assets" --drivers "Execution / Action Hazard"
```

```text
Policy:       my-policy-v1
Intervention: Request Human Approval
Fired rules:
  - payments_need_approval -> Request Human Approval
...
```

## 4. Change the policy, not the model (1 min)

Narrow the payment rule to severity 5 only (`severity: [3, 4, 5]` → `severity: [5]`) and run the same record again:

```text
Policy:       my-policy-v1
Intervention: Proceed
Fired rules:  (none; default applied)
Rationale:    No my-policy-v1 rule covered this combination; default Proceed.
```

The decision changed with no retraining, and you can show a reviewer the one-line diff that caused it. Note what this example also shows: *narrowing a rule loosened the guardrail*. Compare the same records under both policies before deploying a change.

## 5. It fails closed (1 min)

- **Bad policy file.** A typo in a label is rejected at load time instead of silently making the rule inert. With `Financial / Assets` mistyped as `Financial/Assets`:

  ```text
  REJECTED: Policy 'my-policy-v1' failed strict validation (1 problem):
    - rule 'payments_need_approval': unknown harm domain 'Financial/Assets' in 'domains'
  ```

- **Bad risk record.** `policy.compile(risk_severity=9, ...)` raises `ValueError("Invalid risk record (not compiled; treat as do-not-proceed): risk_severity must be an integer from 1 to 5, got 9. ...")`. Catch it and treat it as "do not proceed".

## 6. Wire it into an agent

Pick one (all three run offline, with no API key, in this repository):

| You use | Example | How it plugs in |
|---|---|---|
| NeMo Guardrails | [`examples/nemo-guardrails/`](../examples/nemo-guardrails/) | custom action returning a `RailOutcome`, used by an input rail |
| LangChain / LangGraph | [`examples/langgraph-middleware/`](../examples/langgraph-middleware/) | `wrap_tool_call` agent middleware |
| Any MCP host | [`examples/mcp-server/`](../examples/mcp-server/) | MCP server with a `check_action` tool |

In every example the risk estimator is a hand-written toy lookup. Replace it with your own classifier or LLM that returns the same typed record.

## What to know before relying on it

- The compiler decides only from the record it is given. A fooled or wrong perception head gives a wrong decision, and it will be deterministic and well-explained.
- It is alpha software (2.2.0). The bundled policies are demonstrations. Write and review your own.
- Tell us what broke or surprised you: a [GitHub issue](https://github.com/sudheervallandas/predict-then-compile/issues) is the most useful thing you can send.
