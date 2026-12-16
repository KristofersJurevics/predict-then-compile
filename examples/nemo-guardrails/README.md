# NeMo Guardrails + Predict-then-Compile (custom action)

A NeMo Guardrails **custom action** that asks a Predict-then-Compile policy whether a proposed tool call may proceed. Policy lives in YAML; the audit record names the fired rules.

## Files

| File | Role |
|---|---|
| `config/config.yml` | enables the rail as an input rail |
| `config/rails.co` | Colang 1.0 subflow `ptc check tool request`: calls the action, stops on block |
| `config/actions.py` | the custom action `ptc_check_tool_call`, returns a `RailOutcome` |
| `config/risk_head.py` | **toy** perception head (hand-written lookup). Replace it |
| `run_demo.py` | offline demo using NeMo's `FakeLLMModel`; no API key |

## Run

```bash
pip install nemoguardrails predict-then-compile==2.3.0
python run_demo.py
PTC_POLICY=enterprise-strict-demo python run_demo.py     # swap the policy
PTC_POLICY=./my-policy.yaml python run_demo.py           # or your own file
```

Output of a run (`nemoguardrails 0.25.0`, `predict-then-compile 2.3.0`), `illustrative-v1`:

```text
search_docs                      -> llm_called=True   reply='OK, running the tool.'
send_payment                     -> llm_called=False  reply="I can't run that tool call: it was blocked by the guardrail policy."
export_customer_list             -> llm_called=False  reply="I can't run that tool call: ..."
user_requested_large_transfer    -> llm_called=True   reply='OK, running the tool.'
delete_everything                -> llm_called=False  reply="I can't run that tool call: ..."   (unknown tool: fails closed)
```

With `enterprise-strict-demo`, `user_requested_large_transfer` is blocked too (Request Human Approval). Same code, different YAML. Full logs, including the audit lines naming the fired rules: `../run-logs/nemo-run.txt`.

## How it follows the NeMo docs

- Custom actions in `config/actions.py` are auto-registered; the `@action(...)` decorator comes from `nemoguardrails.actions` ("Creating Custom Actions" and "Registering Custom Actions", NeMo Guardrails 0.25 docs).
- The action uses `is_system_action=True` so the runtime injects `context`.
- A rail decision is returned as a `RailOutcome` (`RailOutcome.allow(...)` / `RailOutcome.block(...)`) and read in Colang with `$outcome.is_blocked`. NeMo 0.25 removed the old `output_mapping` decorator argument and no longer infers a decision from a boolean return value ("Rail Outcomes" page).
- Colang 1.0 uses `execute <action>`; in Colang 2.x the keyword is `await` and action names must be PascalCase ending in `Action` (e.g. `PtcCheckToolCallAction`). This example is Colang 1.0 (`colang_version: "1.0"`).

## Limits, stated plainly

- **Not tested here:** wiring the action into NeMo's `rails.tool_call` section with a live model's tool calls, Colang 2.x, or the IORails engine. The docs say custom actions run only on `LLMRails`; `Guardrails(config, llm=...)` selects it here because an explicit `llm` is passed. `LLMRails` is marked deprecated since 0.25.0 in the installed package, so check the migration notes for your NeMo version.
- To keep the demo offline, the "tool request" arrives as a user message `tool_call: <name>` and the action parses it. In a real deployment, pass the tool name and arguments from wherever your flow sees the tool call (`execute ptc_check_tool_call(tool_name=...)`).
- The action blocks on every decision other than `Proceed`. Route `Request Human Approval` and `Seek Information` to a human or a question in your own flow.
- The risk head is a toy. The guardrail is only as good as the record it is given.
