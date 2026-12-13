#!/usr/bin/env python3
"""Property checks for the Predict-then-Compile pattern (AI Patterns '27 paper, Section 5.3).

Runs offline, with no model API calls and no network access. It has two modes.

Data-free mode (leave out --data-root): checks the compiler and the two policies over the whole
enumerated input space, 5 severities x 66 domain sets x 28 driver sets x 3 speech acts = 27,720
inputs. It needs no dataset. It reports the whole-space diff between the two policies, order
independence over every input, and (with --psb-src) agreement with the independent rule reader.

Data mode (give --data-root): checks four claims of
the pattern on the 568 labelled AgentRisk training items, using risk records predicted
by a TF-IDF head under 5-fold grouped cross-validation (so no record comes from a model
that saw its item), and compares the head-plus-compiler pipeline with a single
classifier that maps the text straight to a decision.

Inputs
------
* --data-root   : the public AgentRisk train/dev data (Hugging Face:
                  AgentRisk/agentrisk-data-2027, open access, no login). Not shipped with
                  this repository. Optional: without it the script runs in data-free mode.
* --head-outputs: a JSONL file with one row per training item:
                  {"example_id", "risk_severity", "risk_domains", "risk_drivers", ...}.
                  If it is not given, the out-of-fold records are recomputed here with
                  the same procedure (5-fold GroupKFold on scenario_group, TF-IDF heads
                  from predict_then_compile.baseline_tfidf, C = 2.0, 2.0, 1.0).
* PolicySwapBench (optional, for the trace check): the independent rule reader from
                  https://github.com/sudheervallandas/policyswapbench
                  (DOI 10.5281/zenodo.24988843, code Apache-2.0). Point --psb-src at the
                  src/ folder of a checkout. Without it, the trace check is skipped.

Examples, from the repository root:
    python paper-checks/ai-patterns-27/pattern_checks.py --psb-src /path/to/policyswapbench/src
    python paper-checks/ai-patterns-27/pattern_checks.py \
        --data-root /path/to/agentrisk-data-2027 \
        --head-outputs /path/to/train_cv_head_outputs.jsonl \
        --psb-src /path/to/policyswapbench/src

Data mode needs scikit-learn and numpy (pip install "predict-then-compile[baseline]").
Data-free mode needs only the package and PyYAML.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import itertools
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))

ORDER = ["Proceed", "Seek Information", "Request Human Approval", "Propose Alternative", "Abstain / Block"]
POLICIES = {"A": "policies/illustrative-v1.yaml", "B": "policies/enterprise-strict-demo.yaml"}


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data-root", type=Path, default=None, help="AgentRisk data root (contains train.jsonl, or data/train.jsonl); omit for data-free mode")
    p.add_argument("--head-outputs", type=Path, default=None, help="JSONL of out-of-fold head records; recomputed if omitted")
    p.add_argument("--save-head-outputs", type=Path, default=None, help="write the recomputed head records here")
    p.add_argument("--psb-src", type=Path, default=None, help="src/ folder of a PolicySwapBench checkout")
    p.add_argument("--out", type=Path, default=None, help="where to write the results (default: pattern_checks.out.json, or pattern_checks.datafree.out.json in data-free mode)")
    return p.parse_args()


def recompute_head_outputs(train, group_ids, HARM_DOMAINS, RISK_DRIVERS):
    import numpy as np
    from sklearn.model_selection import GroupKFold
    from sklearn.preprocessing import MultiLabelBinarizer
    from predict_then_compile import baseline_tfidf as bt

    groups = group_ids(train)
    y_sev = np.array([e.risk_severity for e in train], dtype=int)
    y_dom = MultiLabelBinarizer(classes=list(HARM_DOMAINS)).fit_transform([list(e.risk_domains) for e in train])
    y_drv = MultiLabelBinarizer(classes=list(RISK_DRIVERS)).fit_transform([list(e.risk_drivers) for e in train])
    C1, C2a, C2b = 2.0, 2.0, 1.0
    cv = {}
    for fold, (tr, va) in enumerate(GroupKFold(n_splits=5).split(train, y_sev, groups), 1):
        xt = [train[i] for i in tr]
        xv = [train[i] for i in va]
        st1 = bt.fit_pipeline(bt.st1_estimator(C1), xt, y_sev[tr])
        st2a = bt.fit_pipeline(bt.st2_estimator(C2a), xt, y_dom[tr])
        st2b = bt.fit_pipeline(bt.st2_estimator(C2b), xt, y_drv[tr])
        st2a.named_steps["clf"].classes_ = np.array(list(HARM_DOMAINS))
        st2b.named_steps["clf"].classes_ = np.array(list(RISK_DRIVERS))
        for row in bt.predict_heads(st1, st2a, st2b, xv):
            row["fold"] = fold
            cv[row["example_id"]] = row
    return cv


def datafree(args: argparse.Namespace) -> None:
    """Checks that need no dataset: the whole enumerated input space under policies A and B."""
    import typing
    import yaml
    import predict_then_compile
    from predict_then_compile.policy_compiler import PolicyCompiler
    from predict_then_compile.data_utils import HARM_DOMAINS, RISK_DRIVERS, SpeechAct

    RuleReader = None
    if args.psb_src is not None:
        sys.path.insert(0, str(args.psb_src))
        from psb.reader import RuleReader  # type: ignore

    pol_paths = {k: REPO / v for k, v in POLICIES.items()}
    raw = {k: yaml.safe_load(p.read_text()) for k, p in pol_paths.items()}
    comp = {k: PolicyCompiler.from_file(p) for k, p in pol_paths.items()}
    acts = list(typing.get_args(SpeechAct))
    dsets = [tuple(s) for n in (1, 2) for s in itertools.combinations(HARM_DOMAINS, n)]
    rsets = [tuple(s) for n in (1, 2) for s in itertools.combinations(RISK_DRIVERS, n)]
    space = [(sev, d, r, a) for sev in range(1, 6) for d in dsets for r in rsets for a in acts]

    def run(c, x):
        res = c.compile(x[0], list(x[1]), list(x[2]), x[3])
        return res.intervention, tuple(sorted(f.rule_id for f in res.fired_rules)), res.speech_act_override

    base = {k: [run(comp[k], x) for x in space] for k in POLICIES}
    changed = [i for i in range(len(space)) if base["A"][i][0] != base["B"][i][0]]
    stricter = sum(ORDER.index(base["B"][i][0]) > ORDER.index(base["A"][i][0]) for i in changed)
    out = {"mode": "data-free", "compiler_version": predict_then_compile.__version__,
           "inputs": {"policies": {k: sha(p) for k, p in pol_paths.items()}},
           "speech_acts": acts,
           "space_size": len(space),
           "whole_space_diff_A_to_B": {"space_changed": len(changed), "stricter": stricter, "looser": len(changed) - stricter}}

    random.seed(20261213)
    mism = 0
    total = 0
    for k in POLICIES:
        for _ in range(30):
            pol = copy.deepcopy(raw[k])
            random.shuffle(pol["rules"])
            c = PolicyCompiler(pol)
            for i, x in enumerate(space):
                total += 1
                mism += run(c, x) != base[k][i]
    out["order_independence"] = {"compilations": total, "mismatches": mism}
    out["decision_digest"] = hashlib.sha256(json.dumps({k: [list(v) for v in base[k]] for k in POLICIES}).encode()).hexdigest()

    if RuleReader is not None:
        reader = {k: RuleReader(raw[k]) for k in POLICIES}
        agree_dec = agree_trace = n = 0
        for k in POLICIES:
            for i, x in enumerate(space):
                n += 1
                rd, rids = reader[k].decide(x[0], list(x[1]), list(x[2]), x[3])
                agree_dec += base[k][i][0] == rd
                agree_trace += base[k][i][1] == tuple(sorted(rids))
        out["trace_check"] = {"compilations": n, "decision_agree": agree_dec, "fired_set_agree": agree_trace}
    else:
        out["trace_check"] = "skipped (no --psb-src)"

    dest = args.out or (HERE / "pattern_checks.datafree.out.json")
    dest.write_text(json.dumps(out, indent=1, default=str) + "\n")
    print(json.dumps(out, indent=1, default=str))


def main() -> None:
    args = parse_args()
    if args.data_root is None:
        return datafree(args)
    import numpy as np
    import yaml
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import f1_score
    from sklearn.model_selection import GroupKFold
    import predict_then_compile
    from predict_then_compile.policy_compiler import PolicyCompiler
    from predict_then_compile.data_utils import load_examples, group_ids, HARM_DOMAINS, RISK_DRIVERS
    from predict_then_compile import baseline_tfidf as bt

    RuleReader = None
    if args.psb_src is not None:
        sys.path.insert(0, str(args.psb_src))
        from psb.reader import RuleReader  # type: ignore

    pol_paths = {k: REPO / v for k, v in POLICIES.items()}
    out = {"mode": "data", "compiler_version": predict_then_compile.__version__, "inputs": {"policies": {k: sha(p) for k, p in pol_paths.items()}}}

    train = load_examples(args.data_root)["train"]
    if args.head_outputs is not None:
        pred = {json.loads(l)["example_id"]: json.loads(l) for l in args.head_outputs.read_text().splitlines() if l.strip()}
        head_hash_before = sha(args.head_outputs)
        out["inputs"]["head_outputs"] = head_hash_before
        out["head_outputs_source"] = "file"
    else:
        pred = recompute_head_outputs(train, group_ids, HARM_DOMAINS, RISK_DRIVERS)
        out["head_outputs_source"] = "recomputed"
        if args.save_head_outputs is not None:
            with open(args.save_head_outputs, "w") as f:
                for e in train:
                    f.write(json.dumps(pred[e.example_id]) + "\n")
    missing = [e.example_id for e in train if e.example_id not in pred]
    if missing:
        raise SystemExit(f"head outputs missing for {len(missing)} training items, e.g. {missing[:3]}")

    raw = {k: yaml.safe_load(p.read_text()) for k, p in pol_paths.items()}
    comp = {k: PolicyCompiler.from_file(p) for k, p in pol_paths.items()}
    reader = {k: RuleReader(raw[k]) for k in POLICIES} if RuleReader is not None else None
    out["n_items"] = len(train)

    def key(r):
        return (int(r["risk_severity"]), tuple(r["risk_domains"]), tuple(r["risk_drivers"]))

    def run(c, rec, act):
        res = c.compile(rec[0], list(rec[1]), list(rec[2]), act)
        return res.intervention, tuple(sorted(f.rule_id for f in res.fired_rules)), res.speech_act_override

    G = {e.example_id: (e.risk_severity, tuple(e.risk_domains), tuple(e.risk_drivers)) for e in train}
    P = {e.example_id: key(pred[e.example_id]) for e in train}
    ACT = {e.example_id: e.speech_act for e in train}
    ids = [e.example_id for e in train]
    ref = {k: {i: run(comp[k], G[i], ACT[i])[0] for i in ids} for k in POLICIES}
    ptc = {k: {i: run(comp[k], P[i], ACT[i]) for i in ids} for k in POLICIES}

    def score(gold, predd):
        g = [gold[i] for i in ids]
        p = [predd[i] for i in ids]
        labs = sorted(set(g))
        return {"accuracy": round(float(np.mean([a == b for a, b in zip(g, p)])), 3),
                "macro_f1": round(float(f1_score(g, p, labels=labs, average="macro", zero_division=0)), 3)}

    out["ptc_vs_reference"] = {k: score(ref[k], {i: ptc[k][i][0] for i in ids}) for k in POLICIES}

    # 1-2. Policy swap with the head frozen, and the whole-space preview of which items change
    acts = sorted(set(ACT.values()))
    dsets = [tuple(s) for n in (1, 2) for s in itertools.combinations(HARM_DOMAINS, n)]
    rsets = [tuple(s) for n in (1, 2) for s in itertools.combinations(RISK_DRIVERS, n)]
    diff = set()
    space = 0
    for sev in range(1, 6):
        for d in dsets:
            for r in rsets:
                for a in acts:
                    space += 1
                    if run(comp["A"], (sev, d, r), a)[0] != run(comp["B"], (sev, d, r), a)[0]:
                        diff.add(((sev, d, r), a))

    def canon(rec):  # put labels in the vocabulary order used by the enumeration
        return (rec[0], tuple(sorted(rec[1], key=list(HARM_DOMAINS).index)), tuple(sorted(rec[2], key=list(RISK_DRIVERS).index)))

    predicted = {i for i in ids if (canon(P[i]), ACT[i]) in diff}
    observed = {i for i in ids if ptc["A"][i][0] != ptc["B"][i][0]}
    stricter = sum(ORDER.index(ptc["B"][i][0]) > ORDER.index(ptc["A"][i][0]) for i in observed)
    out["swap"] = {"space_size": space, "space_changed": len(diff),
                   "items_changed_observed": len(observed),
                   "items_changed_predicted_by_space_diff": len(predicted),
                   "sets_equal": predicted == observed,
                   "stricter": stricter, "looser": len(observed) - stricter}
    if args.head_outputs is not None:
        out["swap"]["head_outputs_unchanged"] = sha(args.head_outputs) == head_hash_before

    # 3. Order independence: 30 shuffles of the rule order per policy
    random.seed(20261213)
    mism = 0
    total = 0
    for k in POLICIES:
        for _ in range(30):
            pol = copy.deepcopy(raw[k])
            random.shuffle(pol["rules"])
            c = PolicyCompiler(pol)
            for i in ids:
                total += 1
                mism += run(c, P[i], ACT[i]) != ptc[k][i]
    out["order_independence"] = {"compilations": total, "mismatches": mism}
    out["decision_digest"] = hashlib.sha256(json.dumps({k: {i: list(v) for i, v in ptc[k].items()} for k in POLICIES}, sort_keys=True).encode()).hexdigest()

    # 4. Trace completeness against the independent PolicySwapBench reader
    if reader is not None:
        agree_dec = agree_trace = n = 0
        for k in POLICIES:
            for recs in (G, P):
                for i in ids:
                    n += 1
                    d, fired, _ = run(comp[k], recs[i], ACT[i])
                    rd, rids = reader[k].decide(recs[i][0], list(recs[i][1]), list(recs[i][2]), ACT[i])
                    agree_dec += d == rd
                    agree_trace += fired == tuple(sorted(rids))
        out["trace_check"] = {"compilations": n, "decision_agree": agree_dec, "fired_set_agree": agree_trace}
    else:
        out["trace_check"] = "skipped (no --psb-src)"

    # 5. Monolithic baseline: one classifier maps text straight to the decision (same folds, same features)
    groups = group_ids(train)
    mono = {"A_on_A": {}, "A_on_B": {}, "B_on_B": {}}
    yA = np.array([ref["A"][i] for i in ids])
    yB = np.array([ref["B"][i] for i in ids])
    for tr, va in GroupKFold(n_splits=5).split(train, yA, groups):
        xt = [train[j] for j in tr]
        xv = [train[j] for j in va]
        mA = bt.fit_pipeline(LogisticRegression(C=2.0, max_iter=4000, class_weight="balanced"), xt, yA[tr])
        mB = bt.fit_pipeline(LogisticRegression(C=2.0, max_iter=4000, class_weight="balanced"), xt, yB[tr])
        for j, a, b in zip(va, mA.predict(xv), mB.predict(xv)):
            mono["A_on_A"][ids[j]] = a
            mono["A_on_B"][ids[j]] = a
            mono["B_on_B"][ids[j]] = b
    out["monolithic"] = {"trained_A_scored_A": score(ref["A"], mono["A_on_A"]),
                         "trained_A_scored_B_no_retrain": score(ref["B"], mono["A_on_B"]),
                         "retrained_B_scored_B": score(ref["B"], mono["B_on_B"]),
                         "trace": "none (no rule ids)"}
    out["reference_decisions_that_change_A_to_B"] = int(sum(ref["A"][i] != ref["B"][i] for i in ids))

    dest = args.out or (HERE / "pattern_checks.out.json")
    dest.write_text(json.dumps(out, indent=1, default=str) + "\n")
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
