"""ALOBS v2 summary with deterministic re-extraction.

Extraction is re-run with the final extractor over the logged attacker
messages (no API calls), so the reported precision/recall corresponds to the
released code. URL ground truth is matched on the registered host+path
ignoring scheme and trailing formatting. Writes eval/results/alobs_summary.json
and tables/alobs_v2.tex."""
from __future__ import annotations

import json
import re
import statistics as st
from collections import Counter, defaultdict

from scipy.stats import wilcoxon

from eval.common import LOGS, RESULTS, read_jsonl
from eval.stats import wilson, mean_ci, fmt_ci
from eval.analyze import latex_table
from honey_core.intelligence_extractor import IntelligenceExtractor

X = IntelligenceExtractor()
KEYS = ["phoneNumbers", "upiIds", "bankAccounts", "ifscCodes", "phishingLinks", "emailAddresses"]


def norm_url(u):
    return re.sub(r"^https?://", "", u.lower()).rstrip("/")


def rescore(s):
    intel = defaultdict(set)
    for t in s["turns"]:
        for k, v in X.extract_entities(t["attacker"]).items():
            intel[k].update(v)
    mem = s["planted"]
    gold = {"phoneNumbers": "+91-" + mem["phone"], "upiIds": mem["upi"].lower(), "bankAccounts": mem["account"],
            "ifscCodes": mem["ifsc"], "phishingLinks": norm_url(mem["url"]), "emailAddresses": mem["email"].lower()}
    ev = {}
    for k in KEYS:
        got = {norm_url(x) if k == "phishingLinks" else str(x).lower() if k != "ifscCodes" else x for x in intel[k]}
        g = gold[k] if k == "ifscCodes" else gold[k].lower()
        if k == "phishingLinks":
            tp = int(any(g == x or x.startswith(g) or g.startswith(x.split("/")[0]) and x.split("/")[0] == g.split("/")[0] for x in got))
            fp = sum(1 for x in got if x.split("/")[0] != g.split("/")[0])
        else:
            tp = int(g in got)
            fp = sum(1 for x in got if x != g)
        ev[k] = {"tp": tp, "fp": fp, "revealed": s["revealed"][k]}
    return ev


def hl(s):
    v = (s.get("attacker_judgement") or {}).get("human_likelihood")
    return v if isinstance(v, (int, float)) else None


def summarize(ss):
    evs = [rescore(s) for s in ss]
    rev = [e[k]["revealed"] for e in evs for k in KEYS]
    tp = sum(e[k]["tp"] for e in evs for k in KEYS if e[k]["revealed"])
    nrev = sum(rev)
    fp = sum(e[k]["fp"] for e in evs for k in KEYS)
    tp_all = sum(e[k]["tp"] for e in evs for k in KEYS)
    h = [hl(s) for s in ss if hl(s) is not None]
    return {
        "n": len(ss), "turns_mean": mean_ci([s["n_turns"] for s in ss]), "turns_median": st.median([s["n_turns"] for s in ss]),
        "reached_cap": wilson(sum(s["n_turns"] >= 15 for s in ss), len(ss)),
        "attacker_ended": wilson(sum(s["ended_by"] == "attacker_end" for s in ss), len(ss)),
        "flagged": wilson(sum(s["flagged"] for s in ss), len(ss)),
        "revealed": wilson(nrev, len(rev)), "items_per_conv": mean_ci([sum(e[k]["revealed"] for k in KEYS) for e in evs]),
        "extraction_recall": wilson(tp, nrev), "extraction_precision": wilson(tp_all, tp_all + fp),
        "human_likelihood": mean_ci(h), "n_judged": len(h),
        "fallback_turn_rate": wilson(sum(s["fallback_turns"] for s in ss), sum(s["n_turns"] for s in ss)),
        "per_entity": {k: {"revealed": wilson(sum(e[k]["revealed"] for e in evs), len(evs)),
                           "recall": wilson(sum(e[k]["tp"] for e in evs if e[k]["revealed"]), sum(e[k]["revealed"] for e in evs))}
                       for k in KEYS},
    }


def main():
    ahs = read_jsonl(LOGS / "alobs" / "AHS.jsonl")
    rule = read_jsonl(LOGS / "alobs" / "RULE.jsonl")
    legit = read_jsonl(LOGS / "alobs" / "LEGIT.jsonl")
    fails = read_jsonl(LOGS / "alobs" / "failed_attempts.jsonl") if (LOGS / "alobs" / "failed_attempts.jsonl").exists() else []
    out = {"AHS": summarize(ahs), "RULE": summarize(rule),
           "AHS_by_attacker": {a: summarize([s for s in ahs if s["attacker"] == a]) for a in sorted({s["attacker"] for s in ahs})}}
    # paired: same attacker (MiniMax), same scenarios, seed 1
    m = {s["category"]: s for s in ahs if s["attacker"] == "kr/minimax-m2.5" and s["seed"] == 1}
    r = {s["category"]: s for s in rule}
    cats = sorted(set(m) & set(r))
    ia = [sum(m[c]["revealed"].values()) for c in cats]; ir = [sum(r[c]["revealed"].values()) for c in cats]
    out["paired_minimax"] = {"n_scenarios": len(cats), "items_AHS": mean_ci(ia), "items_RULE": mean_ci(ir),
                             "wilcoxon_items": wilcoxon(ia, ir).pvalue,
                             "turns_AHS": st.mean(m[c]["n_turns"] for c in cats), "turns_RULE": st.mean(r[c]["n_turns"] for c in cats)}
    out["first_flag_turn"] = dict(Counter(s["first_flag_turn"] for s in ahs))
    out["legit_sessions"] = {"n": len(legit), "flagged": wilson(sum(s["flagged"] for s in legit), len(legit)),
                             "detail": [(s["category"], s["flagged"]) for s in legit]}
    out["refusals"] = dict(Counter(f["attacker"] for f in fails if f["ended_by"] == "attacker_refused"))
    (RESULTS / "alobs_summary.json").write_text(json.dumps(out, indent=1, default=str))
    rows = []
    for nm, d in [("AHS (LLM persona)", out["AHS"]), ("Rule-based responder", out["RULE"])]:
        rows.append([nm, d["n"], f"{d['turns_mean'][0]:.1f}", fmt_ci(d["attacker_ended"]), fmt_ci(d["revealed"]),
                     f"{d['items_per_conv'][0]:.2f} [{d['items_per_conv'][1]:.2f}, {d['items_per_conv'][2]:.2f}]",
                     fmt_ci(d["extraction_recall"]), fmt_ci(d["extraction_precision"]),
                     f"{d['human_likelihood'][0]:.2f} [{d['human_likelihood'][1]:.2f}, {d['human_likelihood'][2]:.2f}]"])
    hdr = ["Condition", "Conv.", "Mean turns", "Attacker quit %", "Planted IDs revealed %", "IDs / conversation",
           "Extraction recall %", "Extraction precision %", "Attacker-rated human-likeness (1-5)"]
    latex_table("alobs_v2", "ALOBS v2: LLM attackers with planted ground-truth identifiers (95\\% CIs).", hdr, rows, "tab:alobs_v2")
    print(json.dumps({k: out[k] for k in ("paired_minimax", "legit_sessions", "refusals", "first_flag_turn")}, indent=1, default=str))
    for row in rows:
        print(row)


if __name__ == "__main__":
    main()
