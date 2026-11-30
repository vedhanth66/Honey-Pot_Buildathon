"""Collect every number needed by the manuscript and the standalone figure
script into revision/overleaf/figure_data.json, and run the final-protocol
ablation (base-learner and feature-layer removal, each refitted).
No API calls."""
from __future__ import annotations

import json
import logging
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_curve, precision_recall_curve, roc_auc_score
from sklearn.model_selection import StratifiedKFold

logging.disable(logging.WARNING)

from eval.common import PROC, RESULTS, LOGS, ROOT, read_jsonl
from eval.analyze import load, valid
from eval.stats import binary_report, wilson, mean_ci
from eval.baselines import TfidfLR, best_threshold
from eval.v3_detector import E5Embedder, feats
from honey_core.features import FEATURE_NAMES, FEATURE_GROUPS

OUT = ROOT / "revision" / "overleaf"
OUT.mkdir(parents=True, exist_ok=True)


def r4(x):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), 4)


def rep(set_name, s):
    rs = valid(load(set_name, s) or [])
    if not rs:
        return None
    b = binary_report([r["y"] for r in rs], [r["yhat"] for r in rs])
    return {k: [r4(v) for v in b[k]] if isinstance(b[k], tuple) else b[k] for k in b}


def curve(set_name, s, n=160):
    rs = valid(load(set_name, s) or [])
    y = np.array([r["y"] for r in rs]); p = np.array([r["score"] for r in rs])
    fpr, tpr, _ = roc_curve(y, p)
    grid = np.unique(np.concatenate([np.logspace(-4, 0, n), [0.0]]))
    t = np.interp(grid, fpr, tpr)
    pr, rc, _ = precision_recall_curve(y, p)
    rg = np.linspace(0, 1, n)
    order = np.argsort(rc)
    pi = np.interp(rg, rc[order], pr[order])
    # reliability (10 bins)
    bins = np.linspace(0, 1, 11); rel = []
    for i in range(10):
        m = (p >= bins[i]) & ((p < bins[i + 1]) if i < 9 else (p <= 1))
        if m.sum() >= 5:
            rel.append([r4(p[m].mean()), r4(y[m].mean()), int(m.sum())])
    return {"fpr": [r4(v) for v in grid], "tpr": [r4(v) for v in t], "recall": [r4(v) for v in rg],
            "precision": [r4(v) for v in pi], "auc": r4(roc_auc_score(y, p)), "reliability": rel}


