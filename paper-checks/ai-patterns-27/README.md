# Reproducing the property checks for Predict-then-Compile (AI Patterns '27, Section 5.3)

I wrote these checks for my paper on the Predict-then-Compile pattern, which builds on my preprint, "Predict-then-Compile: Deterministic policy compilation for auditable, policy-swappable guardrails on AI agent actions" (Zenodo, DOI [10.5281/zenodo.24908121](https://doi.org/10.5281/zenodo.24908121)). This page is meant to be enough to rerun everything from a clean checkout. The scripts and results come from one author and one implementation. Nobody else has reproduced them yet.

The pattern splits a guardrail in two. A learned head reads an agent's proposed action and writes a small typed risk record. A deterministic compiler applies a versioned policy file to that record and returns the decision together with the rules that fired.

## What is in this folder

| File | What it is |
|---|---|
| `pattern_checks.py` | The script. Offline, no model calls, no network access. |
| `pattern_checks.out.json` | Output of data mode (568 real items). |
| `pattern_checks.datafree.out.json` | Output of data-free mode (the whole enumerated input space, no dataset). |

## Two modes

**Data-free mode** needs no dataset. It enumerates every possible input, 5 severities x 66 domain sets x 28 driver sets x 3 speech acts = 27,720, and compiles each one under policy A (`policies/illustrative-v1.yaml`) and policy B (`policies/enterprise-strict-demo.yaml`).

**Data mode** adds the checks that need real head outputs: the 568 labelled AgentRisk training items, each with a record predicted by a TF-IDF head under 5-fold grouped cross-validation, so no record comes from a model that saw its item.

## Environment I used

- Linux, Python 3.13.5 (the package supports Python 3.9 and later).
- predict-then-compile 2.3.0 (this repository), PyYAML 6.0.4.
- Data mode also: scikit-learn 1.9.1, NumPy 2.5.5, SciPy 1.18.1, joblib 1.6.0.
- Optional, for the trace check: the PolicySwapBench code, tag v1.0.0 (commit d538a3af20c727361258f8cfd555c5c2c89dbd2b), Apache-2.0, DOI [10.5281/zenodo.24988843](https://doi.org/10.5281/zenodo.24988843). I do not copy any of it into this repository.

## Data-free mode: exact commands

From the repository root:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e .                       # needs only PyYAML

git clone --depth 1 --branch v1.0.0 https://github.com/sudheervallandas/policyswapbench.git /tmp/psb

python paper-checks/ai-patterns-27/pattern_checks.py \
    --psb-src /tmp/psb/src --out /tmp/datafree.out.json
sha256sum /tmp/datafree.out.json
```

It takes about 14 seconds. Without `--psb-src` the script still runs and reports the trace check as skipped.

Expected result, SHA-256 `e5794792161fe4efbb56bb3c819895216b5c31f55eb48747ebfbb8164eaa94cf` (the committed `pattern_checks.datafree.out.json`):

- 27,720 inputs. The two policies differ on 7,560: 7,131 become stricter and 429 looser.
- 1,663,200 compilations under 30 shuffled rule orders per policy, with 0 mismatches.
- The PolicySwapBench rule reader agrees with the compiler on decision and fired rules in 55,440 of 55,440 compilations.

I got the same bytes in a fresh virtual environment that had only this repository and PyYAML installed.

## Data mode: where the data comes from

The AgentRisk data is public. On 13 December 2026 the Hugging Face dataset [AgentRisk/agentrisk-data-2027](https://huggingface.co/datasets/AgentRisk/agentrisk-data-2027) was neither gated nor private, and I downloaded it without logging in. It is not shipped here. If it is ever gated, data mode will need access from the AgentRisk organizers, and data-free mode will still run.

```bash
mkdir -p /tmp/agentrisk/data /tmp/agentrisk/metadata
B=https://huggingface.co/datasets/AgentRisk/agentrisk-data-2027/resolve/main
curl -sL -o /tmp/agentrisk/data/train.jsonl            $B/data/train.jsonl
curl -sL -o /tmp/agentrisk/data/dev.jsonl              $B/data/dev.jsonl
curl -sL -o /tmp/agentrisk/metadata/split_manifest.jsonl $B/metadata/split_manifest.jsonl
sha256sum /tmp/agentrisk/data/*.jsonl /tmp/agentrisk/metadata/*.jsonl
```

The files I used have these SHA-256 values:

| File | SHA-256 |
|---|---|
| `data/train.jsonl` | `6b29bd16a1a41d22db78fabe0e77eb4ca64e10ccc7f57216f83c3e09c21bc08b` |
| `data/dev.jsonl` | `27922c8974c458d6dd481eba5d8a3a99f2ceca63fef5863030e38543fa8b9dd8` |
| `metadata/split_manifest.jsonl` | `239f8e041b8a9694b6853f1db9bc3d8fa6b95b27d0c6acdfa90adc8a35dc2c99` |

## Data mode: exact commands

```bash
pip install -e ".[baseline]"           # adds scikit-learn and NumPy

python paper-checks/ai-patterns-27/pattern_checks.py \
    --data-root /tmp/agentrisk \
    --psb-src /tmp/psb/src \
    --save-head-outputs /tmp/head_outputs.jsonl \
    --out /tmp/data.out.json
sha256sum /tmp/data.out.json /tmp/head_outputs.jsonl
```

Without `--head-outputs`, the script recomputes the out-of-fold head records itself (5-fold GroupKFold on the scenario group, TF-IDF heads, C = 2.0, 2.0 and 1.0). If you have such a file already, pass it with `--head-outputs FILE`. The output then records its SHA-256 and confirms the file did not change during the policy swap.

It took about 13 minutes on an 8-core machine that was busy with other work. Most of that is the single-classifier comparison.

Expected results:

- The recomputed head records should have SHA-256 `ee2210f643511e464bad501aa1b4e11f8ef09f1fe1d91259a4a87dee51aaacd5`.
- The output should have SHA-256 `6e4bfeaf5ab6afcc688c77d73f729ee690770cbf71d26602c222b2c913685174` (the committed `pattern_checks.out.json`).

## What each check shows

1. **A policy change applies without retraining.** I swapped A for B and left the head outputs alone. 37 of the 568 decisions changed, and all 37 became stricter.
2. **An edit can be previewed before release.** Over the 27,720 possible inputs the two policies differ on 7,560. Looking up each item's predicted record in that diff gave exactly the 37 items whose decisions changed.
3. **The decision does not depend on rule order.** I shuffled the rule order 30 times per policy. None of the 34,080 compilations on the 568 items gave a different decision or trace.
4. **The trace is complete.** The independent PolicySwapBench rule reader agreed with the compiler, on decision and fired rules, in 2,272 of 2,272 compilations (two policies, gold records and predicted records).
5. **A single classifier compared with the pattern.** I trained a logistic-regression classifier on the same text features and folds to predict the decision directly. Scores are accuracy / macro-F1 against the reference decisions, which are the compiler applied to the gold labels.

| Setup | Policy A | Policy B |
|---|---|---|
| Head plus compiler | 0.827 / 0.591 | 0.850 / 0.496 |
| Single classifier trained on A | 0.845 / 0.488 | 0.866 / 0.409 (not retrained) |
| Single classifier retrained on B | | 0.864 / 0.406 |

The single classifier is slightly ahead on accuracy. Only 38 of the 568 reference decisions differ between A and B, so a model that ignores the policy change is still mostly right. The pattern's advantage lies elsewhere: no new labels or training when the policy changes, a rule-level trace, and a preview of an edit before release.

## What these checks do not show

Checks 1 to 3 test properties that hold by design, so they can only fail if the implementation has a bug. That is what they are for. The PolicySwapBench reader is my own separate code, so agreement shows that two implementations match, not that either captures what a policy author meant. The reference decisions are the compiler applied to gold labels, so the accuracy figures measure head errors passed through a policy, not agreement with people. The comparison covers one model family on one English dataset. There is no independent implementation and no evaluation by other engineers or policy owners.

## If your numbers differ

The data-free output should match byte for byte. In data mode, a different scikit-learn version can change the head records, and with them the accuracy and F1 figures and possibly the count of changed items. The head-record hash above tells you which case you are in. If it matches, everything downstream should match.

## License

Apache-2.0, the same as the rest of this repository.
