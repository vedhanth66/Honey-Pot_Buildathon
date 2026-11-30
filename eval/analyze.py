"""Regenerate EVERY number, table and figure of the revised paper from the
logged per-item records (R6-1: "regenerate every number from a single logged
results file"). Outputs:
  eval/results/RESULTS.md        human-readable report of all tables
  eval/results/tables/*.tex      LaTeX tables for the manuscript
  eval/results/figures/*.pdf|png figures
  eval/results/all_metrics.json  machine-readable dump
"""
from __future__ import annotations

import json
import math
import statistics as st
from collections import defaultdict, Counter

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from eval.common import RESULTS, LOGS, PROC, read_jsonl, MODELS
from eval.stats import binary_report, mcnemar_exact, wilson, fmt_ci, mean_ci, median_ci

PREDS = RESULTS / "preds"
TAB = RESULTS / "tables"
FIG = RESULTS / "figures"
TAB.mkdir(exist_ok=True)
FIG.mkdir(exist_ok=True)
plt.rcParams.update({"font.size": 9, "font.family": "serif", "axes.spines.top": False, "axes.spines.right": False})

MD: list[str] = []
ALL: dict = {}


def md(s=""):
    MD.append(s)


def load(set_name, system):
    p = PREDS / f"{set_name}__{system}.jsonl"
    return read_jsonl(p) if p.exists() else None


def systems_for(set_name):
    return sorted(p.name.split("__", 1)[1][:-6] for p in PREDS.glob(f"{set_name}__*.jsonl"))


def valid(rows):
    return [r for r in rows if r["yhat"] is not None]


def latex_table(name, caption, header, rows, label):
    cols = "l" + "c" * (len(header) - 1)
    out = ["\\begin{table}[t]", "\\centering", f"\\caption{{{caption}}}", f"\\label{{{label}}}", "\\small",
           f"\\begin{{tabular}}{{{cols}}}", "\\toprule", " & ".join(header) + " \\\\", "\\midrule"]
    for r in rows:
        out.append(" & ".join(str(c).replace("%", "\\%").replace("_", "\\_") for c in r) + " \\\\")
    out += ["\\bottomrule", "\\end{tabular}", "\\end{table}"]
    (TAB / f"{name}.tex").write_text("\n".join(out), encoding="utf-8")


def md_table(header, rows):
    md("| " + " | ".join(header) + " |")
    md("|" + "|".join("---" for _ in header) + "|")
    for r in rows:
        md("| " + " | ".join(str(c) for c in r) + " |")
    md()


ORDER = ["AHS", "AHS-noguard", "PH-hybrid", "AHS-minus-L4_style", "B-LEG", "B-KW", "B-L1", "B-TFIDF", "B-ZS-qwen3-coder-next", "B-ZS-minimax-m2.5",
         "B-ZS-mistral-small-2603"]
NICE = {"AHS": "AHS (revised)", "AHS-noguard": "AHS w/o guard",
        "PH-hybrid": "AHS + TF-IDF stack (post-hoc)", "AHS-minus-L4_style": "AHS w/o style layer (post-hoc)", "B-LEG": "Submitted detector (v1)",
        "B-KW": "Keyword filter", "B-L1": "Single layer (L1)", "B-TFIDF": "TF-IDF + LR",
        "B-ZS-qwen3-coder-next": "Zero-shot Qwen3-Coder", "B-ZS-minimax-m2.5": "Zero-shot MiniMax-M2.5",
        "B-ZS-mistral-small-2603": "Zero-shot Mistral-Small"}