def ablation():
    train = read_jsonl(PROC / "synthetic_fit.jsonl") + read_jsonl(PROC / "ext_train_fit.jsonl")
    val = read_jsonl(PROC / "synthetic_val.jsonl") + read_jsonl(PROC / "ext_train_val.jsonl")
    tests = {"SYN-TEST": read_jsonl(PROC / "synthetic_test.jsonl"), "EXT-TEST": read_jsonl(PROC / "ext_test.jsonl"),
             "ATTACK-D": [r for r in read_jsonl(PROC / "dampening_attack.jsonl") if r["attack"] == "D_all"]}
    info = json.loads((RESULTS / "v3_model_info.json").read_text())
    emb = E5Embedder()
    T = [r["text"] for r in train]; V = [r["text"] for r in val]
    y = np.array([r["label"] for r in train]); yv = np.array([r["label"] for r in val])
    Xf, _ = feats(T); Xfv, cev = feats(V); Xe = emb.encode(T); Xev = emb.encode(V)
    tdat = {}
    for k, rows in tests.items():
        tx = [r["text"] for r in rows]
        a, c = feats(tx)
        tdat[k] = (tx, a, c, emb.encode(tx), np.array([r["label"] for r in rows]))
    cv = list(StratifiedKFold(5, shuffle=True, random_state=0).split(T, y))

    def lr(C):
        return LogisticRegression(C=C, max_iter=5000, class_weight="balanced")

    def base_feat(cols):
        oof = np.zeros(len(y))
        for tr, te in cv:
            oof[te] = lr(info["C_feat"]).fit(Xf[tr][:, cols], y[tr]).predict_proba(Xf[te][:, cols])[:, 1]
        m = lr(info["C_feat"]).fit(Xf[:, cols], y)
        return oof, m

    oof_t = np.zeros(len(y))
    for tr, te in cv:
        b = TfidfLR(); b.m = LogisticRegression(C=3.0, max_iter=5000, class_weight="balanced").fit(
            b._X([T[i] for i in tr], fit=True), y[tr]); oof_t[te] = b.score([T[i] for i in te])
    btf = TfidfLR(); btf.m = LogisticRegression(C=3.0, max_iter=5000, class_weight="balanced").fit(btf._X(T, fit=True), y)
    oof_e = np.zeros(len(y))
    for tr, te in cv:
        oof_e[te] = lr(info["C_emb"]).fit(Xe[tr], y[tr]).predict_proba(Xe[te])[:, 1]
    be = lr(info["C_emb"]).fit(Xe, y)
    all_cols = list(range(len(FEATURE_NAMES)))
    oof_f, bf = base_feat(all_cols)

    def lg(P):
        P = np.clip(P, 1e-4, 1 - 1e-4); return np.log(P / (1 - P))

    def evaluate(name, parts, guard=True):
        """parts: list of (oof, scorer(set)->probs)."""
        O = np.c_[tuple(p[0] for p in parts)]
        meta = LogisticRegression(C=1.0, max_iter=2000).fit(lg(O), y)
        vp = meta.predict_proba(lg(np.c_[tuple(p[1]("VAL") for p in parts)]))[:, 1]
        has_f = any(p[2] for p in parts)
        if guard and has_f:
            fidx = [i for i, p in enumerate(parts) if p[2]][0]
            vb = parts[fidx][1]("VAL"); vp = np.where(cev, np.maximum(vp, 0.5 + 0.5 * vb), vp)
        tau = best_threshold(vp, yv)
        res = {}
        for k in tdat:
            P = np.c_[tuple(p[1](k) for p in parts)]
            pp = meta.predict_proba(lg(P))[:, 1]
            if guard and has_f:
                pp = np.where(tdat[k][2], np.maximum(pp, 0.5 + 0.5 * parts[fidx][1](k)), pp)
            yh = (pp >= tau).astype(int); yt = tdat[k][4]
            b = binary_report(list(yt), list(yh), boot=False)
            res[k] = {"f1": r4(b["f1"][0]), "tpr": r4(b["tpr"][0]), "fpr": r4(b["fpr"][0]) if b["n_neg"] else None}
        return name, res

    def fscorer(model, cols):
        def f(k):
            X = Xfv if k == "VAL" else tdat[k][1]
            return model.predict_proba(X[:, cols])[:, 1]
        return f

    def tscorer(k):
        return np.array(btf.score(V if k == "VAL" else tdat[k][0]))

    def escorer(k):
        return be.predict_proba(Xev if k == "VAL" else tdat[k][3])[:, 1]

    F = (oof_f, fscorer(bf, all_cols), True); TT = (oof_t, tscorer, False); E = (oof_e, escorer, False)
    rows = [evaluate("Full stack (features + TF-IDF + e5)", [F, TT, E]),
            evaluate("  without feature learner", [TT, E]),
            evaluate("  without TF-IDF learner", [F, E]),
            evaluate("  without e5 learner", [F, TT]),
            evaluate("  without anti-dampening guard", [F, TT, E], guard=False)]
    for g, names in FEATURE_GROUPS.items():
        cols = [i for i, n in enumerate(FEATURE_NAMES) if n not in names]
        oo, m = base_feat(cols)
        rows.append(evaluate(f"  features without {g}", [(oo, fscorer(m, cols), True), TT, E]))
    return [{"variant": n, **r} for n, r in rows]


