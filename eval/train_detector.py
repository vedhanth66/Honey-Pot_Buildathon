"""Fit the calibrated detector (logistic regression over bounded features).

* Training data: synthetic_fit.jsonl ONLY (MiniMax/Mistral generated).
* Regularisation C chosen by 5-fold stratified CV on the fit split (log-loss).
* Decision threshold tau chosen on the validation split as the value that
  maximises F1; ties broken toward the higher threshold (fewer false alarms).
* No test, external, multilingual or ALOBS data is ever seen here.
Writes honey_core/detector_weights.json (coefficients, intercept, tau, metadata)
and eval/results/detector_training.json (CV curve, validation metrics,
feature-correlation summary for the redundancy analysis).
"""
from __future__ import annotations

import json
import sys
from datetime import datetime

import numpy as np
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_score

from eval.common import PROC, RESULTS, ROOT, read_jsonl
from honey_core.features import extract_features, FEATURE_NAMES, FEATURE_GROUPS, conflicting_evidence


def featurize(rows, guard=True):
    X = []
    for r in rows:
        f, _ = extract_features(r["text"], r.get("history"))
        if guard and conflicting_evidence(f):
            for k in FEATURE_GROUPS["LEG_legitimacy"]:
                f[k] = 0.0
        X.append([f[k] for k in FEATURE_NAMES])
    return np.array(X, dtype=float)


def main():
    fit = read_jsonl(PROC / "synthetic_fit.jsonl")
    val = read_jsonl(PROC / "synthetic_val.jsonl")
    Xf, yf = featurize(fit), np.array([r["label"] for r in fit])
    Xv, yv = featurize(val), np.array([r["label"] for r in val])

    cv = StratifiedKFold(5, shuffle=True, random_state=0)
    grid = [0.01, 0.03, 0.1, 0.3, 1.0, 3.0, 10.0, 30.0, 100.0]
    curve = {}
    for C in grid:
        m = LogisticRegression(C=C, max_iter=5000, class_weight="balanced")
        curve[C] = float(-cross_val_score(m, Xf, yf, cv=cv, scoring="neg_log_loss").mean())
    C = min(curve, key=curve.get)
    model = LogisticRegression(C=C, max_iter=5000, class_weight="balanced").fit(Xf, yf)

    pv = model.predict_proba(Xv)[:, 1]
    best = (-1, 0.5)
    for tau in np.round(np.arange(0.05, 0.96, 0.01), 2):
        yhat = (pv >= tau).astype(int)
        tp = int(((yhat == 1) & (yv == 1)).sum()); fp = int(((yhat == 1) & (yv == 0)).sum())
        fn = int(((yhat == 0) & (yv == 1)).sum())
        f1 = 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else 0
        if f1 >= best[0]:
            best = (f1, float(tau))
    tau = best[1]

    # feature redundancy: pairwise Pearson correlations on the fit split
    std = Xf.std(axis=0)
    keep = std > 0
    corr = np.corrcoef(Xf[:, keep].T)
    names_k = [n for n, k in zip(FEATURE_NAMES, keep) if k]
    pairs = []
    for i in range(len(names_k)):
        for j in range(i + 1, len(names_k)):
            pairs.append((names_k[i], names_k[j], float(corr[i, j])))
    pairs.sort(key=lambda x: -abs(x[2]))

    weights = {
        "intercept": float(model.intercept_[0]),
        "coef": {n: float(c) for n, c in zip(FEATURE_NAMES, model.coef_[0])},
        "threshold": tau,
        "C": C,
        "trained_on": "eval/data/processed/synthetic_fit.jsonl",
        "n_fit": int(len(yf)), "n_val": int(len(yv)),
        "created": datetime.now().isoformat(timespec="seconds"),
        "sklearn": sklearn.__version__,
        "feature_groups": FEATURE_GROUPS,
    }
    (ROOT / "honey_core" / "detector_weights.json").write_text(json.dumps(weights, indent=2), encoding="utf-8")
    report = {"cv_logloss": {str(k): v for k, v in curve.items()}, "C": C, "threshold": tau,
              "val_f1_at_threshold": best[0], "zero_variance_features": [n for n, k in zip(FEATURE_NAMES, keep) if not k],
              "top_correlated_pairs": pairs[:25],
              "n_pairs_abs_r_gt_0_7": sum(1 for p in pairs if abs(p[2]) > 0.7)}
    (RESULTS / "detector_training.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"C={C} tau={tau} valF1={best[0]:.3f}  fit n={len(yf)} val n={len(yv)}")
    for n, c in sorted(weights["coef"].items(), key=lambda kv: -abs(kv[1]))[:15]:
        print(f"  {n:28s} {c:+.3f}")


if __name__ == "__main__":
    main()