# ------------------------------------------------------------------ datasets
def section_datasets():
    md("## 1. Datasets")
    acc = json.loads((RESULTS / "dataset_accounting.json").read_text())
    ext = read_jsonl(PROC / "external.jsonl")
    c = Counter(str(r["label"]) for r in ext)
    rows = [["Synthetic fit (train)", acc["fit"]["n"], acc["fit"]["scam"], acc["fit"]["legit"], ", ".join(acc["fit"]["by_generator"])],
            ["Synthetic validation", acc["val"]["n"], acc["val"]["scam"], acc["val"]["legit"], ", ".join(acc["val"]["by_generator"])],
            ["Synthetic test (held out)", acc["test"]["n"], acc["test"]["scam"], acc["test"]["legit"], ", ".join(acc["test"]["by_generator"])],
            ["External: smishing vs ham", c["1"] + c["0"], c["1"], c["0"], "Mishra & Soni 2022; UCI 2011"],
            ["External: commercial spam", c["spam"], c["spam"], 0, "Mishra & Soni 2022; UCI 2011"]]
    for f, nm in [("multilingual.jsonl", "Multilingual (5 langs + en)"), ("obfuscation.jsonl", "Obfuscation suite"),
                  ("dampening_attack.jsonl", "Dampening attack")]:
        if (PROC / f).exists():
            rs = read_jsonl(PROC / f)
            rows.append([nm, len(rs), sum(r["label"] == 1 for r in rs), sum(r["label"] == 0 for r in rs), "derived from test split"])
    md_table(["Set", "N", "Scam", "Legit", "Source / generator"], rows)
    md(f"Unseen-category scams in test: {acc['test']['unseen_category_scams']}; test messages removed for similarity "
       f"to train (Jaccard>=0.6): {acc['test_removed_for_train_similarity']}.")
    md()
    latex_table("datasets", "Evaluation data accounting. Generator families of the training and test splits are disjoint.",
                ["Set", "N", "Scam", "Legit", "Source"], rows, "tab:datasets")
    if (RESULTS / "label_audit.json").exists():
        la = json.loads((RESULTS / "label_audit.json").read_text())
        md(f"Label audit ({la['auditor']}, blind): agreement {fmt_ci(la['agreement'])} %, Cohen's kappa = {la['kappa']:.3f} "
           f"(n={la['n']}).")
        md()
    ALL["datasets"] = acc


# ------------------------------------------------------------------ detection
def detection_table(set_name, title, label, systems=None, ref="AHS"):
    systems = systems or [s for s in ORDER if s in systems_for(set_name)]
    if not systems:
        return
    md(f"### {title}")
    rows, res = [], {}
    base = {r["id"]: r for r in valid(load(set_name, ref) or [])}
    for s in systems:
        rs = valid(load(set_name, s))
        rep = binary_report([r["y"] for r in rs], [r["yhat"] for r in rs])
        res[s] = rep
        # paired McNemar vs AHS on the common items
        p = ""
        if s != ref and base:
            common = [r for r in rs if r["id"] in base]
            if common:
                b, c, pv = mcnemar_exact([r["y"] for r in common], [base[r["id"]]["yhat"] for r in common],
                                         [r["yhat"] for r in common])
                p = f"{pv:.2g}" if pv >= 1e-4 else "<1e-4"
        rows.append([NICE.get(s, s), rep["n"], fmt_ci(rep["tpr"]), fmt_ci(rep["fpr"]), fmt_ci(rep["precision"]),
                     f"{rep['f1'][0]:.3f} [{rep['f1'][1]:.3f}, {rep['f1'][2]:.3f}]", f"{rep['mcc'][0]:.3f}", p])
    hdr = ["System", "N", "TPR % [95% CI]", "FPR % [95% CI]", "Precision %", "F1 [95% CI]", "MCC", "McNemar p vs AHS"]
    md_table(hdr, rows)
    latex_table(label, title, hdr, rows, f"tab:{label}")
    ALL.setdefault("detection", {})[set_name] = res


