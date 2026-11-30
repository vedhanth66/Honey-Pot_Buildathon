"""Fresh confirmation split (test-2), generated AFTER all detector decisions,
including the post-hoc variants, were fixed. It is de-duplicated and removed
if similar (token Jaccard >= 0.6) to any train OR test-1 message. It is used
once, to confirm the frozen detector and the post-hoc variants."""
from eval.common import PROC, RESULTS, read_jsonl, write_jsonl, tokens, jaccard
from eval.finalize_corpus import dedup
import json


def main():
    t2 = dedup(read_jsonl(PROC / "synthetic_test2_raw.jsonl"), 0.85)
    ref = [tokens(r["text"]) for r in read_jsonl(PROC / "synthetic_fit.jsonl") + read_jsonl(PROC / "synthetic_val.jsonl")
           + read_jsonl(PROC / "synthetic_test.jsonl")]
    kept = [dict(r, split="test2") for r in t2 if not any(jaccard(tokens(r["text"]), u) >= 0.6 for u in ref)]
    write_jsonl(PROC / "synthetic_test2.jsonl", kept)
    acc = json.loads((RESULTS / "dataset_accounting.json").read_text())
    acc["test2"] = {"generated": len(t2), "kept": len(kept), "scam": sum(r["label"] == 1 for r in kept),
                    "legit": sum(r["label"] == 0 for r in kept)}
    (RESULTS / "dataset_accounting.json").write_text(json.dumps(acc, indent=2))
    print(acc["test2"])


if __name__ == "__main__":
    main()
