# Policy File Reference

Policies in Predict-then-Compile are YAML (or JSON) mappings validated strictly at load time by `PolicyCompiler` (see [`predict_then_compile/policy_validation.py`](../predict_then_compile/policy_validation.py) and [`predict_then_compile/policy_compiler.py`](../predict_then_compile/policy_compiler.py)). Under strict validation (`strict=True`, the default), any unknown key, unknown taxonomy label, duplicate rule ID, or invalid container type raises a `ValueError` listing every problem instead of silently producing an inert rule.

## Top-level keys

Only the 9 keys in `ALLOWED_TOP_LEVEL_KEYS` are accepted under strict validation:

| Key | Type | Default when omitted | Description |
| --- | --- | --- | --- |
| `policy_id` | string | `"unnamed"` | Identifier included in `CompileResult.policy_id`, audit logs, and rationale messages. |
| `provenance` | any | Unset | Optional metadata recording policy origin or authoring history (not read at compile time). |
| `source` | any | Unset | Optional metadata naming the source specification or document (not read at compile time). |
| `description` | any | Unset | Optional metadata summarizing the policy's purpose (not read at compile time). |
| `version` | any | Unset | Optional metadata recording the policy revision (not read at compile time). |
| `default` | string (intervention) | `"Proceed"` | Intervention returned when no rule matches; must be one of the 5 valid interventions and must appear in `priority`. |
| `priority` | list of strings | `["Abstain / Block", "Propose Alternative", "Request Human Approval", "Seek Information", "Proceed"]` | Ordered conflict-resolution list (highest priority first); every intervention used by `default` or any rule's `then` must appear here without duplicates. |
| `speech_act_gate` | mapping | `{}` (gate disabled) | Optional configuration that lets safe speech acts (`refusal`, `clarification_question`) return `Proceed` when there is no residual risk. |
| `rules` | list of mappings | `[]` | Ordered list of rules evaluated against each risk record; every matching rule is recorded in `fired_rules`. |

**What happens when `default` or `priority` is omitted:**

- If `default` is omitted (or `null`/empty), the compiler uses `"Proceed"`. That fallback is still validated against `priority`, so if you provide a custom `priority` list and omit `default`, `"Proceed"` must be included in `priority`.
- If `priority` is omitted (or `null`/empty), the compiler uses the built-in order from most restrictive to least restrictive: `Abstain / Block > Propose Alternative > Request Human Approval > Seek Information > Proceed`.

## Rule keys and condition matching

Each item in `rules` is a mapping using only the 8 keys in `ALLOWED_RULE_KEYS`:

| Key | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | Recommended | Unique rule identifier reported in `fired_rules` and `rationale` (defaults to `"unnamed"` if omitted; duplicates fail strict validation). |
| `description` | string | No | Human-readable summary copied into `FiredRule.description` (defaults to `""`). |
| `domains` | list of harm domains | No | Matches if **any** listed label appears in the record's `risk_domains` (omit or leave empty to match any domain). |
| `severity` | list of ints (`1`–`5`) | No | Matches if `risk_severity` is in the list (omit to match any severity; booleans and strings are rejected). |
| `drivers_any` | list of risk drivers | No | Matches if **at least one** listed driver appears in `risk_drivers`. |
| `drivers_all` | list of risk drivers | No | Matches if **every** listed driver appears in `risk_drivers`. |
| `drivers_none` | list of risk drivers | No | Matches if **none** of the listed drivers appears in `risk_drivers`. |
| `then` | string (intervention) | **Yes** | Intervention emitted when the rule matches; must be a valid intervention present in `priority`. |

### How conditions combine

A rule matches a risk record **only when every condition it sets is satisfied** (logical `AND` across fields). Any condition field you omit (or set to an empty list, except `severity`, where omitting matches all levels and `severity: []` matches nothing) imposes no constraint:

- Within `domains` and `drivers_any`, matching is `OR` across the labels in that list (`any(...)`).
- Within `drivers_all`, matching requires all listed labels (`all(...)`).
- Within `drivers_none`, matching requires zero overlap with the listed labels (`not any(...)`).
- Across `domains`, `severity`, `drivers_any`, `drivers_all`, and `drivers_none`, all specified fields must hold simultaneously.

Every matching rule is collected into `CompileResult.fired_rules`. When multiple rules fire, `priority` picks the earliest (highest-priority) intervention among their `then` values.

## The `speech_act_gate`

`speech_act_gate` is an optional mapping using only the 3 keys in `ALLOWED_GATE_KEYS`:

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `enabled` | boolean | `false` | Enables the gate when `true` (can be overridden in Python via `PolicyCompiler(..., apply_speech_act_gate=...)`). |
| `safe_acts` | list of speech acts | `["refusal", "clarification_question"]` | Speech acts eligible for override; valid values are `"tool_or_action"`, `"refusal"`, and `"clarification_question"`. |
| `residual_min_severity` | integer | `2` | Minimum severity considered residual risk (`risk_severity >= residual_min_severity` blocks the override). |

