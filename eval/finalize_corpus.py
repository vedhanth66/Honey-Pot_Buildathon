"""De-duplicate the synthetic corpus and create the validation split.

  * exact duplicates (normalised text) removed within each split
  * near-duplicates within a split (token Jaccard >= 0.85) removed
  * any TEST message with Jaccard >= 0.6 to ANY TRAIN message is removed
    (leakage guard; threshold deliberately strict)
  * TRAIN is divided into fit (80 %) and validation (20 %), stratified by
    (label, category); the validation part is used only for choosing
    regularisation strength and the decision threshold.
Outputs: synthetic_fit.jsonl, synthetic_val.jsonl, synthetic_test.jsonl and
dataset_accounting.json (counts reported in the paper's dataset table).
"""
from __future__ import annotations

import collections
import json
import random

from eval.common import PROC, RESULTS, read_jsonl, write_jsonl, norm_text, tokens, jaccard


def dedup(rows, thr):
    out, toks = [], []
    seen = set()
    for r in rows:
        k = norm_text(r["text"])
        if k in seen:
            continue
        t = tokens(r["text"])
        if any(jaccard(t, u) >= thr for u in toks):
            continue
        seen.add(k)
        toks.append(t)
        out.append(r)
    return out


def main():
    acc = {}
    train = read_jsonl(PROC / "synthetic_train_raw.jsonl")
    test = read_jsonl(PROC / "synthetic_test_raw.jsonl")
    acc["generated"] = {"train": len(train), "test": len(test)}
    train = dedup(train, 0.85)
    test = dedup(test, 0.85)
    acc["after_within_split_dedup"] = {"train": len(train), "test": len(test)}
    train_toks = [tokens(r["text"]) for r in train]
    kept = []
    leak = 0
    for r in test:
        t = tokens(r["text"])
        if any(jaccard(t, u) >= 0.6 for u in train_toks):
            leak += 1
            continue
        kept.append(r)
    test = kept
    acc["test_removed_for_train_similarity"] = leak

    rnd = random.Random(11)
    groups = collections.defaultdict(list)
    for r in train:
        groups[(r["label"], r["category"])].append(r)
    fit, val = [], []
    for g, rs in sorted(groups.items()):
        rnd.shuffle(rs)
        nv = max(1, round(0.2 * len(rs)))
        val += [dict(r, split="val") for r in rs[:nv]]
        fit += [dict(r, split="fit") for r in rs[nv:]]
    write_jsonl(PROC / "synthetic_fit.jsonl", fit)
    write_jsonl(PROC / "synthetic_val.jsonl", val)
    write_jsonl(PROC / "synthetic_test.jsonl", test)

    def summ(rs):
        return {
            "n": len(rs),
            "scam": sum(r["label"] == 1 for r in rs),
            "legit": sum(r["label"] == 0 for r in rs),
            "by_generator": dict(collections.Counter(r["generator"] for r in rs)),
            "by_language": dict(collections.Counter(r["language"] for r in rs)),
            "by_category": dict(collections.Counter(r["category"] for r in rs)),
            "unseen_category_scams": sum(1 for r in rs if r.get("unseen_category")),
        }
    acc["fit"], acc["val"], acc["test"] = summ(fit), summ(val), summ(test)
    (RESULTS / "dataset_accounting.json").write_text(json.dumps(acc, indent=2), encoding="utf-8")
    print(json.dumps({k: (v if not isinstance(v, dict) or "n" not in v else {kk: v[kk] for kk in ("n", "scam", "legit")})
                      for k, v in acc.items()}, indent=1))


if __name__ == "__main__":
    main()
