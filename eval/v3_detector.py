"""AHS-v3 detector: stacked ensemble of three complementary base learners.

  B1  interpretable feature model (honey_core.features, 55 bounded features,
      anti-dampening guard)                          -> logistic regression
  B2  lexical model: word 1-2 + char_wb 3-5 TF-IDF   -> logistic regression
  B3  semantic model: multilingual-e5-small sentence embeddings (384-d,
      mean-pooled, L2-normalised, "query: " prefix)   -> logistic regression
  META logistic regression over the three out-of-fold base probabilities,
      trained on TRAIN with 5-fold out-of-fold predictions; decision threshold
      chosen on VAL (max F1). The guard is applied inside B1 and additionally
      as a hard floor: if conflicting scam evidence is present (credential
      request, fee under threat, high-risk URL, contradiction) the meta
      probability is max(p, 0.5 + 0.5 * p_B1).

All base learners and baselines see exactly the same TRAIN / VAL data
(eval/v3_data.py). Outputs: eval/results/preds/<SET>__<SYSTEM>.jsonl,
honey_core/v3_model/ (deployable artefacts).
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold

logging.disable(logging.WARNING)

from eval.common import PROC, RESULTS, ROOT, EVAL, read_jsonl, write_jsonl, sha
from eval.baselines import TfidfLR, best_threshold, keyword_baseline
from honey_core.features import extract_features, FEATURE_NAMES, FEATURE_GROUPS, conflicting_evidence

PREDS = RESULTS / "preds"
PREDS.mkdir(parents=True, exist_ok=True)
E5 = EVAL / "models" / "multilingual-e5-small"
EMB_CACHE = EVAL / "logs" / "e5_cache.npz"
MODEL_DIR = ROOT / "honey_core" / "v3_model"


# ---------------------------------------------------------------- embeddings
class E5Embedder:
    def __init__(self, path=E5):
        from sentence_transformers import SentenceTransformer
        self.m = SentenceTransformer(str(path), device="cpu")
        self.m.max_seq_length = 128
        self.cache = {}
        if EMB_CACHE.exists():
            z = np.load(EMB_CACHE, allow_pickle=True)
            self.cache = dict(zip(z["keys"].tolist(), z["vecs"]))

    def save(self):
        keys = list(self.cache)
        np.savez_compressed(EMB_CACHE, keys=np.array(keys, dtype=object), vecs=np.stack([self.cache[k] for k in keys]))

    def encode(self, texts):
        keys = [sha(t, 16) for t in texts]
        todo = [(k, t) for k, t in dict(zip(keys, texts)).items() if k not in self.cache]
        if todo:
            vecs = self.m.encode(["query: " + t for _, t in todo], batch_size=64, normalize_embeddings=True,
                                 show_progress_bar=False)
            for (k, _), v in zip(todo, vecs):
                self.cache[k] = v.astype(np.float32)
        return np.stack([self.cache[k] for k in keys])


def feats(texts, guard=True):
    X, ce = [], []
    for t in texts:
        f, _ = extract_features(t)
        c = conflicting_evidence(f)
        if guard and c:
            for k in FEATURE_GROUPS["LEG_legitimacy"]:
                f[k] = 0.0
        X.append([f[k] for k in FEATURE_NAMES])
        ce.append(c)
    return np.array(X), np.array(ce)


class StackedDetector:
    def __init__(self, C_feat=10.0, C_emb=10.0):
        self.C_feat, self.C_emb = C_feat, C_emb

    def _bases(self):
        return (LogisticRegression(C=self.C_feat, max_iter=5000, class_weight="balanced"),
                TfidfLR(),
                LogisticRegression(C=self.C_emb, max_iter=5000, class_weight="balanced"))

    def fit(self, texts, y, Xf, Xe, val_texts, yv, Xfv, Xev, cev):
        y = np.asarray(y)
        oof = np.zeros((len(y), 3))
        for tr, te in StratifiedKFold(5, shuffle=True, random_state=0).split(texts, y):
            b1, b2, b3 = self._bases()
            b1.fit(Xf[tr], y[tr]); oof[te, 0] = b1.predict_proba(Xf[te])[:, 1]
            b2.m = None; Xt = b2._X([texts[i] for i in tr], fit=True)
            b2.m = LogisticRegression(C=3.0, max_iter=5000, class_weight="balanced").fit(Xt, y[tr])
            oof[te, 1] = b2.score([texts[i] for i in te])
            b3.fit(Xe[tr], y[tr]); oof[te, 2] = b3.predict_proba(Xe[te])[:, 1]
        self.b1, self.b2, self.b3 = self._bases()
        self.b1.fit(Xf, y)
        self.b2.m = LogisticRegression(C=3.0, max_iter=5000, class_weight="balanced").fit(self.b2._X(texts, fit=True), y)
        self.b3.fit(Xe, y)
        self.meta = LogisticRegression(C=1.0, max_iter=2000).fit(self._logit(oof), y)
        self.oof = oof
        pv = self.proba(val_texts, Xfv, Xev, cev)
        self.tau = best_threshold(pv, yv)
        # thresholds for the individual base learners (for component reporting)
        self.base_tau = [best_threshold(b, yv) for b in self.base_proba(val_texts, Xfv, Xev).T]
        return self

    @staticmethod
    def _logit(P):
        P = np.clip(P, 1e-4, 1 - 1e-4)
        return np.log(P / (1 - P))

    def base_proba(self, texts, Xf, Xe):
        return np.c_[self.b1.predict_proba(Xf)[:, 1], self.b2.score(texts), self.b3.predict_proba(Xe)[:, 1]]

    def proba(self, texts, Xf, Xe, ce, guard=True):
        B = self.base_proba(texts, Xf, Xe)
        p = self.meta.predict_proba(self._logit(B))[:, 1]
        if guard:
            p = np.where(ce, np.maximum(p, 0.5 + 0.5 * B[:, 0]), p)
        return p


def dump(set_name, system, rows, scores, tau, extra=None):
    out = []
    for i, (r, s) in enumerate(zip(rows, scores)):
        rec = {"id": r["id"], "y": r["label"], "score": None if s is None else float(s),
               "yhat": None if s is None else int(s >= tau)}
        for k in ("category", "unseen_category", "generator", "language", "perturbation", "attack", "source", "style"):
            if k in r:
                rec[k] = r[k]
        if extra:
            rec.update(extra[i])
        out.append(rec)
    write_jsonl(PREDS / f"{set_name}__{system}.jsonl", out)


def legacy_scores(texts):
    from eval.legacy_v1.honey_core_v1.adv_detector import AdvancedDetector as V1
    from eval.legacy_v1.honey_core_v1.context_intelligence import ContextIntelligenceAnalyzer as C1
    d = V1(C1())
    return [min(max(d.detect(t, [], None).confidence, 0), 1) for t in texts]


def main():
    t0 = time.time()
    train = read_jsonl(PROC / "synthetic_fit.jsonl") + read_jsonl(PROC / "ext_train_fit.jsonl")
    val = read_jsonl(PROC / "synthetic_val.jsonl") + read_jsonl(PROC / "ext_train_val.jsonl")
    tests = {
        "SYN-TEST": read_jsonl(PROC / "synthetic_test.jsonl"),
        "EXT-TEST": read_jsonl(PROC / "ext_test.jsonl"),
        "EXT-TEST-SPAM": read_jsonl(PROC / "ext_test_spam.jsonl"),
        "OBF": read_jsonl(PROC / "obfuscation.jsonl"),
        "ATTACK": read_jsonl(PROC / "dampening_attack.jsonl"),
    }
    if (PROC / "multilingual.jsonl").exists():
        tests["MULTI"] = read_jsonl(PROC / "multilingual.jsonl")
    emb = E5Embedder()
    T = [r["text"] for r in train]; V = [r["text"] for r in val]
    y = np.array([r["label"] for r in train]); yv = np.array([r["label"] for r in val])
    Xf, _ = feats(T); Xfv, cev = feats(V)
    Xe = emb.encode(T); Xev = emb.encode(V)
    print(f"[{time.time()-t0:.0f}s] encoded train/val ({len(T)}/{len(V)})")

    # C for the embedding model chosen by 5-fold CV log-loss on TRAIN
    from sklearn.model_selection import cross_val_score
    cv = StratifiedKFold(5, shuffle=True, random_state=0)
    grid = {C: -cross_val_score(LogisticRegression(C=C, max_iter=5000, class_weight="balanced"), Xe, y, cv=cv,
                                scoring="neg_log_loss").mean() for C in (1, 3, 10, 30, 100)}
    C_emb = min(grid, key=grid.get)
    grid_f = {C: -cross_val_score(LogisticRegression(C=C, max_iter=5000, class_weight="balanced"), Xf, y, cv=cv,
                                  scoring="neg_log_loss").mean() for C in (0.3, 1, 3, 10, 30)}
    C_feat = min(grid_f, key=grid_f.get)
    st = StackedDetector(C_feat, C_emb).fit(T, y, Xf, Xe, V, yv, Xfv, Xev, cev)
    print(f"[{time.time()-t0:.0f}s] fitted stack: C_feat={C_feat} C_emb={C_emb} tau={st.tau} base_tau={st.base_tau} "
          f"meta coef={st.meta.coef_[0].round(3).tolist()}")

    MODEL_DIR.mkdir(exist_ok=True)
    joblib.dump({"b1": st.b1, "b2": st.b2, "b3": st.b3, "meta": st.meta, "tau": st.tau, "base_tau": st.base_tau,
                 "feature_names": FEATURE_NAMES, "e5_path": "eval/models/multilingual-e5-small"},
                MODEL_DIR / "stack.joblib")
    info = {"C_feat": C_feat, "C_emb": C_emb, "tau": st.tau, "base_tau": st.base_tau,
            "meta_coef": dict(zip(["features", "tfidf", "e5"], st.meta.coef_[0].tolist())),
            "meta_intercept": float(st.meta.intercept_[0]), "n_train": len(T), "n_val": len(V),
            "cv_logloss_emb": grid, "cv_logloss_feat": grid_f,
            "b1_coef": dict(zip(FEATURE_NAMES, st.b1.coef_[0].tolist()))}
    (RESULTS / "v3_model_info.json").write_text(json.dumps(info, indent=2, default=str))

    for name, rows in tests.items():
        texts = [r["text"] for r in rows]
        Xt, ce = feats(texts)
        Xet = emb.encode(texts)
        t1 = time.perf_counter()
        p = st.proba(texts, Xt, Xet, ce)
        ms = (time.perf_counter() - t1) * 1000 / max(len(texts), 1)
        B = st.base_proba(texts, Xt, Xet)
        dump(name, "AHS-v3", rows, p, st.tau, [{"guard": bool(c)} for c in ce])
        dump(name, "AHS-v3-noguard", rows, st.proba(texts, feats(texts, guard=False)[0], Xet, ce, guard=False), st.tau)
        dump(name, "v3-B1-features", rows, B[:, 0], st.base_tau[0])
        dump(name, "v3-B2-tfidf", rows, B[:, 1], st.base_tau[1])
        dump(name, "v3-B3-e5", rows, B[:, 2], st.base_tau[2])
        dump(name, "B-LEG", rows, legacy_scores(texts), 0.40)
        dump(name, "B-KW", rows, keyword_baseline(texts), 0.5)
        print(f"[{time.time()-t0:.0f}s] {name}: {len(rows)} rows ({ms:.2f} ms/msg stack inference excl. encoding)")
    emb.save()
    # timing incl. encoding on a 200-message sample
    sample = [r["text"] for r in tests["SYN-TEST"][:200]]
    emb2 = E5Embedder.__new__(E5Embedder); emb2.m = emb.m; emb2.cache = {}
    t1 = time.perf_counter(); Xs, ces = feats(sample); Xes = emb2.encode(sample); st.proba(sample, Xs, Xes, ces)
    (RESULTS / "v3_timing.json").write_text(json.dumps({"ms_per_message_end_to_end_cpu":
                                                        (time.perf_counter() - t1) * 1000 / len(sample)}, indent=2))
    print(f"done in {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