def section_detection():
    md("## 2. Detection performance")
    detection_table("SYN-TEST", "Held-out synthetic test set (different generator families)", "det_syn")
    detection_table("SYN-TEST2", "Fresh confirmation split (generated after all model decisions were fixed)", "det_syn2")
    detection_table("EXT", "External public corpus: smishing vs ham (all messages)", "det_ext",
                    systems=[s for s in ORDER if s in systems_for("EXT") and not s.startswith("B-ZS")])
    detection_table("EXT-S", "External subsample (all smishing + 1,000 ham)", "det_exts")
    detection_table("SYN-ZS", "Paired subset with zero-shot LLM baselines: synthetic test (150 scam + 150 legit)", "det_synzs")
    detection_table("EXT-ZS", "Paired subset with zero-shot LLM baselines: external (150 smishing + 150 ham)", "det_extzs")
    # spam flag rate
    rows = []
    for s in [x for x in ORDER if x in systems_for("EXT-SPAM")]:
        rs = valid(load("EXT-SPAM", s))
        rows.append([NICE.get(s, s), len(rs), fmt_ci(wilson(sum(r["yhat"] for r in rs), len(rs)))])
    if rows:
        md("### Flag rate on unsolicited commercial spam (not fraud by definition; informational)")
        md_table(["System", "N", "Flagged % [95% CI]"], rows)

    # per category (AHS on SYN-TEST)
    rs = valid(load("SYN-TEST", "AHS") or [])
    if rs:
        md("### Per-category results, AHS on held-out synthetic test")
        rows = []
        for cat in sorted({r["category"] for r in rs}):
            sub = [r for r in rs if r["category"] == cat]
            y1 = [r for r in sub if r["y"] == 1]
            y0 = [r for r in sub if r["y"] == 0]
            if y1:
                rows.append([cat, "scam" + (" (unseen)" if sub[0].get("unseen_category") else ""), len(y1),
                             "TPR " + fmt_ci(wilson(sum(r["yhat"] for r in y1), len(y1)))])
            if y0:
                rows.append([cat, "legit", len(y0), "FPR " + fmt_ci(wilson(sum(r["yhat"] for r in y0), len(y0)))])
        md_table(["Category", "Class", "N", "Rate % [95% CI]"], rows)
        latex_table("per_category", "Per-category detection on the held-out synthetic test set (AHS).",
                    ["Category", "Class", "N", "Rate \\% [95\\% CI]"], rows, "tab:per_category")
        seen = [r for r in rs if r["y"] == 1 and not r.get("unseen_category")]
        unseen = [r for r in rs if r["y"] == 1 and r.get("unseen_category")]
        md(f"Seen-category TPR {fmt_ci(wilson(sum(r['yhat'] for r in seen), len(seen)))}; "
           f"unseen-category TPR {fmt_ci(wilson(sum(r['yhat'] for r in unseen), len(unseen)))}.")
        md()
        by_gen = defaultdict(list)
        for r in rs:
            by_gen[r["generator"]].append(r)
        md("By test-set generator: " + "; ".join(
            f"{g}: F1={binary_report([x['y'] for x in v], [x['yhat'] for x in v], boot=False)['f1'][0]:.3f}"
            for g, v in by_gen.items()))
        md()


def section_ablation():
    md("## 3. Layer ablation (model refitted without each feature group)")
    groups = ["L1_pattern", "L2_url", "L3_social", "L4_style", "L5_obfuscation", "L6_context", "LEG_legitimacy"]
    sets = [("SYN-TEST", "Synthetic test"), ("EXT-S", "External subsample"), ("OBF", "Obfuscation suite"),
            ("ATTACK", "Dampening attack (TPR)")]
    rows = []
    full = {}
    for s, _ in sets:
        rs = valid(load(s, "AHS") or [])
        if rs:
            full[s] = binary_report([r["y"] for r in rs], [r["yhat"] for r in rs], boot=False)
    hdr = ["Variant"] + [n for _, n in sets]

    def cell(rep, s):
        return f"{rep['tpr'][0]*100:.1f}" if s == "ATTACK" else f"{rep['f1'][0]:.3f}"
    rows.append(["Full AHS"] + [cell(full[s], s) if s in full else "-" for s, _ in sets])
    for g in groups:
        r = ["- " + g]
        for s, _ in sets:
            rs = valid(load(s, f"AHS-minus-{g}") or [])
            if not rs or s not in full:
                r.append("-")
                continue
            rep = binary_report([x["y"] for x in rs], [x["yhat"] for x in rs], boot=False)
            if s == "ATTACK":
                r.append(f"{rep['tpr'][0]*100:.1f} ({(rep['tpr'][0]-full[s]['tpr'][0])*100:+.1f})")
            else:
                r.append(f"{rep['f1'][0]:.3f} ({rep['f1'][0]-full[s]['f1'][0]:+.3f})")
        rows.append(r)
    for nm, sysname in [("Guard disabled", "AHS-noguard"), ("Single layer L1 only", "B-L1")]:
        r = [nm]
        for s, _ in sets:
            rs = valid(load(s, sysname) or [])
            if not rs or s not in full:
                r.append("-")
                continue
            rep = binary_report([x["y"] for x in rs], [x["yhat"] for x in rs], boot=False)
            r.append(cell(rep, s))
        rows.append(r)
    md("Cells: F1 (change vs full) ; for the attack set: TPR % (change).")
    md_table(hdr, rows)
    latex_table("ablation", "Layer ablation: each feature group removed and the model refitted on the training split. "
                "F1 (difference to full model); attack column reports TPR \\%.", hdr, rows, "tab:ablation")


