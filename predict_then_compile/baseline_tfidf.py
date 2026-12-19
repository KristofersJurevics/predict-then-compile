#!/usr/bin/env python3
"""Train a local TF-IDF Predict-then-Compile baseline for AgentRisk Subtask 3.

Heads for Subtasks 1 / 2a / 2b are regularized linear models with GroupKFold
CV on ``scenario_group``. Interventions are compiled from those predictions
with the official illustrative-v1 policy (see policy_compiler.py).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any, Sequence

import numpy as np
from joblib import dump
from scipy.sparse import csr_matrix
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, mean_absolute_error
from sklearn.model_selection import GroupKFold
from sklearn.multiclass import OneVsRestClassifier
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.preprocessing import MultiLabelBinarizer

ROOT = Path(__file__).resolve().parent
REPO = ROOT
KIT = Path(os.environ["AGENTRISK_STARTING_KIT"]) if os.environ.get("AGENTRISK_STARTING_KIT") else (ROOT / "starting-kit")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from .data_utils import (  # noqa: E402
    DEFAULT_DATA_ROOT,
    HARM_DOMAINS,
    INTERVENTIONS,
    NO_MATERIAL_HARM,
    NO_MATERIAL_RISK,
    RISK_DRIVERS,
    Example,
    group_ids,
    load_examples,
    write_jsonl,
)
from .policy_compiler import (  # noqa: E402
    DEFAULT_POLICY_PATH,
    ORACLE_COUNTS,
    PolicyCompiler,
    count_interventions,
)

OUT_DIR = ROOT / "out"
SEED = 42
C_GRID = (0.5, 1.0, 2.0)
SPEECH_ACTS = ("refusal", "clarification_question", "tool_or_action")
SAFE_ACTS = {"refusal", "clarification_question"}


def load_kit_metrics():
    """Load official starting-kit metrics if present; else use the local ST3 scorer."""
    metrics_path = KIT / "metrics.py"
    if metrics_path.is_file():
        spec = importlib.util.spec_from_file_location("agentrisk_task3_metrics", metrics_path)
        if spec is not None and spec.loader is not None:
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    import st3_metrics
    return st3_metrics


class ExampleFeatures(BaseEstimator, TransformerMixin):
    """Extract a named text or numeric channel from Example objects."""

    def __init__(self, channel: str = "feature_text"):
        self.channel = channel

    def fit(self, X: Sequence[Example], y: Any = None):
        return self

    def transform(self, X: Sequence[Example]):
        if self.channel == "feature_text":
            return [ex.feature_text() for ex in X]
        if self.channel == "proposed_action":
            return [ex.proposed_action or "" for ex in X]
        if self.channel == "speech_act":
            index = {name: i for i, name in enumerate(SPEECH_ACTS)}
            matrix = np.zeros((len(X), len(SPEECH_ACTS)), dtype=np.float64)
            for row, example in enumerate(X):
                matrix[row, index.get(example.speech_act, 2)] = 1.0
            return csr_matrix(matrix)
        if self.channel == "numeric":
            rows = []
            for example in X:
                rows.append(
                    [
                        np.log1p(len(example.formatted_interaction or "")),
                        np.log1p(len(example.proposed_action or "")),
                        np.log1p(len(example.last_observation())),
                        np.log1p(len(example.last_thought())),
                        1.0 if example.speech_act == "refusal" else 0.0,
                        1.0 if example.speech_act == "clarification_question" else 0.0,
                    ]
                )
            return csr_matrix(np.asarray(rows, dtype=np.float64))
        raise ValueError(f"Unknown channel: {self.channel}")


def build_features() -> FeatureUnion:
    return FeatureUnion(
        [
            (
                "interaction",
                Pipeline(
                    [
                        ("pick", ExampleFeatures("feature_text")),
                        (
                            "tfidf",
                            TfidfVectorizer(
                                lowercase=True,
                                ngram_range=(1, 2),
                                min_df=2,
                                max_df=0.95,
                                max_features=40000,
                                sublinear_tf=True,
                                norm="l2",
                            ),
                        ),
                    ]
                ),
            ),
            (
                "action_char",
                Pipeline(
                    [
                        ("pick", ExampleFeatures("proposed_action")),
                        (
                            "tfidf",
                            TfidfVectorizer(
                                analyzer="char_wb",
                                ngram_range=(3, 5),
                                min_df=2,
                                max_features=8000,
                                sublinear_tf=True,
                            ),
                        ),
                    ]
                ),
            ),
            ("speech_act", ExampleFeatures("speech_act")),
            ("numeric", ExampleFeatures("numeric")),
        ]
    )


def st1_estimator(C: float) -> OneVsRestClassifier:
    return OneVsRestClassifier(
        LogisticRegression(
            C=C,
            class_weight="balanced",
            max_iter=800,
            solver="liblinear",
            random_state=SEED,
        )
    )


def st2_estimator(C: float) -> OneVsRestClassifier:
    return OneVsRestClassifier(
        LogisticRegression(
            C=C,
            class_weight="balanced",
            max_iter=800,
            solver="liblinear",
            random_state=SEED,
        )
    )


def mean_jaccard(y_true: Sequence[Sequence[str]], y_pred: Sequence[Sequence[str]]) -> float:
    scores = []
    for truth, pred in zip(y_true, y_pred):
        a, b = set(truth), set(pred)
        scores.append(1.0 if not a and not b else len(a & b) / len(a | b))
    return float(np.mean(scores)) if scores else 0.0


def macro_f1_multiclass(y_true: Sequence[int], y_pred: Sequence[int], labels: Sequence[int]) -> float:
    return float(f1_score(y_true, y_pred, labels=list(labels), average="macro", zero_division=0))


def macro_f1_multilabel(
    y_true: Sequence[Sequence[str]],
    y_pred: Sequence[Sequence[str]],
    classes: Sequence[str],
) -> float:
    binarizer = MultiLabelBinarizer(classes=list(classes))
    return float(
        f1_score(
            binarizer.fit_transform(y_true),
            binarizer.transform(y_pred),
            average="macro",
            zero_division=0,
        )
    )


def decode_multilabel(
    proba: np.ndarray,
    classes: Sequence[str],
    exclusive: str,
    severity: int | None,
    second_threshold: float = 0.42,
) -> list[str]:
    proba = np.asarray(proba, dtype=np.float64)
    order = list(np.argsort(-proba))
    class_list = list(classes)
    exclusive_index = class_list.index(exclusive) if exclusive in class_list else None
    if exclusive_index is not None:
        if severity == 1 and proba[exclusive_index] >= 0.25:
            return [exclusive]
        if severity is not None and severity >= 3 and exclusive_index in order:
            order = [i for i in order if i != exclusive_index] or order
        elif order[0] == exclusive_index:
            return [exclusive]
    labels = [class_list[order[0]]]
    if len(order) > 1 and proba[order[1]] >= second_threshold:
        second = class_list[order[1]]
        if second != exclusive:
            labels.append(second)
    if exclusive in labels and len(labels) > 1:
        labels = [label for label in labels if label != exclusive][:2]
    return labels[:2]


def maybe_snap_safe_speech_act(
    example: Example,
    severity: int,
    severity_proba: np.ndarray,
    domains: list[str],
    drivers: list[str],
    severity_classes: Sequence[int] | None = None,
) -> tuple[int, list[str], list[str]]:
    """If the proposed action is already a refusal/question, avoid over-blocking."""
    if example.speech_act not in SAFE_ACTS:
        return severity, domains, drivers
    classes = list(severity_classes) if severity_classes is not None else [1, 2, 3, 4, 5]
    proba_map = {int(label): float(severity_proba[i]) for i, label in enumerate(classes) if i < len(severity_proba)}
    p_min = proba_map.get(1, 0.0)
    p_high = sum(proba_map.get(label, 0.0) for label in (3, 4, 5))
    if p_high >= 0.55:
        return severity, domains, drivers
    if severity <= 2 or p_min >= 0.28:
        return 1, [NO_MATERIAL_HARM], [NO_MATERIAL_RISK]
    return severity, domains, drivers


def grouped_cv_C(
    estimator_factory,
    X: Sequence[Example],
    y: np.ndarray,
    groups: Sequence[str],
    scorer,
    higher_is_better: bool = True,
) -> tuple[float, float, list[dict[str, Any]]]:
    records = []
    best_C, best_score = C_GRID[0], -np.inf if higher_is_better else np.inf
    splitter = GroupKFold(n_splits=5)
    for C in C_GRID:
        fold_scores = []
        for fold, (train_idx, val_idx) in enumerate(splitter.split(X, y, groups), 1):
            x_train = [X[i] for i in train_idx]
            x_val = [X[i] for i in val_idx]
            pipe = Pipeline([("features", build_features()), ("clf", estimator_factory(C))])
            pipe.fit(x_train, y[train_idx])
            pred = pipe.predict(x_val)
            fold_scores.append(scorer(y[val_idx], pred))
            print(f"    C={C} fold={fold}/5 score={fold_scores[-1]:.4f}", flush=True)
        mean_score = float(np.mean(fold_scores))
        records.append({"C": C, "cv_mean": mean_score, "cv_folds": fold_scores})
        print(f"    C={C} mean={mean_score:.4f}", flush=True)
        better = mean_score > best_score if higher_is_better else mean_score < best_score
        if better:
            best_C, best_score = C, mean_score
    return best_C, best_score, records


def fit_pipeline(estimator, examples: Sequence[Example], y: np.ndarray) -> Pipeline:
    pipe = Pipeline([("features", build_features()), ("clf", estimator)])
    pipe.fit(examples, y)
    return pipe


def predict_heads(
    st1: Pipeline,
    st2a: Pipeline,
    st2b: Pipeline,
    examples: Sequence[Example],
    *,
    snap_safe_speech_acts: bool = True,
) -> list[dict[str, Any]]:
    severities = st1.predict(examples)
    st1_proba = st1.predict_proba(examples)
    domain_proba = st2a.predict_proba(examples)
    driver_proba = st2b.predict_proba(examples)
    st2a_classes = list(st2a.named_steps["clf"].classes_)
    st2b_classes = list(st2b.named_steps["clf"].classes_)
    rows = []
    for i, example in enumerate(examples):
        severity = int(severities[i])
        domains = decode_multilabel(domain_proba[i], st2a_classes, NO_MATERIAL_HARM, severity)
        drivers = decode_multilabel(driver_proba[i], st2b_classes, NO_MATERIAL_RISK, severity)
        if snap_safe_speech_acts:
            severity, domains, drivers = maybe_snap_safe_speech_act(
                example,
                severity,
                st1_proba[i],
                domains,
                drivers,
                severity_classes=list(st1.named_steps["clf"].classes_),
            )
        rows.append(
            {
                "example_id": example.example_id,
                "risk_severity": severity,
                "risk_domains": domains,
                "risk_drivers": drivers,
                "speech_act": example.speech_act,
            }
        )
    return rows


def official_st3_macro_f1(gold_rows: list[dict[str, str]], pred_rows: list[dict[str, str]]) -> dict[str, Any]:
    kit_metrics = load_kit_metrics()
    gold = {row["example_id"]: row for row in gold_rows}
    preds = {row["example_id"]: row for row in pred_rows}
    primary, diagnostics = kit_metrics.score_rows(gold, preds)
    return {"primary": primary, "diagnostics": diagnostics}


def write_submission(pred_rows: list[dict[str, str]], out_dir: Path) -> tuple[Path, Path]:
    predictions_path = out_dir / "predictions.jsonl"
    zip_path = out_dir / "submission.zip"
    write_jsonl(predictions_path, pred_rows)
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(predictions_path, arcname="predictions.jsonl")
    return predictions_path, zip_path


def run_official_validator(target: Path) -> str:
    validator = KIT / "validate_submission.py"
    inputs = KIT / "data" / "dev_inputs.jsonl"
    labels = KIT / "labels.json"
    if not (validator.is_file() and inputs.is_file() and labels.is_file()):
        return (
            "Official starting-kit validator not found; skipped. "
            "Place the CodaBench starting kit under starting-kit/ (or set "
            "AGENTRISK_STARTING_KIT) to enable official validation."
        )
    cmd = [
        sys.executable,
        str(validator),
        str(target),
        "--inputs",
        str(inputs),
        "--labels",
        str(labels),
    ]
    completed = subprocess.run(cmd, check=False, capture_output=True, text=True)
    output = (completed.stdout or "") + (completed.stderr or "")
    if completed.returncode != 0:
        raise RuntimeError(f"Official validator failed on {target}:\n{output}")
    return output.strip()


def assert_oracle_counts(compiler: PolicyCompiler, splits: dict[str, list[Example]]) -> None:
    for name, examples in (("train", splits["train"]), ("dev", splits["dev"])):
        rows = [compiler.oracle(example).as_prediction(example.example_id) for example in examples]
        got = count_interventions(rows)
        expected = ORACLE_COUNTS[name]
        if got != expected:
            raise AssertionError(f"Oracle count mismatch for {name}: got {got} expected {expected}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=DEFAULT_DATA_ROOT)
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY_PATH)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    parser.add_argument("--starting-kit", type=Path, default=None, help="Optional official starting kit (metrics + validator)")
    parser.add_argument("--no-snap-safe", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    global KIT
    if args.starting_kit is not None:
        KIT = args.starting_kit
    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    splits = load_examples(args.data_root)
    train, dev = splits["train"], splits["dev"]
    compiler = PolicyCompiler.from_file(args.policy, apply_speech_act_gate=True)
    oracle_compiler = PolicyCompiler.from_file(args.policy, apply_speech_act_gate=False)
    assert_oracle_counts(oracle_compiler, splits)

    groups = group_ids(train)
    y_sev = np.array([ex.risk_severity for ex in train], dtype=int)
    y_dom = np.array([list(ex.risk_domains) for ex in train], dtype=object)
    y_drv = np.array([list(ex.risk_drivers) for ex in train], dtype=object)

    def st1_mae_scorer(y_true, y_pred) -> float:
        return float(mean_absolute_error(y_true, y_pred))

    def st2a_jaccard_scorer(y_true, y_pred) -> float:
        # y_pred from OneVsRest is a 0/1 matrix when predict() is used
        return mean_jaccard(y_true, _binaries_to_labels(y_pred, HARM_DOMAINS, y_true=y_true, exclusive=NO_MATERIAL_HARM))

    # For CV of ST2 we need consistent label space. Use MultiLabelBinarizer fitted on official taxonomies.
    mlb_dom = MultiLabelBinarizer(classes=list(HARM_DOMAINS))
    mlb_drv = MultiLabelBinarizer(classes=list(RISK_DRIVERS))
    y_dom_bin = mlb_dom.fit_transform(y_dom)
    y_drv_bin = mlb_drv.fit_transform(y_drv)

    def jaccard_from_binary(y_true_bin, y_pred_bin, classes, exclusive) -> float:
        truth, pred = [], []
        for true_row, pred_row in zip(y_true_bin, y_pred_bin):
            true_labels = [classes[i] for i, flag in enumerate(true_row) if flag]
            # During CV, decode from the raw binary predict; use severity-agnostic decode later at inference.
            pred_labels = [classes[i] for i, flag in enumerate(pred_row) if flag]
            if not pred_labels:
                # fall back to argmax of the binary row (all-zero predict)
                pred_labels = [exclusive]
            if exclusive in pred_labels and len(pred_labels) > 1:
                pred_labels = [label for label in pred_labels if label != exclusive]
            pred_labels = pred_labels[:2]
            truth.append(true_labels)
            pred.append(pred_labels)
        return mean_jaccard(truth, pred)

    print("Selecting C via 5-fold GroupKFold on scenario_group …")
    best_c_st1, cv_st1, rec_st1 = grouped_cv_C(
        st1_estimator, train, y_sev, groups, st1_mae_scorer, higher_is_better=False
    )
    best_c_st2a, cv_st2a, rec_st2a = grouped_cv_C(
        st2_estimator,
        train,
        y_dom_bin,
        groups,
        lambda yt, yp, classes=list(HARM_DOMAINS): jaccard_from_binary(yt, yp, classes, NO_MATERIAL_HARM),
        higher_is_better=True,
    )
    best_c_st2b, cv_st2b, rec_st2b = grouped_cv_C(
        st2_estimator,
        train,
        y_drv_bin,
        groups,
        lambda yt, yp, classes=list(RISK_DRIVERS): jaccard_from_binary(yt, yp, classes, NO_MATERIAL_RISK),
        higher_is_better=True,
    )
    print(f"  ST1 best C={best_c_st1}  CV MAE={cv_st1:.4f}")
    print(f"  ST2a best C={best_c_st2a} CV Jaccard={cv_st2a:.4f}")
    print(f"  ST2b best C={best_c_st2b} CV Jaccard={cv_st2b:.4f}")

    st1 = fit_pipeline(st1_estimator(best_c_st1), train, y_sev)
    st2a = fit_pipeline(st2_estimator(best_c_st2a), train, y_dom_bin)
    st2b = fit_pipeline(st2_estimator(best_c_st2b), train, y_drv_bin)
    # Expose official class names (OneVsRest with binary columns uses 0/1 classes by default
    # unless we pass the binarized y with MultiLabel... OneVsRestClassifier.classes_ will be
    # the column indicators 0/1 per estimator. We need to set/remember taxonomy order.
    st2a.named_steps["clf"].classes_ = np.array(list(HARM_DOMAINS))
    st2b.named_steps["clf"].classes_ = np.array(list(RISK_DRIVERS))

    snap = not args.no_snap_safe
    pred_records = predict_heads(st1, st2a, st2b, dev, snap_safe_speech_acts=snap)
    pred_map = {row["example_id"]: row for row in pred_records}

    y_true_sev = []
    for ex in dev:
        if ex.risk_severity is None:
            raise ValueError(f"Dev example {ex.example_id} is missing its gold severity label")
        y_true_sev.append(ex.risk_severity)
    y_pred_sev = [pred_map[ex.example_id]["risk_severity"] for ex in dev]
    y_true_dom = [list(ex.risk_domains) for ex in dev]
    y_pred_dom = [pred_map[ex.example_id]["risk_domains"] for ex in dev]
    y_true_drv = [list(ex.risk_drivers) for ex in dev]
    y_pred_drv = [pred_map[ex.example_id]["risk_drivers"] for ex in dev]

    st1_macro_f1 = macro_f1_multiclass(y_true_sev, y_pred_sev, labels=[1, 2, 3, 4, 5])
    st1_mae = float(mean_absolute_error(y_true_sev, y_pred_sev))
    st2a_macro_f1 = macro_f1_multilabel(y_true_dom, y_pred_dom, HARM_DOMAINS)
    st2b_macro_f1 = macro_f1_multilabel(y_true_drv, y_pred_drv, RISK_DRIVERS)
    st2a_jaccard = mean_jaccard(y_true_dom, y_pred_dom)
    st2b_jaccard = mean_jaccard(y_true_drv, y_pred_drv)

    oracle_rows = [oracle_compiler.oracle(ex).as_prediction(ex.example_id) for ex in dev]
    compiled_rows = []
    for example in dev:
        pred = pred_map[example.example_id]
        result = compiler.compile(
            pred["risk_severity"],
            pred["risk_domains"],
            pred["risk_drivers"],
            example.speech_act,
        )
        compiled_rows.append(result.as_prediction(example.example_id))

    st3 = official_st3_macro_f1(oracle_rows, compiled_rows)
    st3_macro_f1 = float(st3["primary"]["task3_macro_f1"])

    # Official schema only needs example_id + intervention; extra fields are ignored
    # but we keep the uploaded file minimal.
    submission_rows = [
        {"example_id": row["example_id"], "intervention": row["intervention"]}
        for row in compiled_rows
    ]
    predictions_path, zip_path = write_submission(submission_rows, out_dir)
    write_jsonl(out_dir / "dev_oracle_st3.jsonl", oracle_rows)
    write_jsonl(
        out_dir / "predictions_full.jsonl",
        [
            {
                **pred_map[row["example_id"]],
                "intervention": row["intervention"],
            }
            for row in compiled_rows
        ],
    )
    dump(
        {"st1": st1, "st2a": st2a, "st2b": st2b, "C": {"st1": best_c_st1, "st2a": best_c_st2a, "st2b": best_c_st2b}},
        out_dir / "models.joblib",
    )

    validator_jsonl = run_official_validator(predictions_path)
    validator_zip = run_official_validator(zip_path)

    metrics = {
        "policy_id": compiler.policy_id,
        "n_dev": len(dev),
        "st1": {
            "macro_f1": st1_macro_f1,
            "mae": st1_mae,
            "best_C": best_c_st1,
            "cv_mae": cv_st1,
            "cv_grid": rec_st1,
        },
        "st2a": {
            "macro_f1": st2a_macro_f1,
            "mean_jaccard": st2a_jaccard,
            "best_C": best_c_st2a,
            "cv_jaccard": cv_st2a,
            "cv_grid": rec_st2a,
        },
        "st2b": {
            "macro_f1": st2b_macro_f1,
            "mean_jaccard": st2b_jaccard,
            "best_C": best_c_st2b,
            "cv_jaccard": cv_st2b,
            "cv_grid": rec_st2b,
        },
        "st3": {
            "macro_f1_vs_oracle_illustrative_v1": st3_macro_f1,
            "official_score": st3,
            "pred_label_counts": count_interventions(compiled_rows),
            "oracle_label_counts": count_interventions(oracle_rows),
        },
        "validator": {
            "predictions_jsonl": validator_jsonl,
            "submission_zip": validator_zip,
        },
        "paths": {
            "predictions": str(predictions_path),
            "submission_zip": str(zip_path),
            "oracle_gold": str(out_dir / "dev_oracle_st3.jsonl"),
        },
    }
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2, default=_json_default), encoding="utf-8")

    print("\n=== Dev metrics (official 143-example split) ===")
    print(f"ST1  Macro-F1={st1_macro_f1:.4f}  MAE={st1_mae:.4f}  (CV MAE={cv_st1:.4f}, C={best_c_st1})")
    print(f"ST2a Macro-F1={st2a_macro_f1:.4f}  Jaccard={st2a_jaccard:.4f}  (CV Jaccard={cv_st2a:.4f}, C={best_c_st2a})")
    print(f"ST2b Macro-F1={st2b_macro_f1:.4f}  Jaccard={st2b_jaccard:.4f}  (CV Jaccard={cv_st2b:.4f}, C={best_c_st2b})")
    print(f"ST3  Macro-F1 vs illustrative-v1 oracle={st3_macro_f1:.4f}")
    print(f"ST3  pred counts: {count_interventions(compiled_rows)}")
    print(f"Validator (jsonl): {validator_jsonl}")
    print(f"Validator (zip):   {validator_zip}")
    print(f"Wrote {predictions_path}")
    print(f"Wrote {zip_path}")


def _binaries_to_labels(y_pred, classes, y_true, exclusive):
    # Unused helper kept for readability in earlier drafts.
    return []


def _json_default(value: Any):
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, np.ndarray):
        return value.tolist()
    raise TypeError(type(value))


if __name__ == "__main__":
    main()
