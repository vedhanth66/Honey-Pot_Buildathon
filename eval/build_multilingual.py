"""Build the multilingual test set.

A stratified sample of 40 scam + 40 legitimate English messages from the
held-out TEST split is translated into Hindi, Tamil, Telugu, Kannada (native
scripts) and Hinglish (romanised, code-mixed) by GLM-5, a model that is
neither the persona model nor the system's own translator. Identifiers
(numbers, URLs, UPI IDs) are kept verbatim. A separate CSV is exported for
native-speaker verification of translation adequacy (eval/human/).
"""
from __future__ import annotations

import asyncio
import csv
import random

from eval.common import PROC, EVAL, MODELS, read_jsonl, write_jsonl, gather_limited
from eval.llm_cache import LLMCache
from honey_core.llm_client import LLMClient

LANGS = {"hi": "Hindi (Devanagari script)", "ta": "Tamil (Tamil script)", "te": "Telugu (Telugu script)",
         "kn": "Kannada (Kannada script)",
         "hi-Latn": "Hinglish: Hindi-English code-mixed text written ONLY in Latin script, as Indians type on WhatsApp"}


async def main():
    rnd = random.Random(5)
    test = [r for r in read_jsonl(PROC / "synthetic_test.jsonl") if r["language"] == "en"]
    scam = sorted([r for r in test if r["label"] == 1], key=lambda r: r["id"])
    legit = sorted([r for r in test if r["label"] == 0], key=lambda r: r["id"])
    rnd.shuffle(scam); rnd.shuffle(legit)
    base = scam[:40] + legit[:40]
    model = MODELS["translator_testdata"]
    client = LLMClient(model=model, timeout=120)
    cache = LLMCache("ml_translate")

    async def tr(r, lang):
        k = cache.key("mlv1", model, lang, r["text"])
        hit = cache.get(k)
        if hit:
            return r, lang, hit["text"]
        sysm = (f"Translate the user's SMS into {LANGS[lang]}. Keep phone numbers, URLs, e-mail/UPI IDs, account numbers, "
                "amounts and brand names exactly as they are. Make it sound natural for a native speaker. "
                "Output only the translated message.")
        res = await client.achat([{"role": "system", "content": sysm}, {"role": "user", "content": r["text"]}],
                                 temperature=0.2, max_tokens=800)
        if res.ok:
            cache.put(k, {"text": res.text})
            return r, lang, res.text
        return r, lang, None

    out = await gather_limited([tr(r, l) for r in base for l in LANGS], limit=3)
    rows = [dict(r, id=f"{r['id']}::{l}", text=t, language=l, orig_id=r["id"], orig_text=r["text"],
                 translated_by=model) for r, l, t in out if t]
    rows += [dict(r, id=f"{r['id']}::en", language="en", orig_id=r["id"], orig_text=r["text"], translated_by=None)
             for r in base]
    write_jsonl(PROC / "multilingual.jsonl", rows)
    hum = EVAL / "human"
    hum.mkdir(exist_ok=True)
    with open(hum / "translation_check_sheet.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "language", "english_source", "translation", "adequacy_1to5", "fluency_1to5", "rater_id", "comments"])
        for r in rows:
            if r["language"] != "en":
                w.writerow([r["id"], r["language"], r["orig_text"], r["text"], "", "", "", ""])
    print(f"multilingual rows={len(rows)} (base {len(base)}; failed {sum(1 for *_, t in out if not t)})")


if __name__ == "__main__":
    asyncio.run(main())