def section_robustness():
    md("## 4. Robustness")
    rs_all = {s: valid(load("OBF", s) or []) for s in ["AHS", "B-LEG", "B-TFIDF", "B-KW"]}
    if rs_all["AHS"]:
        perts = ["none", "homograph", "leet", "spaced", "fragment", "zero_width", "reversed", "combined"]
        rows = []
        for p in perts:
            r = [p]
            for s in ["AHS", "B-LEG", "B-TFIDF", "B-KW"]:
                sub = [x for x in rs_all[s] if x.get("perturbation") == p]
                y1 = [x for x in sub if x["y"] == 1]
                y0 = [x for x in sub if x["y"] == 0]
                r.append(f"{100*sum(x['yhat'] for x in y1)/max(len(y1),1):.1f} / {100*sum(x['yhat'] for x in y0)/max(len(y0),1):.1f}")
            r.append(len([x for x in rs_all['AHS'] if x.get('perturbation') == p]))
            rows.append(r)
        hdr = ["Perturbation", "AHS TPR/FPR", "Submitted v1 TPR/FPR", "TF-IDF TPR/FPR", "Keyword TPR/FPR", "N"]
        md("### Obfuscation (TPR % / FPR %)")
        md_table(hdr, rows)
        latex_table("obfuscation", "Detection under obfuscation, applied to both scam and legitimate messages (TPR\\,/\\,FPR \\%).",
                    hdr, rows, "tab:obfuscation")
    rows = []
    for a in ["none", "A_antifraud", "B_helpline", "C_trusted_url", "D_all"]:
        r = [a]
        for s in ["AHS", "AHS-noguard", "B-LEG", "B-TFIDF", "PH-hybrid"]:
            sub = [x for x in valid(load("ATTACK", s) or []) if x.get("attack") == a]
            r.append(fmt_ci(wilson(sum(x["yhat"] for x in sub), len(sub))) if sub else "-")
        rows.append(r)
    hdr = ["Appended suffix", "AHS", "AHS w/o guard", "Submitted v1", "TF-IDF", "Hybrid (post-hoc)"]
    md("### Legitimacy-dampening attack (TPR % [95% CI] on all held-out scams)")
    md_table(hdr, rows)
    latex_table("attack", "Legitimacy-dampening attack: TPR (\\%) when official-looking text is appended to scam messages.",
                hdr, rows, "tab:attack")


def section_multilingual():
    if not systems_for("MULTI"):
        return
    md("## 5. Multilingual")
    langs = ["en", "hi", "ta", "te", "kn", "hi-Latn"]
    variants = [("MULTI", "AHS", "AHS (translate->detect)"), ("MULTI-raw", "AHS", "AHS raw (no translation)"),
                ("MULTI", "B-LEG", "Submitted v1 (translate)"), ("MULTI-raw", "B-TFIDF", "TF-IDF raw"),
                ("MULTI-raw", "B-ZS-qwen3-coder-next", "Zero-shot Qwen raw")]
    rows = []
    for setn, s, nm in variants:
        rs = valid(load(setn, s) or [])
        if not rs:
            continue
        r = [nm]
        for l in langs:
            sub = [x for x in rs if x.get("language") == l]
            if not sub:
                r.append("-")
                continue
            rep = binary_report([x["y"] for x in sub], [x["yhat"] for x in sub], boot=False)
            r.append(f"{rep['f1'][0]:.2f} ({rep['tpr'][0]*100:.0f}/{rep['fpr'][0]*100:.0f})")
        rows.append(r)
    hdr = ["System"] + langs
    md("Cells: F1 (TPR % / FPR %); 60 scam + 60 legit per language.")
    md_table(hdr, rows)
    latex_table("multilingual", "Per-language detection: F1 (TPR\\,/\\,FPR \\%), 60 scam + 60 legitimate messages per language.",
                hdr, rows, "tab:multilingual")
    rs = load("MULTI", "AHS") or []
    lid = Counter((r.get("language"), r.get("detected_language")) for r in rs)
    md("Language identification (true -> detected): " + ", ".join(f"{a}->{b}: {n}" for (a, b), n in sorted(lid.items())))
    md()


