"""Multilingual test set under the remaining API budget.

Base: 20 scam + 20 legitimate English messages sampled (seed 5) from the
held-out synthetic test split. Each is rendered in Hindi, Tamil, Telugu and
Kannada (native scripts). Translations already produced by GLM-5 earlier
(cache) are reused; the rest are produced by Qwen3-Coder-Next. Neither model
is part of the AHS-v3 detector, which detects natively without translation.
Hinglish: every natively generated hi-Latn message in the test split.
"""
from __future__ import annotations

import asyncio
import collections
import csv
import random

from eval.common import PROC, EVAL, read_jsonl, write_jsonl, gather_limited
from eval.llm_cache import LLMCache
from honey_core.llm_client import LLMClient

LANGS = {"hi": "Hindi (Devanagari script)", "ta": "Tamil (Tamil script)", "te": "Telugu (Telugu script)",
         "kn": "Kannada (Kannada script)"}
SYS = ("Translate the user's SMS into {L}. Keep phone numbers, URLs, e-mail/UPI IDs, account numbers, amounts and "
       "brand names exactly as they are. Make it sound natural for a native speaker. Output only the translated message.")


async def main():
    test = read_jsonl(PROC / "synthetic_test.jsonl")
    en = [r for r in test if r["language"] == "en"]
    rnd = random.Random(5)
    scam = sorted([r for r in en if r["label"] == 1], key=lambda r: r["id"])
    legit = sorted([r for r in en if r["label"] == 0], key=lambda r: r["id"])
    rnd.shuffle(scam); rnd.shuffle(legit)
    # prefer messages that already have cached GLM translations
    cache = LLMCache("ml_translate")
    def cached(r, l):
        return cache.get(cache.key("mlv1", "kr/glm-5", l, r["text"]))
    def ncached(r):
        return sum(1 for l in LANGS if cached(r, l))
    scam = sorted(scam[:60], key=lambda r: -ncached(r))[:20]
    legit = sorted(legit[:60], key=lambda r: -ncached(r))[:20]
    base = scam + legit
    qwen = LLMClient(model="kr/qwen3-coder-next", timeout=120, max_retries=6)
    qcache = LLMCache("ml_translate_qwen")

    async def tr(r, l):
        hit = cached(r, l)
        if hit:
            return r, l, hit["text"], "kr/glm-5"
        k = qcache.key("ml-q", l, r["text"])
        h = qcache.get(k)
        if h:
            return r, l, h["text"], "kr/qwen3-coder-next"
        res = await qwen.achat([{"role": "system", "content": SYS.format(L=LANGS[l])}, {"role": "user", "content": r["text"]}],
                               temperature=0.2, max_tokens=600)
        if res.ok:
            qcache.put(k, {"text": res.text})
            return r, l, res.text, "kr/qwen3-coder-next"
        return r, l, None, None

    out = await gather_limited([tr(r, l) for r in base for l in LANGS], limit=3)
    rows = [dict(r, id=r["id"] + "::en", orig_id=r["id"], orig_text=r["text"], translated_by=None) for r in base]
    rows += [dict(r, id=f"{r['id']}::{l}", text=t, language=l, orig_id=r["id"], orig_text=r["text"], translated_by=m)
             for r, l, t, m in out if t]
    rows += [dict(r, orig_id=r["id"], orig_text=r["text"], translated_by="native-generation")
             for r in test if r["language"] == "hi-Latn"]
    write_jsonl(PROC / "multilingual.jsonl", rows)
    with open(EVAL / "human" / "translation_check_sheet.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "language", "english_source", "translation", "translated_by", "adequacy_1to5", "fluency_1to5", "rater_id"])
        for r in rows:
            if r["language"] in LANGS:
                w.writerow([r["id"], r["language"], r["orig_text"], r["text"], r["translated_by"], "", "", ""])
    print(dict(collections.Counter((r["language"], r["label"]) for r in rows)),
          collections.Counter(m for *_, m in out))


if __name__ == "__main__":
    asyncio.run(main())
