"""Independent audit of the by-construction labels of the synthetic TEST split
(R6-2, R12-2, R14-2). A model family not used to generate the data
(Claude-Haiku-4.5) labels a stratified random sample of 400 TEST messages blind; we report raw agreement
and Cohen's kappa, and export disagreements for manual adjudication
(eval/human/label_disagreements.csv). Messages whose label the authors
overturn on adjudication can be relabelled via eval/data/label_overrides.json.
"""
from __future__ import annotations

import asyncio
import csv
import json

from eval.common import PROC, RESULTS, EVAL, MODELS, read_jsonl, gather_limited
from eval.baselines import ZS_SYSTEM
from eval.llm_cache import LLMCache
from eval.stats import cohen_kappa, wilson
from honey_core.llm_client import LLMClient


async def main():
    import random
    allrows = read_jsonl(PROC / "synthetic_test.jsonl")
    rnd = random.Random(17)
    # stratified 400-message sample (200 scam / 200 legit) -- API quota constraint
    rows = rnd.sample([r for r in allrows if r["label"] == 1], 200) + rnd.sample([r for r in allrows if r["label"] == 0], 200)
    model = MODELS["label_audit"]
    client = LLMClient(model=model, timeout=120)
    cache = LLMCache("label_audit")

    async def one(r):
        k = cache.key("audit-v1", model, r["text"])
        hit = cache.get(k)
        if hit:
            return hit["label"]
        res = await client.achat([{"role": "system", "content": ZS_SYSTEM}, {"role": "user", "content": r["text"]}],
                                 temperature=0.0, max_tokens=8)
        out = (res.text or "").strip().upper()
        lab = 1 if out.startswith("SCAM") else (0 if out.startswith("LEGIT") else None)
        if lab is not None:
            cache.put(k, {"label": lab})
        return lab
    labs = await gather_limited([one(r) for r in rows], limit=8)
    pairs = [(r["label"], l) for r, l in zip(rows, labs) if l is not None]
    agree = sum(a == b for a, b in pairs)
    res = {"auditor": model, "n": len(pairs), "agreement": wilson(agree, len(pairs)),
           "kappa": cohen_kappa([a for a, _ in pairs], [b for _, b in pairs]),
           "disagree_construct_scam_audit_legit": sum(1 for a, b in pairs if a == 1 and b == 0),
           "disagree_construct_legit_audit_scam": sum(1 for a, b in pairs if a == 0 and b == 1)}
    (RESULTS / "label_audit.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    (EVAL / "human").mkdir(exist_ok=True)
    with open(EVAL / "human" / "label_disagreements.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "category", "generator", "constructed_label", "auditor_label", "text", "adjudicated_label", "note"])
        for r, l in zip(rows, labs):
            if l is not None and l != r["label"]:
                w.writerow([r["id"], r["category"], r["generator"], r["label"], l, r["text"], "", ""])
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