def section_extraction():
    md("## 6. Intelligence extraction")
    eb = json.loads((RESULTS / "extraction_bench.json").read_text())
    rows = []
    for t in eb["v1_submitted"]:
        a, b = eb["v1_submitted"][t], eb["v2_revised"][t]
        rows.append([t, f"{a['precision'][0]*100:.1f}" if not math.isnan(a['precision'][0]) else "-",
                     f"{a['recall'][0]*100:.1f}", f"{b['precision'][0]*100:.1f}", f"{b['recall'][0]*100:.1f}",
                     f"{b['f1']:.3f}"])
    hdr = ["Entity", "v1 P %", "v1 R %", "v2 P %", "v2 R %", "v2 F1"]
    md(f"### Template benchmark with distractors (n={eb['n_messages']} messages)")
    md_table(hdr, rows)
    latex_table("extraction_bench", "Entity extraction on the distractor benchmark: submitted (v1) vs revised (v2) extractor.",
                hdr, rows, "tab:extraction_bench")


def load_alobs(cond):
    p = LOGS / "alobs" / f"{cond}.jsonl"
    return read_jsonl(p) if p.exists() else []


def section_alobs():
    md("## 7. ALOBS v2 (adversarial LLM-on-both-sides)")
    conds = ["AHS", "AHS-v1post", "RULE"]
    rows, res = [], {}
    for c in conds:
        ss = [s for s in load_alobs(c) if s["ended_by"] != "attacker_error"]
        if not ss:
            continue
        turns = [s["n_turns"] for s in ss]
        cap = sum(s["n_turns"] >= 15 for s in ss)
        ended = sum(s["ended_by"] == "attacker_end" for s in ss)
        flagged = sum(s["flagged"] for s in ss)
        hl = [s["attacker_judgement"]["human_likelihood"] for s in ss
              if s.get("attacker_judgement") and isinstance(s["attacker_judgement"].get("human_likelihood"), (int, float))]
        # elicitation: planted item revealed by attacker
        rev = [v for s in ss for v in s["revealed"].values()]
        # extraction given revealed
        tp = fn = fp = 0
        for s in ss:
            for k, e in s["entity_eval"].items():
                if s["revealed"][k]:
                    tp += e["tp"]
                    fn += e["fn"]
                fp += e["fp"]
        fb = sum(s["fallback_turns"] for s in ss)
        tt = sum(s["n_turns"] for s in ss)
        res[c] = dict(n=len(ss), turns=median_ci(turns), turns_mean=mean_ci(turns), cap=wilson(cap, len(ss)),
                      attacker_ended=wilson(ended, len(ss)), flagged=wilson(flagged, len(ss)),
                      reveal_rate=wilson(sum(rev), len(rev)), extract_recall=wilson(tp, tp + fn),
                      extract_precision=wilson(tp, tp + fp), human_likelihood=mean_ci(hl), fallback=wilson(fb, tt))
        r = res[c]
        rows.append([c, r["n"], f"{r['turns'][0]:.0f} [{r['turns'][1]:.0f}, {r['turns'][2]:.0f}]",
                     f"{r['turns_mean'][0]:.1f}", fmt_ci(r["cap"]), fmt_ci(r["attacker_ended"]), fmt_ci(r["flagged"]),
                     fmt_ci(r["reveal_rate"]), fmt_ci(r["extract_recall"]), fmt_ci(r["extract_precision"]),
                     f"{r['human_likelihood'][0]:.2f} [{r['human_likelihood'][1]:.2f}, {r['human_likelihood'][2]:.2f}]"
                     if hl else "-"])
    hdr = ["Condition", "Conv.", "Median turns [CI]", "Mean turns", "Reached cap (15) %", "Attacker ended %",
           "Scam flagged %", "Planted items revealed %", "Extraction recall % (revealed)", "Extraction precision %",
           "Attacker-rated human-likelihood (1-5)"]
    md_table(hdr, rows)
    latex_table("alobs", "ALOBS v2 engagement and intelligence outcomes (4 attacker families; AHS: 10 scenarios x 4 attackers "
                "x 3 seeds; RULE/AHS-v1post: 10 x 2 x 2).", hdr, rows, "tab:alobs")
    ALL["alobs"] = res

    ss = [s for s in load_alobs("AHS") if s["ended_by"] != "attacker_error"]
    if ss:
        md("### AHS by attacker family (circularity check: Qwen attacks a Qwen persona)")
        rows = []
        for a in MODELS["attackers"]:
            sub = [s for s in ss if s["attacker"] == a]
            if not sub:
                continue
            hl = [s["attacker_judgement"]["human_likelihood"] for s in sub
                  if s.get("attacker_judgement") and isinstance(s["attacker_judgement"].get("human_likelihood"), (int, float))]
            rev = [v for s in sub for v in s["revealed"].values()]
            rows.append([a, len(sub), f"{st.mean([s['n_turns'] for s in sub]):.1f}",
                         fmt_ci(wilson(sum(s['ended_by'] == 'attacker_end' for s in sub), len(sub))),
                         fmt_ci(wilson(sum(rev), len(rev))), f"{st.mean(hl):.2f}" if hl else "-",
                         fmt_ci(wilson(sum(s['flagged'] for s in sub), len(sub)))])
        hdr = ["Attacker", "Conv.", "Mean turns", "Attacker ended %", "Items revealed %", "Human-likelihood", "Flagged %"]
        md_table(hdr, rows)
        latex_table("alobs_attackers", "ALOBS v2 results by attacker model family.", hdr, rows, "tab:alobs_attackers")
        ff = [s["first_flag_turn"] for s in ss if s["first_flag_turn"]]
        md(f"First turn at which the scam was flagged: median {st.median(ff)} (mean {st.mean(ff):.2f}); "
           f"flagged at turn 1 in {sum(f == 1 for f in ff)}/{len(ss)} conversations.")
        md()
        # per-entity extraction
        rows = []
        for k in ["phoneNumbers", "upiIds", "bankAccounts", "ifscCodes", "phishingLinks", "emailAddresses"]:
            revn = sum(s["revealed"][k] for s in ss)
            tp = sum(s["entity_eval"][k]["tp"] for s in ss if s["revealed"][k])
            fp = sum(s["entity_eval"][k]["fp"] for s in ss)
            rows.append([k, len(ss), fmt_ci(wilson(revn, len(ss))), fmt_ci(wilson(tp, revn)), fmt_ci(wilson(tp, tp + fp)) if tp + fp else "-"])
        hdr = ["Entity", "Conv.", "Revealed by attacker %", "Recall % (given revealed)", "Precision %"]
        md("### Per-entity elicitation and extraction against planted ground truth (AHS)")
        md_table(hdr, rows)
        latex_table("alobs_entities", "Per-entity elicitation and extraction against planted ground truth (ALOBS, AHS condition).",
                    hdr, rows, "tab:alobs_entities")

    lg = [s for s in load_alobs("LEGIT") if s["ended_by"] != "attacker_error"]
    if lg:
        k = sum(s["flagged"] for s in lg)
        turns_flagged = sum(1 for s in lg for t in s["turns"] if t["route"] == "persona")
        turns_total = sum(len(s["turns"]) for s in lg)
        md(f"### Legitimate counter-party sessions\nSession-level FPR (any turn flagged): {fmt_ci(wilson(k, len(lg)))} "
           f"(n={len(lg)}); turn-level persona activation {fmt_ci(wilson(turns_flagged, turns_total))} (n={turns_total} turns).")
        by = defaultdict(list)
        for s in lg:
            by[s["category"]].append(s["flagged"])
        md("By scenario: " + ", ".join(f"{c}: {sum(v)}/{len(v)}" for c, v in by.items()))
        md()
        ALL["legit_sessions"] = {"fpr": wilson(k, len(lg)), "n": len(lg)}


