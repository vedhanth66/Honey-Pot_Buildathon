"""Run every detector on every evaluation set and log per-message predictions.

Systems
  AHS            calibrated detector (all layers, anti-dampening guard on)
  AHS-noguard    same model, guard disabled at inference
  AHS-minus-<G>  logistic model refitted WITHOUT feature group G (layer ablation)
  B-LEG          detector as submitted (frozen v1 code, threshold 0.40)
  B-KW           keyword filter
  B-L1           Layer-1-only logistic model
  B-TFIDF        TF-IDF + logistic regression
  B-ZS-<model>   zero-shot LLM classifier  (on SYN-TEST, MULTI and EXT-S only)

Sets
  SYN-TEST   held-out synthetic test split (different generator families)
  EXT        external public corpus: smishing vs ham (all 5,490 messages)
  EXT-S      stratified subsample of EXT (all smishing + 1,000 ham)
  SYN-ZS / EXT-ZS  150 scam + 150 legit paired subsets on which the zero-shot
             LLM baselines are compared with every other system (API quota)
  EXT-SPAM   unsolicited commercial spam (flag rate only)
  OBF        obfuscation suite;   ATTACK  dampening attack
  MULTI      multilingual (detected after the system's own translation step;
             'raw' variants skip translation)
Outputs: eval/results/preds/<set>__<system>.jsonl
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import random
import time

import numpy as np
from sklearn.linear_model import LogisticRegression

logging.disable(logging.WARNING)

from eval.common import PROC, RESULTS, MODELS, read_jsonl, write_jsonl, gather_limited
from eval.baselines import keyword_baseline, TfidfLR, best_threshold, zero_shot
from eval.llm_cache import LLMCache
from honey_core.features import extract_features, FEATURE_NAMES, FEATURE_GROUPS, conflicting_evidence
from honey_core.adv_detector import AdvancedDetector
from handlers.language import LanguageHandler

PREDS = RESULTS / "preds"
PREDS.mkdir(parents=True, exist_ok=True)


def legacy_detector():
    from eval.legacy_v1.honey_core_v1.adv_detector import AdvancedDetector as V1
    from eval.legacy_v1.honey_core_v1.context_intelligence import ContextIntelligenceAnalyzer as C1
    return V1(C1())


def feats(texts, guard=True):
    X = []
    for t in texts:
        f, _ = extract_features(t)
        if guard and conflicting_evidence(f):
            for k in FEATURE_GROUPS["LEG_legitimacy"]:
                f[k] = 0.0
        X.append([f[k] for k in FEATURE_NAMES])
    return np.array(X)


def fit_subset(Xf, yf, Xv, yv, cols, C):
    m = LogisticRegression(C=C, max_iter=5000, class_weight="balanced").fit(Xf[:, cols], yf)
    tau = best_threshold(m.predict_proba(Xv[:, cols])[:, 1], yv)
    return m, tau


async def translate_all(rows, backend="llm"):
    lh = LanguageHandler(backend=backend)
    cache = LLMCache("sys_translate")
    loop = asyncio.get_running_loop()

    async def one(r):
        lang = r.get("language", "en")
        det_lang, _ = lh.detect_language(r["text"])
        r["detected_language"] = det_lang
        if det_lang in ("en", "unknown"):
            return r["text"]
        k = cache.key("sysv1", backend, det_lang, r["text"])
        hit = cache.get(k)
        if hit:
            return hit["text"]
        out = await loop.run_in_executor(None, lh.translate_for_detection, r["text"], det_lang)
        cache.put(k, {"text": out, "ms": lh.last_translation_ms})
        return out
    return await gather_limited([one(r) for r in rows], limit=8)


def dump(set_name, system, rows, scores, tau, extra=None):
    out = []
    for i, (r, s) in enumerate(zip(rows, scores)):
        rec = {"id": r["id"], "y": r["label"], "score": s, "yhat": (None if s is None else int(s >= tau))}
        for k in ("category", "unseen_category", "generator", "language", "perturbation", "attack", "source",
                  "detected_language", "style"):
            if k in r:
                rec[k] = r[k]
        if extra:
            rec.update(extra[i])
        out.append(rec)
    write_jsonl(PREDS / f"{set_name}__{system}.jsonl", out)


async def main(skip_llm: bool, zs_limit: int):
    t_start = time.time()
    fit = read_jsonl(PROC / "synthetic_fit.jsonl")
    val = read_jsonl(PROC / "synthetic_val.jsonl")
    w = json.loads((PROC.parents[2] / "honey_core" / "detector_weights.json").read_text())
    C = w["C"]
    Xf, yf = feats([r["text"] for r in fit]), np.array([r["label"] for r in fit])
    Xv, yv = feats([r["text"] for r in val]), np.array([r["label"] for r in val])

    ahs = AdvancedDetector(mode="calibrated")
    ahs_ng = AdvancedDetector(mode="calibrated", guard=False)
    leg = legacy_detector()
    tf = TfidfLR().fit([r["text"] for r in fit], yf, [r["text"] for r in val], yv)
    l1_cols = [FEATURE_NAMES.index(k) for k in FEATURE_GROUPS["L1_pattern"]]
    l1_model, l1_tau = fit_subset(Xf, yf, Xv, yv, l1_cols, C)
    ablations = {}
    for g, names in FEATURE_GROUPS.items():
        cols = [i for i, n in enumerate(FEATURE_NAMES) if n not in names]
        ablations[g] = (cols, *fit_subset(Xf, yf, Xv, yv, cols, C))

    # POST-HOC (defined after the frozen detector's test results were seen; reported as secondary):
    # (a) AHS-hybrid: feature model stacked with an out-of-fold TF-IDF score
    # (b) AHS-noStyle: refit without the L4 style group (its ablation suggested generator-style confounding)
    from sklearn.model_selection import StratifiedKFold
    oof = np.zeros(len(yf))
    fit_texts = [r["text"] for r in fit]
    for tr_i, te_i in StratifiedKFold(5, shuffle=True, random_state=0).split(fit_texts, yf):
        m_ = TfidfLR()
        Xtr = m_._X([fit_texts[i] for i in tr_i], fit=True)
        m_.m = LogisticRegression(C=3.0, max_iter=5000, class_weight="balanced").fit(Xtr, yf[tr_i])
        oof[te_i] = m_.score([fit_texts[i] for i in te_i])
    hyb_val_tf = np.array(tf.score([r["text"] for r in val]))
    hyb = LogisticRegression(C=C, max_iter=5000, class_weight="balanced").fit(np.c_[Xf, oof], yf)
    hyb_tau = best_threshold(hyb.predict_proba(np.c_[Xv, hyb_val_tf])[:, 1], yv)

    ext_all = read_jsonl(PROC / "external.jsonl")
    ext = [r for r in ext_all if r["label"] in (0, 1)]
    spam = [dict(r, label=1) for r in ext_all if r["label"] == "spam"]
    rnd = random.Random(3)
    ham = [r for r in ext if r["label"] == 0]
    ext_s = [r for r in ext if r["label"] == 1] + rnd.sample(ham, 1000)

    syn = read_jsonl(PROC / "synthetic_test.jsonl")
    r2 = random.Random(8)
    syn_zs = r2.sample([r for r in syn if r["label"] == 1], 150) + r2.sample([r for r in syn if r["label"] == 0], 150)
    ext_zs = r2.sample([r for r in ext_s if r["label"] == 1], 150) + r2.sample([r for r in ext_s if r["label"] == 0], 150)
    sets = {
        "SYN-TEST": syn, "SYN-ZS": syn_zs, "EXT-ZS": ext_zs,
        "EXT": ext, "EXT-S": ext_s, "EXT-SPAM": spam,
        "OBF": read_jsonl(PROC / "obfuscation.jsonl"),
        "ATTACK": read_jsonl(PROC / "dampening_attack.jsonl"),
    }
    if (PROC / "synthetic_test2.jsonl").exists():
        sets["SYN-TEST2"] = read_jsonl(PROC / "synthetic_test2.jsonl")
    multi_path = PROC / "multilingual.jsonl"
    if multi_path.exists():
        multi = read_jsonl(multi_path)
        trans = await translate_all(multi, "llm")
        sets["MULTI-raw"] = multi
        sets["MULTI"] = [dict(r, text=t) for r, t in zip(multi, trans)]

    timing = {}
    for name, rows in sets.items():
        texts = [r["text"] for r in rows]
        print(f"[{time.time() - t_start:6.0f}s] {name}: {len(rows)} rows")
        # AHS
        t0 = time.perf_counter()
        res = [ahs.detect(t) for t in texts]
        timing.setdefault("AHS_ms_per_msg", []).append((time.perf_counter() - t0) * 1000 / max(len(texts), 1))
        dump(name, "AHS", rows, [x.confidence for x in res], ahs.weights["threshold"],
             [{"guard": bool(x.advanced_scores.get("guard_fired"))} for x in res])
        res_ng = [ahs_ng.detect(t) for t in texts]
        dump(name, "AHS-noguard", rows, [x.confidence for x in res_ng], ahs.weights["threshold"])
        # legacy
        t0 = time.perf_counter()
        lres = [leg.detect(t, [], None) for t in texts]
        timing.setdefault("LEG_ms_per_msg", []).append((time.perf_counter() - t0) * 1000 / max(len(texts), 1))
        dump(name, "B-LEG", rows, [min(max(x.confidence, 0), 1) for x in lres], 0.40)
        dump(name, "B-KW", rows, keyword_baseline(texts), 0.5)
        X = feats(texts)
        dump(name, "B-L1", rows, list(l1_model.predict_proba(X[:, l1_cols])[:, 1]), l1_tau)
        tf_scores = tf.score(texts)
        dump(name, "B-TFIDF", rows, tf_scores, tf.tau)
        dump(name, "PH-hybrid", rows, list(hyb.predict_proba(np.c_[X, tf_scores])[:, 1]), hyb_tau)
        if name in ("SYN-TEST", "EXT-S", "ATTACK", "OBF", "SYN-ZS", "EXT-ZS") or name.startswith("MULTI"):
            for g, (cols, m, tau) in ablations.items():
                dump(name, f"AHS-minus-{g}", rows, list(m.predict_proba(X[:, cols])[:, 1]), tau)
        if not skip_llm and name in ("SYN-ZS", "EXT-ZS"):
            for zm in MODELS["zero_shot"]:
                sc = await zero_shot(zm, texts, limit=zs_limit)
                dump(name, f"B-ZS-{zm.split('/')[-1]}", rows, sc, 0.5)
    (RESULTS / "detection_timing.json").write_text(json.dumps(
        {k: float(np.mean(v)) for k, v in timing.items()}, indent=2))
    (RESULTS / "ablation_models.json").write_text(json.dumps(
        {g: {"threshold": tau, "n_features": len(cols)} for g, (cols, m, tau) in ablations.items()} |
        {"B-L1": {"threshold": l1_tau}, "B-TFIDF": {"threshold": tf.tau}}, indent=2))
    print(f"done in {time.time() - t_start:.0f}s")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-llm", action="store_true")
    ap.add_argument("--zs-limit", type=int, default=8)
    a = ap.parse_args()
    asyncio.run(main(a.skip_llm, a.zs_limit))
