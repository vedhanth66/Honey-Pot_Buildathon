"""Data protocol for the v3 detector study (fixed before any v3 result was seen).

External corpora (Mishra & Soni 2022 + UCI, de-duplicated) are split ONCE,
stratified, seed 2027: 60 % train (of which 20 % validation) / 40 % test.
Spam is not fraud and is kept out of training; the test-portion spam is used
only for an informational flag rate.

  TRAIN = synthetic_fit + ext_train_fit
  VAL   = synthetic_val + ext_train_val        (thresholds / stacking only)
  TEST  = synthetic_test (SYN-TEST) | ext_test (EXT-TEST) | multilingual |
          obfuscation | dampening attack

Multilingual test set (no LLM credits): 40 scam + 40 legit English test
messages translated to hi/ta/te/kn with deep-translator (Google web
endpoint; test data only -- the system itself never calls it), plus every
natively generated Hinglish (hi-Latn) message of the synthetic test split.
"""
from __future__ import annotations

import json
import random
import time

from eval.common import PROC, RESULTS, EVAL, read_jsonl, write_jsonl


def split_external():
    rows = read_jsonl(PROC / "external.jsonl")
    rnd = random.Random(2027)
    out = {"ext_train_fit": [], "ext_train_val": [], "ext_test": [], "ext_test_spam": []}
    for lab in (0, 1, "spam"):
        grp = [r for r in rows if r["label"] == lab]
        rnd.shuffle(grp)
        n_tr = int(0.6 * len(grp))
        tr, te = grp[:n_tr], grp[n_tr:]
        if lab == "spam":
            out["ext_test_spam"] += [dict(r, label=1, split="ext_test_spam") for r in te]
            continue
        n_val = int(0.2 * len(tr))
        out["ext_train_val"] += [dict(r, split="ext_train_val") for r in tr[:n_val]]
        out["ext_train_fit"] += [dict(r, split="ext_train_fit") for r in tr[n_val:]]
        out["ext_test"] += [dict(r, split="ext_test") for r in te]
    for k, v in out.items():
        write_jsonl(PROC / f"{k}.jsonl", v)
    acc_p = RESULTS / "dataset_accounting.json"
    acc = json.loads(acc_p.read_text())
    acc["external_split"] = {k: {"n": len(v), "pos": sum(r["label"] == 1 for r in v), "neg": sum(r["label"] == 0 for r in v)}
                             for k, v in out.items()}
    acc_p.write_text(json.dumps(acc, indent=2))
    print(acc["external_split"])


def build_multilingual_free():
    from deep_translator import GoogleTranslator
    test = read_jsonl(PROC / "synthetic_test.jsonl")
    en = [r for r in test if r["language"] == "en"]
    rnd = random.Random(5)
    scam = sorted([r for r in en if r["label"] == 1], key=lambda r: r["id"])
    legit = sorted([r for r in en if r["label"] == 0], key=lambda r: r["id"])
    rnd.shuffle(scam); rnd.shuffle(legit)
    base = scam[:40] + legit[:40]
    rows = [dict(r, id=r["id"] + "::en", orig_id=r["id"], orig_text=r["text"], translated_by=None) for r in base]
    for lang in ("hi", "ta", "te", "kn"):
        tr = GoogleTranslator(source="en", target=lang)
        for r in base:
            for attempt in range(3):
                try:
                    t = tr.translate(r["text"][:4500])
                    break
                except Exception:
                    time.sleep(2)
                    t = None
            if t:
                rows.append(dict(r, id=f"{r['id']}::{lang}", text=t, language=lang, orig_id=r["id"],
                                 orig_text=r["text"], translated_by="google-translate-web"))
    hing = [dict(r, orig_id=r["id"], orig_text=r["text"], translated_by="native-generation")
            for r in test if r["language"] == "hi-Latn"]
    rows += hing
    write_jsonl(PROC / "multilingual.jsonl", rows)
    import csv, collections
    (EVAL / "human").mkdir(exist_ok=True)
    with open(EVAL / "human" / "translation_check_sheet.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "language", "english_source", "translation", "adequacy_1to5", "fluency_1to5", "rater_id", "comments"])
        for r in rows:
            if r["language"] in ("hi", "ta", "te", "kn"):
                w.writerow([r["id"], r["language"], r["orig_text"], r["text"], "", "", "", ""])
    print("multilingual:", dict(collections.Counter((r["language"], r["label"]) for r in rows)))


if __name__ == "__main__":
    split_external()
    build_multilingual_free()