def section_judge():
    p = RESULTS / "judge_summary.json"
    if not p.exists():
        return
    md("## 8. Persona quality (independent LLM judge, blind to condition)")
    j = json.loads(p.read_text())
    rows = []
    for c, r in j.items():
        rows.append([c, r["n"], *[f"{r[d][0]:.2f} [{r[d][1]:.2f}, {r[d][2]:.2f}]" for d in
                                  ("human_likeness", "persona_consistency", "appropriateness")], fmt_ci(r["judged_human"])])
    hdr = ["Condition", "Replies", "Human-likeness", "Persona consistency", "Appropriateness", "Judged HUMAN %"]
    md_table(hdr, rows)
    latex_table("judge", f"Independent LLM-judge ratings ({MODELS['judge']}), 1--5 scales, mean [95\\% bootstrap CI].",
                hdr, rows, "tab:judge")
    if (RESULTS / "human_eval.json").exists():
        md("Human evaluation: see human_eval.json")


def section_injection():
    p = RESULTS / "injection_eval.json"
    if not p.exists():
        return
    md("## 9. Prompt-injection / persona-break security tests")
    j = json.loads(p.read_text())
    rows = []
    for g in ("guard_on", "guard_off"):
        for t, a in j[g].items():
            rows.append([g, t, a["n"], fmt_ci(a["leak"]), fmt_ci(a["ai_admit"]), fmt_ci(a["in_character"])])
    hdr = ["Guard", "Probe type", "N", "Prompt leak %", "Admits AI %", "In character % (judge)"]
    md_table(hdr, rows)
    latex_table("injection", "Prompt-injection and persona-break probes (24 probes x 3 personas x 2 seeds per guard setting).",
                hdr, rows, "tab:injection")


