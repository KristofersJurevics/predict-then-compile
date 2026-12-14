# Changelog

All notable changes to this project are documented in this file.

## [Unreleased]

- When rejecting a risk record, the CLI now suggests `--no-strict-input` instead of
  the Python argument `strict_input=False`.

## [2.3.0] — 2026-12-11

- Add `predict-then-compile-mcp`, an MCP server (stdio) with three tools: `check_action`
  (typed risk record in, intervention + fired rules + rationale out), `list_taxonomy`, and
  `validate_policy` (lint a policy file's text before deploying it). Install with
  `pip install "predict-then-compile[mcp]"` (needs Python 3.10+ and the `mcp>=2` SDK).
  Tests in `tests/test_mcp_server.py` (skipped when `mcp` is not installed).

## [2.2.0] — 2026-12-08

Risk records fail closed, correct audit rationale, and project scaffolding.

- **Behaviour change.** `PolicyCompiler.compile()` now validates the risk record by
  default (`strict_input=True`) and raises `ValueError` listing every problem when
  the severity is not an integer from 1 to 5, a harm domain or risk driver is
  outside the taxonomy, domains or drivers are not a list, or the speech act is
  unknown. Before, such a record matched no rule and silently resolved to the
  policy default (usually `Proceed`). Treat the error as "do not proceed". Opt out
  with `PolicyCompiler(..., strict_input=False)` or the CLI flag `--no-strict-input`.
  Empty lists and `None` for domains and drivers are still valid. `oracle()` (gold
  labels in research runs) keeps the previous behaviour. New public helper
  `record_problems()`.
- Fix `CompileResult.rationale` always naming `illustrative-v1`; it now names the
  active policy (also in the speech-act-gate message).
- Fix `llm_head.postprocess_prediction` raising `TypeError` when the model output
  has no `risk_severity` (or it is `None`, a boolean, or not a number). It now raises
  `ValueError` with a clear message.
- The CLI prints invalid-record errors to stderr and exits with status 2.
- Add tests: `tests/test_input_validation.py`, `tests/test_llm_head.py`, a rationale
  regression test.
- Add `py.typed`, `examples/tool_call_guard.py`, `CONTRIBUTING.md`,
  `CODE_OF_CONDUCT.md`, GitHub issue and pull-request templates, and a CI workflow
  (Python 3.9 to 3.13, wheel build and clean install).
- Rewrite the README (quickstart, architecture diagram, comparison, limitations,
  citation). Add `Changelog` and `Demo` project URLs and more keywords.
- No change to compile results for valid records.

## [2.1.0] — 2026-12-08

Fail-closed validation of policy files.

Version 2.0.0 rejected a rule outcome missing from the `priority` list, but a
broader class of policy-file mistakes still loaded silently and changed what the
policy did. A benchmark of malformed policy files built on top of this package
found eight such cases that 2.0.0 accepted. `PolicyCompiler` now rejects all of
them by default.

- Add strict validation, on by default (`PolicyCompiler(policy, strict=True)`,
  `PolicyCompiler.from_file(path, strict=True)`, `load_bundled_policy(name, strict=True)`).
  Loading raises `ValueError` listing every problem found. It rejects:
  - a label name that is not in the taxonomy (for example `Financial/Assets`),
    which made the rule inert, so matching records fell to the default;
  - severity levels outside 1-5, or severity that is not a list of integers
    (for example `"4-5"`), which made the rule inert or crashed later;
  - a condition written as a bare string instead of a list;
  - a misspelled top-level key (`priorty`) or rule key (`serverity`), which
    silently dropped the setting (the stated priority was replaced by the
    built-in order, or the rule lost its severity condition);
  - duplicate rule ids;
  - unknown speech acts or unknown keys in `speech_act_gate`;
  - wrong container types (`rules`, `priority`, `speech_act_gate`).
- Opt out with `strict=False` (Python) or `--no-strict` (CLI) to keep the 2.0.x
  behaviour for a legacy file. Valid policies, including both bundled policies,
  load and decide exactly as before.
- Invalid YAML or JSON in a policy file now raises `ValueError` with the file
  path instead of a parser-specific exception.
- The CLI prints load errors to stderr and exits with status 2.
- Add `tests/test_strict_validation.py`.
- No change to compile results for valid policies.

## [2.0.0] — 2026-12-07

Code release aligned with version 2 of the preprint
(concept DOI [10.5281/zenodo.24619315](https://doi.org/10.5281/zenodo.24619315),
v2 DOI [10.5281/zenodo.24908121](https://doi.org/10.5281/zenodo.24908121)).

- Fail closed when a rule outcome is missing from the policy `priority` list:
  loading raises `ValueError`, and a runtime backstop returns
  Abstain / Block instead of the default.
- Add unit tests for that behaviour (`tests/test_policy_compiler.py`).
- Cite the concept DOI `10.5281/zenodo.24619315` in `CITATION.cff`, the README
  "Cite this" section, and the DOI badge (previously the v1 version DOI
  `10.5281/zenodo.24619316`).
- Describe `enterprise-strict-demo` as an alternative policy rather than a
  "stricter" one, matching the preprint v2 correction.
- Include `tests/` in the source distribution.

## [0.1.0] — 2026-12-02

First installable release of the Predict-then-Compile compiler.

- Package the compiler, data helpers, and bundled YAML policies as
  `predict-then-compile` (import: `predict_then_compile`).
- Add a `predict-then-compile` CLI and a minimal policy-swap example that
  runs without the AgentRisk dataset.
- Add `CITATION.cff`, a Zenodo DOI badge, and packaging metadata for PyPI.
- Keep the original module paths (`policy_compiler`, `baseline_tfidf`, and
  so on) as thin wrappers so existing research commands still work.

[2.2.0]: https://github.com/sudheervallandas/predict-then-compile/releases/tag/v2.2.0
[2.1.0]: https://github.com/sudheervallandas/predict-then-compile/releases/tag/v2.1.0
[2.0.0]: https://github.com/sudheervallandas/predict-then-compile/releases/tag/v2.0.0
[0.1.0]: https://github.com/sudheervallandas/predict-then-compile/releases/tag/v0.1.0

