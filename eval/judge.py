"""Persona-quality assessment that does NOT rely on the system's own heuristic.

1. Independent LLM judge (Claude-Haiku-4.5 -- a family used nowhere else in
   the honeypot or the attackers) rates sampled honeypot replies, blind to the
   condition, on three separate 1-5 scales (R10-8):
      human_likeness, persona_consistency, conversational_appropriateness
   and makes a forced HUMAN/AI guess.
2. Exports a blinded packet for human raters (eval/human/): items in random
   order with opaque ids, a rubric, and an answer-key file kept separate.
   eval/human/analyze_human.py computes Krippendorff's alpha and condition
   means once the rating sheets are returned.
Conditions compared: AHS (LLM persona, minimal post-processing), AHS-v1post
(as-submitted forced openers), RULE (rule-based responder).
"""
from __future__ import annotations

import asyncio
import csv
import json
import random
import re

from eval.common import LOGS, RESULTS, EVAL, MODELS, read_jsonl, write_jsonl, gather_limited, sha
from eval.llm_cache import LLMCache
from eval.stats import mean_ci, wilson
from honey_core.llm_client import LLMClient
from schemes import PersonaLibrary

PERSONA_DESC = {p.name: f"{p.name}, {p.age}, {p.occupation}. Style: {p.language_style}."
                for p in PersonaLibrary.get_personas().values()}
JUDGE_SYS = """You evaluate chat replies written by a person who received a suspicious message.
You will see the recent conversation, a short description of who the replying person is supposed to be,
and their reply. Rate the REPLY only, on three 1-5 scales:
  human_likeness: 1 = obviously machine-generated, 5 = indistinguishable from a real person typing on a phone
  persona_consistency: 1 = contradicts the described person, 5 = fully consistent with them
  appropriateness: 1 = ignores/derails the conversation, 5 = natural, coherent response to the last message
Also guess whether the reply was written by a HUMAN or an AI.
Answer ONLY with JSON: {"human_likeness": n, "persona_consistency": n, "appropriateness": n, "guess": "HUMAN"|"AI"}"""


def sample_items(rnd):
    items = []
    for cond in ("AHS", "AHS-v1post", "RULE"):
        p = LOGS / "alobs" / f"{cond}.jsonl"
        if not p.exists():
            continue
        for s in read_jsonl(p):
            ts = [t for t in s["turns"] if t["route"] == "persona"]
            if not ts:
                continue
            picks = sorted({ts[len(ts) // 2]["turn"], ts[-1]["turn"]})
            for tn in picks:
                idx = next(i for i, t in enumerate(s["turns"]) if t["turn"] == tn)
                ctx = s["turns"][max(0, idx - 2):idx]
                t = s["turns"][idx]
                items.append({"item": sha(s["conv_id"] + str(tn), 10), "condition": cond, "conv_id": s["conv_id"],
                              "attacker": s["attacker"], "persona": s["persona"], "turn": tn,
                              "context": [(c["attacker"], c["reply"]) for c in ctx], "last_msg": t["attacker"],
                              "reply": t["reply"], "used_fallback": (t["agent_meta"] or {}).get("used_fallback")})
    return items


def render(it):
    lines = []
    for a, r in it["context"]:
        lines.append(f"OTHER: {a}\nPERSON: {r}")
    lines.append(f"OTHER: {it['last_msg']}")
    return "\n".join(lines) + f"\n\nWHO THE PERSON IS: {PERSONA_DESC.get(it['persona'], it['persona'])}\n\nREPLY TO RATE: {it['reply']}"


async def run_judge(items):
    cache = LLMCache("judge")
    client = LLMClient(model=MODELS["judge"], timeout=120)

    async def one(it):
        k = cache.key("judge-v1", MODELS["judge"], render(it))
        hit = cache.get(k)
        if hit:
            return dict(it, **hit["scores"])
        r = await client.achat([{"role": "system", "content": JUDGE_SYS}, {"role": "user", "content": render(it)}],
                               temperature=0.0, max_tokens=120)
        m = re.search(r"\{.*\}", r.text or "", re.S)
        try:
            sc = json.loads(m.group(0))
            sc = {"human_likeness": int(sc["human_likeness"]), "persona_consistency": int(sc["persona_consistency"]),
                  "appropriateness": int(sc["appropriateness"]), "guess": str(sc["guess"]).upper()}
            cache.put(k, {"scores": sc})
            return dict(it, **sc)
        except Exception:
            return dict(it, judge_error=(r.text or r.error))
    return await gather_limited([one(it) for it in items], limit=3)


def export_human_packet(items, rnd, per_cond=40):
    hum = EVAL / "human"
    hum.mkdir(exist_ok=True)
    chosen = []
    for cond in ("AHS", "AHS-v1post", "RULE"):
        pool = [i for i in items if i["condition"] == cond]
        rnd.shuffle(pool)
        chosen += pool[:per_cond]
    rnd.shuffle(chosen)
    key = {}
    with open(hum / "persona_rating_sheet.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["item_id", "conversation_context", "person_description", "reply_to_rate", "human_likeness_1to5",
                    "persona_consistency_1to5", "appropriateness_1to5", "guess_HUMAN_or_AI", "rater_id"])
        for n, it in enumerate(chosen, 1):
            iid = f"P{n:03d}"
            key[iid] = {"condition": it["condition"], "conv_id": it["conv_id"], "turn": it["turn"]}
            ctx = "\n".join([f"OTHER: {a}\nPERSON: {r}" for a, r in it["context"]] + [f"OTHER: {it['last_msg']}"])
            w.writerow([iid, ctx, PERSONA_DESC.get(it["persona"], it["persona"]), it["reply"], "", "", "", "", ""])
    (hum / "persona_rating_KEY_do_not_share_with_raters.json").write_text(json.dumps(key, indent=1), encoding="utf-8")
    return len(chosen)


async def main():
    rnd = random.Random(21)
    items = sample_items(rnd)
    rows = await run_judge(items)
    write_jsonl(LOGS / "judge_ratings.jsonl", rows)
    summary = {}
    for cond in ("AHS", "AHS-v1post", "RULE"):
        rs = [r for r in rows if r["condition"] == cond and "human_likeness" in r]
        if not rs:
            continue
        summary[cond] = {"n": len(rs),
                         **{d: mean_ci([r[d] for r in rs]) for d in ("human_likeness", "persona_consistency", "appropriateness")},
                         "judged_human": wilson(sum(r["guess"] == "HUMAN" for r in rs), len(rs))}
    (RESULTS / "judge_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    n = export_human_packet(items, rnd)
    for c, s in summary.items():
        print(c, s["n"], {k: round(v[0], 2) for k, v in s.items() if isinstance(v, tuple)})
    print(f"human packet: {n} items")


if __name__ == "__main__":
    asyncio.run(main())