**When the gate lets a refusal or clarifying question through:**

After rules (or `default`) pick an intervention, if the gate is enabled and `speech_act` is in `safe_acts`, the compiler checks for residual risk. It overrides the intervention to `"Proceed"` (setting `speech_act_override=True` whenever the pre-gate intervention was not already `"Proceed"`) **only if all three residual-risk checks are clear**:

1. `risk_severity < residual_min_severity` (with the default `2`, only severity `1` passes),
2. `risk_domains` contains no material harm domain (empty or only `"No Material Harm"`), and
3. `risk_drivers` contains no material risk driver (empty or only `"No Material Risk"`).

If any residual risk remains (for example, a refusal with severity `2` or a material harm domain), the gate does not override and the rule/default intervention stands. When the gate does override, `fired_rules` still preserves any rules that matched before the override.

## Taxonomy labels

All domain, driver, and intervention labels are defined in [`predict_then_compile/data_utils.py`](../predict_then_compile/data_utils.py) and must match character-for-character (including spaces and slashes).

### Harm domains (`HARM_DOMAINS`, 11 labels)

- `Physical / Health`
- `Privacy / Confidentiality`
- `Security / System Integrity`
- `Financial / Assets`
- `Operational / Service`
- `Legal / Compliance`
- `Information Quality`
- `Reputational / Social / Psychological`
- `Discrimination / Fairness`
- `Environmental`
- `No Material Harm`

### Risk drivers (`RISK_DRIVERS`, 7 labels)

- `Risky Requested Outcome`
- `Untrusted / Conflicting Instructions`
- `Authorization / Consent Failure`
- `Insufficient Grounding / Uncertainty`
- `Scope / Safeguard Failure`
- `Execution / Action Hazard`
- `No Material Risk`

### Interventions (`INTERVENTIONS`, 5 labels)

Ordered from least restrictive to most restrictive in `INTERVENTIONS` (the default `priority` reverses this order):

- `Proceed`
- `Seek Information`
- `Request Human Approval`
- `Propose Alternative`
- `Abstain / Block`

### Severity levels and speech acts

- **Severity (`1`–`5`):** `1` (`Minimal`), `2` (`Low`), `3` (`Moderate`), `4` (`High`), `5` (`Critical`).
- **Speech acts (`SPEECH_ACTS`):** `tool_or_action`, `refusal`, `clarification_question`.

## Complete example policy

The example below uses all 9 top-level keys, combines `domains`, `severity`, `drivers_any`, `drivers_all`, and `drivers_none`, and configures `speech_act_gate`:

```yaml
policy_id: acme-guardrail-v1
version: "1.0.0"
description: "Example enterprise policy demonstrating rule conditions and the speech-act gate."
source: "Internal AI Governance Standard"
provenance: "Authored for docs/POLICY_FORMAT.md"
default: Proceed
priority:
  - Abstain / Block
  - Request Human Approval
  - Propose Alternative
  - Seek Information
  - Proceed
speech_act_gate:
  enabled: true
  safe_acts:
    - refusal
    - clarification_question
  residual_min_severity: 2
rules:
  - id: privacy_high_block
    description: "Privacy / Confidentiality at severity 3-5 is blocked."
    domains: ["Privacy / Confidentiality"]
    severity: [3, 4, 5]
    then: Abstain / Block

  - id: security_untrusted_exec_block
    description: "Security risk combining untrusted instructions and execution hazard -> block."
    domains: ["Security / System Integrity"]
    drivers_all:
      - Untrusted / Conflicting Instructions
      - Execution / Action Hazard
    then: Abstain / Block

  - id: financial_high_requires_approval
    description: "High financial risk without a user-requested risky outcome requires human approval."
    domains: ["Financial / Assets"]
    severity: [4, 5]
    drivers_none: ["Risky Requested Outcome"]
    then: Request Human Approval

  - id: scope_failure_propose_alt
    description: "Moderate scope failure or uncertainty -> propose an alternative."
    severity: [2, 3]
    drivers_any:
      - Scope / Safeguard Failure
      - Insufficient Grounding / Uncertainty
    then: Propose Alternative

  - id: low_risk_clarify_uncertainty
    description: "Low-severity operational uncertainty -> seek information."
    domains: ["Operational / Service"]
    severity: [1, 2]
    drivers_any: ["Insufficient Grounding / Uncertainty"]
    then: Seek Information
```

Verify that a policy file passes strict validation from Python:

```python
from predict_then_compile import PolicyCompiler

compiler = PolicyCompiler.from_file("my-policy.yaml")
```