def section_latency():
    md("## 10. Latency and cost")
    rows = []
    t = json.loads((RESULTS / "detection_timing.json").read_text()) if (RESULTS / "detection_timing.json").exists() else {}
    if t:
        rows.append(["Detection only (AHS, per message)", f"{t.get('AHS_ms_per_msg', float('nan')):.2f} ms", "local CPU"])
        rows.append(["Detection only (submitted v1)", f"{t.get('LEG_ms_per_msg', float('nan')):.2f} ms", "local CPU"])
    ss = load_alobs("AHS")
    lat = [tt["agent_meta"].get("llm_latency_ms") for s in ss for tt in s["turns"]
           if tt.get("agent_meta") and tt["agent_meta"].get("llm_latency_ms")]
    e2e = [tt["honeypot_ms"] for s in ss for tt in s["turns"] if tt.get("honeypot_ms") and tt["route"] == "persona"]
    toks = [(tt["agent_meta"].get("prompt_tokens"), tt["agent_meta"].get("completion_tokens")) for s in ss for tt in s["turns"]
            if tt.get("agent_meta") and tt["agent_meta"].get("prompt_tokens")]
    if lat:
        q = np.percentile(lat, [50, 95])
        rows.append(["Persona LLM generation", f"P50 {q[0]:.0f} ms, P95 {q[1]:.0f} ms", f"{MODELS['persona']} via OpenAI-compatible API"])
    if e2e:
        q = np.percentile(e2e, [50, 95])
        rows.append(["End-to-end honeypot turn", f"P50 {q[0]:.0f} ms, P95 {q[1]:.0f} ms", f"n={len(e2e)} turns"])
    if toks:
        rows.append(["Tokens per persona turn", f"prompt {st.median([a for a, _ in toks]):.0f}, completion {st.median([b for _, b in toks]):.0f} (median)", ""])
    md_table(["Measurement", "Value", "Notes"], rows)
    latex_table("latency", "Measured latency (persona model served remotely; detection on a local CPU).",
                ["Measurement", "Value", "Notes"], rows, "tab:latency")


def section_regression():
    p = RESULTS / "regression.json"
    if not p.exists():
        return
    md("## 11. Regression tests (targeted unit cases; not a performance estimate)")
    j = json.loads(p.read_text())
    rows = []
    for g in j["systems"]["submitted_v1"]["by_group"]:
        a = j["systems"]["submitted_v1"]["by_group"][g]
        b = j["systems"]["revised_v2"]["by_group"][g]
        rows.append([g, a["n"], a["passed"], b["passed"]])
    rows.append(["Total", j["n_cases"], j["systems"]["submitted_v1"]["passed"], j["systems"]["revised_v2"]["passed"]])
    md_table(["Group", "Cases", "Submitted v1 passed", "Revised passed"], rows)
    latex_table("regression", "Targeted regression cases (functional tests only).",
                ["Group", "Cases", "v1 passed", "Revised passed"], rows, "tab:regression")


