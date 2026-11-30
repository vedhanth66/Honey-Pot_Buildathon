"""Score an additional evaluation set with the saved (frozen) AHS-v3 artefacts
and the non-trainable baselines. Usage: python -m eval.v3_score_set MULTI multilingual"""
from __future__ import annotations

import sys
import logging

import joblib
import numpy as np

logging.disable(logging.WARNING)

from eval.common import PROC, read_jsonl
from eval.baselines import keyword_baseline
from eval.v3_detector import E5Embedder, feats, dump, legacy_scores, MODEL_DIR, StackedDetector


def main(set_name, fname):
    a = joblib.load(MODEL_DIR / "stack.joblib")
    st = StackedDetector()
    st.b1, st.b2, st.b3, st.meta, st.tau = a["b1"], a["b2"], a["b3"], a["meta"], a["tau"]
    rows = read_jsonl(PROC / f"{fname}.jsonl")
    texts = [r["text"] for r in rows]
    emb = E5Embedder()
    Xf, ce = feats(texts)
    Xe = emb.encode(texts)
    emb.save()
    B = st.base_proba(texts, Xf, Xe)
    dump(set_name, "AHS-v3", rows, st.proba(texts, Xf, Xe, ce), st.tau, [{"guard": bool(c)} for c in ce])
    dump(set_name, "AHS-v3-noguard", rows, st.proba(texts, feats(texts, guard=False)[0], Xe, ce, guard=False), st.tau)
    for i, n in enumerate(["v3-B1-features", "v3-B2-tfidf", "v3-B3-e5"]):
        dump(set_name, n, rows, B[:, i], a["base_tau"][i])
    dump(set_name, "B-LEG", rows, legacy_scores(texts), 0.40)
    dump(set_name, "B-KW", rows, keyword_baseline(texts), 0.5)
    print(set_name, len(rows))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])


INDIC = __import__("re").compile(r"[\u0900-\u097F\u0B80-\u0BFF\u0C00-\u0C7F\u0C80-\u0CFF]")


def script_route(set_name):
    """POST-HOC (decided after the MULTI results): native Indic-script input is
    scored by the multilingual e5 component alone (its own validation
    threshold); Latin-script input by the full stack."""
    from eval.common import RESULTS
    from eval.analyze import load
    import json
    a = joblib.load(MODEL_DIR / "stack.joblib")
    stack = {r["id"]: r for r in load(set_name, "AHS-v3")}
    e5 = {r["id"]: r for r in load(set_name, "v3-B3-e5")}
    rows = read_jsonl(PROC / "multilingual.jsonl") if set_name == "MULTI" else None
    out = []
    for r in rows:
        src = e5 if INDIC.search(r["text"]) else stack
        p = src[r["id"]]
        out.append(dict(p, routed="e5" if src is e5 else "stack"))
    from eval.common import write_jsonl
    write_jsonl(RESULTS / "preds" / f"{set_name}__AHS-v3-route.jsonl", out)
    print("routed", sum(o["routed"] == "e5" for o in out), "of", len(out))