def main():
    D = {}
    acc = json.loads((RESULTS / "dataset_accounting.json").read_text())
    D["datasets"] = {"fit": acc["fit"], "val": acc["val"], "test": acc["test"], "external_split": acc["external_split"]}
    D["label_audit"] = json.loads((RESULTS / "label_audit.json").read_text())
    systems = ["AHS-v3", "AHS-v3-noguard", "B-mDistilBERT-ft", "v3-B3-e5", "v3-B2-tfidf", "v3-B1-features", "B-LEG", "B-KW"]
    D["detection"] = {s_: {s: rep(s_, s) for s in systems} for s_ in ("SYN-TEST", "EXT-TEST")}
    D["curves"] = {s_: {s: curve(s_, s) for s in ["AHS-v3", "B-mDistilBERT-ft", "v3-B3-e5", "v3-B2-tfidf", "v3-B1-features", "B-LEG"]}
                   for s_ in ("SYN-TEST", "EXT-TEST")}
    # per category (AHS-v3 and mDistilBERT), with Wilson CIs
    pc = []
    a = valid(load("SYN-TEST", "AHS-v3")); b = {r["id"]: r for r in valid(load("SYN-TEST", "B-mDistilBERT-ft"))}
    for cat in sorted({r["category"] for r in a}):
        sub = [r for r in a if r["category"] == cat]
        lab = sub[0]["y"]
        k = sum(r["yhat"] for r in sub); kb = sum(b[r["id"]]["yhat"] for r in sub)
        pc.append({"category": cat, "label": lab, "unseen": bool(sub[0].get("unseen_category")), "n": len(sub),
                   "ahs": [r4(v) for v in wilson(k, len(sub))], "bert": [r4(v) for v in wilson(kb, len(sub))]})
    D["per_category"] = pc
    # obfuscation
    ob = {}
    for s in ["AHS-v3", "B-mDistilBERT-ft", "v3-B2-tfidf", "v3-B3-e5", "B-LEG"]:
        rs = valid(load("OBF", s)); ob[s] = {}
        for p in ["none", "homograph", "leet", "spaced", "fragment", "zero_width", "reversed", "combined"]:
            sub = [r for r in rs if r.get("perturbation") == p]
            y1 = [r for r in sub if r["y"] == 1]; y0 = [r for r in sub if r["y"] == 0]
            ob[s][p] = {"tpr": [r4(v) for v in wilson(sum(r["yhat"] for r in y1), len(y1))],
                        "fpr": [r4(v) for v in wilson(sum(r["yhat"] for r in y0), len(y0))], "n1": len(y1), "n0": len(y0)}
    D["obfuscation"] = ob
    at = {}
    for s in ["AHS-v3", "AHS-v3-noguard", "B-mDistilBERT-ft", "v3-B2-tfidf", "v3-B3-e5", "B-LEG"]:
        rs = valid(load("ATTACK", s)); at[s] = {}
        for x in ["none", "A_antifraud", "B_helpline", "C_trusted_url", "D_all"]:
            sub = [r for r in rs if r.get("attack") == x]
            at[s][x] = [r4(v) for v in wilson(sum(r["yhat"] for r in sub), len(sub))]
    D["attack"] = at
    ml = {}
    for s in ["AHS-v3", "AHS-v3-route", "B-mDistilBERT-ft", "v3-B3-e5", "v3-B2-tfidf", "B-LEG"]:
        rs = valid(load("MULTI", s)); ml[s] = {}
        for l in ["en", "hi", "ta", "te", "kn", "hi-Latn"]:
            sub = [r for r in rs if r.get("language") == l]
            bb = binary_report([r["y"] for r in sub], [r["yhat"] for r in sub])
            ml[s][l] = {"f1": [r4(v) for v in bb["f1"]], "tpr": r4(bb["tpr"][0]), "fpr": r4(bb["fpr"][0]), "n": len(sub)}
    D["multilingual"] = ml
    D["v3_info"] = {k: v for k, v in json.loads((RESULTS / "v3_model_info.json").read_text()).items()
                    if k in ("meta_coef", "meta_intercept", "tau", "base_tau", "C_feat", "C_emb", "n_train", "n_val", "b1_coef")}
    D["feature_groups"] = FEATURE_GROUPS
    D["timing"] = {"v3": json.loads((RESULTS / "v3_timing.json").read_text()),
                   "v3_train": json.loads((RESULTS / "v3_train_time.json").read_text()),
                   "bert": json.loads((RESULTS / "transformer_baseline.json").read_text())}
    D["extraction_bench"] = json.loads((RESULTS / "extraction_bench.json").read_text())
    D["alobs_summary"] = json.loads((RESULTS / "alobs_summary.json").read_text())
    conv = []
    for cond in ("AHS", "RULE", "LEGIT"):
        for s in read_jsonl(LOGS / "alobs" / f"{cond}.jsonl"):
            conv.append({"cond": cond, "cat": s["category"], "att": s["attacker"].split("/")[-1], "seed": s["seed"],
                         "turns": s["n_turns"], "end": s["ended_by"], "flag": s["flagged"],
                         "first_flag": s["first_flag_turn"], "revealed": sum((s.get("revealed") or {}).values()),
                         "hl": (s.get("attacker_judgement") or {}).get("human_likelihood"),
                         "conf": [t.get("conf") for t in s["turns"]],
                         "intel_turns": [len([v for vv in (t.get("new_intel") or {}).values() for v in vv]) for t in s["turns"]]})
    D["alobs_conversations"] = conv
    D["judge"] = json.loads((RESULTS / "judge_summary.json").read_text())
    D["injection"] = json.loads((RESULTS / "injection_eval.json").read_text())
    D["regression"] = {k: v["passed"] for k, v in json.loads((RESULTS / "regression.json").read_text())["systems"].items()}
    D["ablation"] = ablation()
    (OUT / "figure_data.json").write_text(json.dumps(D, indent=0, default=str), encoding="utf-8")
    print("ablation:")
    for r in D["ablation"]:
        print(f"  {r['variant']:45s} SYN F1={r['SYN-TEST']['f1']} EXT F1={r['EXT-TEST']['f1']} ATT TPR={r['ATTACK-D']['tpr']}")
    print("bytes", (OUT / "figure_data.json").stat().st_size)


if __name__ == "__main__":
    main()