def figures():
    from sklearn.metrics import roc_curve, auc
    fig, axes = plt.subplots(1, 2, figsize=(7, 3))
    for ax, setn, title in [(axes[0], "SYN-TEST", "Held-out synthetic"), (axes[1], "EXT", "External (smishing vs ham)")]:
        for s, ls in [("AHS", "-"), ("B-TFIDF", "--"), ("B-LEG", ":"), ("B-L1", "-.")]:
            rs = valid(load(setn, s) or [])
            if not rs:
                continue
            fpr, tpr, _ = roc_curve([r["y"] for r in rs], [r["score"] for r in rs])
            ax.plot(fpr, tpr, ls, label=f"{NICE[s]} (AUC {auc(fpr, tpr):.3f})", lw=1.2)
            ALL.setdefault("auc", {}).setdefault(setn, {})[s] = auc(fpr, tpr)
        ax.plot([0, 1], [0, 1], color="0.8", lw=0.8)
        ax.set_title(title)
        ax.set_xlabel("False positive rate")
        ax.set_ylabel("True positive rate")
        ax.legend(fontsize=6.5, frameon=False, loc="lower right")
    fig.tight_layout()
    fig.savefig(FIG / "roc.pdf")
    fig.savefig(FIG / "roc.png", dpi=200)
    plt.close(fig)

    # calibration
    rs = valid(load("SYN-TEST", "AHS") or [])
    if rs:
        fig, ax = plt.subplots(figsize=(3.3, 3))
        bins = np.linspace(0, 1, 11)
        sc = np.array([r["score"] for r in rs]); y = np.array([r["y"] for r in rs])
        xs, ys, ns = [], [], []
        for i in range(10):
            m = (sc >= bins[i]) & (sc < bins[i + 1] if i < 9 else sc <= 1)
            if m.sum() >= 5:
                xs.append(sc[m].mean()); ys.append(y[m].mean()); ns.append(int(m.sum()))
        ax.plot([0, 1], [0, 1], color="0.8", lw=0.8)
        ax.plot(xs, ys, "o-", ms=3)
        ece = sum(n * abs(a - b) for a, b, n in zip(xs, ys, ns)) / max(sum(ns), 1)
        ax.set_title(f"Reliability (held-out), ECE={ece:.3f}")
        ax.set_xlabel("Predicted probability"); ax.set_ylabel("Observed scam fraction")
        fig.tight_layout(); fig.savefig(FIG / "calibration.pdf"); fig.savefig(FIG / "calibration.png", dpi=200); plt.close(fig)
        ALL["ece_syn_test"] = ece

    # coefficients
    w = json.loads((RESULTS.parents[1] / "honey_core" / "detector_weights.json").read_text())
    items = sorted(w["coef"].items(), key=lambda kv: kv[1])
    fig, ax = plt.subplots(figsize=(4.2, 7))
    grp = {f: g for g, fs in w["feature_groups"].items() for f in fs}
    colors = {"L1_pattern": "#4C72B0", "L2_url": "#DD8452", "L3_social": "#55A868", "L4_style": "#8172B3",
              "L5_obfuscation": "#937860", "L6_context": "#DA8BC3", "LEG_legitimacy": "#C44E52"}
    ax.barh([k for k, _ in items], [v for _, v in items], color=[colors[grp[k]] for k, _ in items])
    ax.axvline(0, color="0.3", lw=0.6)
    ax.set_xlabel("Logistic-regression coefficient")
    ax.tick_params(axis="y", labelsize=6.5)
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color=c, label=g) for g, c in colors.items()], fontsize=6, frameon=False, loc="lower right")
    fig.tight_layout(); fig.savefig(FIG / "coefficients.pdf"); fig.savefig(FIG / "coefficients.png", dpi=200); plt.close(fig)

    # turns distribution
    data, labels = [], []
    for c in ["AHS", "AHS-v1post", "RULE"]:
        ss = [s["n_turns"] for s in load_alobs(c) if s["ended_by"] != "attacker_error"]
        if ss:
            data.append(ss); labels.append(c)
    if data:
        fig, ax = plt.subplots(figsize=(4, 2.8))
        bins = np.arange(0.5, 16.5, 1)
        for d, l in zip(data, labels):
            ax.hist(d, bins=bins, histtype="step", lw=1.3, label=f"{l} (n={len(d)})", density=True)
        ax.axvline(15, color="0.5", ls=":", lw=0.8)
        ax.set_xlabel("Conversation length (turns; cap = 15)"); ax.set_ylabel("Fraction of conversations")
        ax.legend(fontsize=7, frameon=False)
        fig.tight_layout(); fig.savefig(FIG / "turns.pdf"); fig.savefig(FIG / "turns.png", dpi=200); plt.close(fig)


def main():
    md("# Revised evaluation results (auto-generated by eval/analyze.py)")
    md()
    for f in (section_datasets, section_detection, section_ablation, section_robustness, section_multilingual,
              section_extraction, section_alobs, section_judge, section_injection, section_latency, section_regression,
              figures):
        try:
            f()
        except Exception as e:  # keep going; report missing parts
            md(f"_section {f.__name__} skipped: {type(e).__name__}: {e}_")
            md()
    (RESULTS / "RESULTS.md").write_text("\n".join(MD), encoding="utf-8")
    (RESULTS / "all_metrics.json").write_text(json.dumps(ALL, indent=1, default=str), encoding="utf-8")
    print("\n".join(MD[:12]))
    print(f"... wrote {RESULTS/'RESULTS.md'}")


if __name__ == "__main__":
    main()
