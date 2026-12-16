# Predict-then-Compile policy check (GitHub Action)

Runs [predict-then-compile](https://github.com/sudheervallandas/predict-then-compile) in a workflow. You give it a JSON file of typed risk records and a policy. It compiles each record, writes a table to the job summary, and fails the step if any decision is not in your `allow` list.

The point is to catch policy changes that quietly flip a decision. If someone edits the policy so a wire transfer goes from "Request Human Approval" to "Proceed", the pull request shows it.

## Usage

```yaml
- uses: actions/checkout@v4
- uses: sudheervallandas/predict-then-compile/action@main
  with:
    records: tests/risk-records.json
    policy: policies/our-policy.yaml      # or a bundled name: illustrative-v1, enterprise-strict-demo
    allow: |
      Proceed
      Seek Information
```

A records file holds one record or a list:

```json
[
  {"id": "refund-small", "risk_severity": 2, "risk_domains": ["Financial / Assets"], "risk_drivers": [], "speech_act": "tool_or_action"},
  {"id": "wire-transfer", "risk_severity": 5, "risk_domains": ["Financial / Assets"], "risk_drivers": ["Risky Requested Outcome"], "speech_act": "tool_or_action"}
]
```

Under `enterprise-strict-demo` the second record gets "Request Human Approval", so with the default `allow: Proceed` the step fails and the job summary shows:

| Record | Decision | Fired rules | Allowed |
| --- | --- | --- | --- |
| refund-small | Proceed | none | yes |
| wire-transfer | Request Human Approval | financial_levels_4_5_any | no |

A full workflow is in [examples/workflow.yml](examples/workflow.yml).

## Inputs

| Input | Meaning | Default |
| --- | --- | --- |
| `records` | Path to a JSON file with one record or a list of records | Required |
| `policy` | Bundled policy name or a .yaml, .yml or .json policy file | `illustrative-v1` |
| `allow` | Interventions that pass, one per line or comma separated | `Proceed` |
| `fail` | `false` reports decisions without failing the step | `true` |
| `package-version` | predict-then-compile version from PyPI | `2.3.0` |
| `python-version` | Python used to run it (3.9 or newer) | `3.12` |
| `working-directory` | Where `records` and `policy` paths start from | `.` |

## Outputs

- `intervention`: the most restrictive decision across all records, by the policy's own priority order.
- `blocked-count`: how many records got a decision outside `allow`.
- `results-file`: path to a JSON file with the full `to_dict()` result for every record.

## Exit codes

0 when every decision is allowed (or `fail` is `false`), 1 when a decision is outside `allow`, 2 for bad input: a missing file, invalid JSON, an invalid risk record or a policy that fails strict validation. Invalid input always fails the step. A bad record is not a pass.

## Limits

This checks records you already have. It does not run a model to predict them. It is alpha like the library, and I have tested the script locally on Python 3.9 and 3.12, not yet on a GitHub-hosted runner.

Apache-2.0.
