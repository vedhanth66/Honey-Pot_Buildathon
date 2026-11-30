"""Tables and figures for the v3 detector study (eval/v3_detector.py,
eval/finetune_transformer.py). Writes eval/results/RESULTS_V3.md, tables/v3_*.tex
and figures/v3_*.{pdf,png}. Every number comes from eval/results/preds/."""
from __future__ import annotations

import json
from collections import Counter

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from eval.common import RESULTS, read_jsonl
from eval.stats import binary_report, mcnemar_exact, wilson, fmt_ci
from eval.analyze import load, valid, latex_table, TAB, FIG

MD: list[str] = []
SYS = ["AHS-v3", "AHS-v3-noguard", "B-mDistilBERT-ft", "v3-B3-e5", "v3-B2-tfidf", "v3-B1-features", "B-LEG", "B-KW"]
NICE = {"AHS-v3": "AHS-v3 (proposed stack)", "AHS-v3-noguard": "AHS-v3 w/o guard",
        "B-mDistilBERT-ft": "Fine-tuned mDistilBERT", "v3-B3-e5": "e5 embeddings + LR",
        "v3-B2-tfidf": "TF-IDF + LR", "v3-B1-features": "Feature model only",
        "B-LEG": "Submitted detector (v1)", "B-KW": "Keyword filter"}
ALL = {}


def md(s=""):
    MD.append(s)


def table(header, rows):
    md("| " + " | ".join(header) + " |")
    md("|" + "|".join("---" for _ in header) + "|")
    for r in rows:
        md("| " + " | ".join(map(str, r)) + " |")
    md()


def det(set_name, title, label):
    base = {r["id"]: r for r in valid(load(set_name, "AHS-v3") or [])}
    if not base:
        return
    rows, res = [], {}
    for s in SYS:
        rs = load(set_name, s)
        if not rs:
            continue
        rs = valid(rs)
        rep = binary_report([r["y"] for r in rs], [r["yhat"] for r in rs])
        from sklearn.metrics import roc_auc_score, average_precision_score
        auc = roc_auc_score([r["y"] for r in rs], [r["score"] for r in rs]) if len({r["y"] for r in rs}) > 1 else float("nan")
        ap = average_precision_score([r["y"] for r in rs], [r["score"] for r in rs]) if len({r["y"] for r in rs}) > 1 else float("nan")
        p = ""
        if s != "AHS-v3":
            com = [r for r in rs if r["id"] in base]
            b, c, pv = mcnemar_exact([r["y"] for r in com], [base[r["id"]]["yhat"] for r in com], [r["yhat"] for r in com])
            p = "<1e-4" if pv < 1e-4 else f"{pv:.2g}"
        res[s] = dict(rep, auc=auc, ap=ap)
        rows.append([NICE[s], rep["n"], fmt_ci(rep["tpr"]), fmt_ci(rep["fpr"]), fmt_ci(rep["precision"]),
                     f"{rep['f1'][0]:.3f} [{rep['f1'][1]:.3f}, {rep['f1'][2]:.3f}]", f"{rep['mcc'][0]:.3f}",
                     f"{auc:.3f}", p])
    hdr = ["System", "N", "TPR % [95% CI]", "FPR % [95% CI]", "Precision % [95% CI]", "F1 [95% CI]", "MCC", "ROC-AUC",
           "McNemar p vs AHS-v3"]
    md(f"### {title}")
    table(hdr, rows)
    latex_table(f"v3_{label}", title, hdr, rows, f"tab:v3_{label}")
    ALL[set_name] = res


def per_category():
    rs = valid(load("SYN-TEST", "AHS-v3") or [])
    bert = {r["id"]: r for r in valid(load("SYN-TEST", "B-mDistilBERT-ft") or [])}
    if not rs:
        return
    rows = []
    for cat in sorted({r["category"] for r in rs}):
        sub = [r for r in rs if r["category"] == cat]
        lab = sub[0]["y"]
        k = sum(r["yhat"] == 1 for r in sub)
        kb = sum(bert[r["id"]]["yhat"] == 1 for r in sub if r["id"] in bert)
        kind = ("scam (unseen)" if sub[0].get("unseen_category") else "scam") if lab == 1 else "legit"
        rows.append([cat, kind, len(sub), ("TPR " if lab else "FPR ") + fmt_ci(wilson(k, len(sub))),
                     f"{100 * kb / len(sub):.1f}" if bert else "-"])
    md("### Per-category (held-out synthetic test)")
    table(["Category", "Class", "N", "AHS-v3 rate % [95% CI]", "mDistilBERT rate %"], rows)
    latex_table("v3_per_category", "Per-category detection on the held-out synthetic test set.",
                ["Category", "Class", "N", "AHS-v3 rate \\% [95\\% CI]", "mDistilBERT \\%"], rows, "tab:v3_per_category")
    for nm, flt in [("seen", lambda r: not r.get("unseen_category")), ("unseen", lambda r: r.get("unseen_category"))]:
        s = [r for r in rs if r["y"] == 1 and flt(r)]
        b = [bert[r["id"]] for r in s if r["id"] in bert]
        md(f"{nm}-category TPR: AHS-v3 {fmt_ci(wilson(sum(r['yhat'] for r in s), len(s)))}"
           + (f"; mDistilBERT {fmt_ci(wilson(sum(r['yhat'] for r in b), len(b)))}" if b else ""))
    md()


def multilingual():
    rows = []
    langs = ["en", "hi", "ta", "te", "kn", "hi-Latn"]
    for s in ["AHS-v3", "B-mDistilBERT-ft", "v3-B3-e5", "v3-B2-tfidf", "v3-B1-features", "B-LEG"]:
        rs = valid(load("MULTI", s) or [])
        if not rs:
            continue
        r = [NICE[s]]
        for l in langs:
            sub = [x for x in rs if x.get("language") == l]
            if not sub:
                r.append("-"); continue
            rep = binary_report([x["y"] for x in sub], [x["yhat"] for x in sub], boot=False)
            r.append(f"{rep['f1'][0]:.2f} ({rep['tpr'][0]*100:.0f}/{rep['fpr'][0]*100:.0f})")
        rows.append(r)
    if rows:
        md("### Multilingual, detection WITHOUT translation (F1, TPR%/FPR%)")
        n = Counter(x.get("language") for x in load("MULTI", "AHS-v3"))
        md("Messages per language: " + ", ".join(f"{k}: {v}" for k, v in n.items()))
        table(["System"] + langs, rows)
        latex_table("v3_multilingual", "Per-language detection on native-script text, no translation: F1 (TPR\\,/\\,FPR \\%).",
                    ["System"] + langs, rows, "tab:v3_multilingual")


def robustness():
    perts = ["none", "homograph", "leet", "spaced", "fragment", "zero_width", "reversed", "combined"]
    sysl = ["AHS-v3", "B-mDistilBERT-ft", "v3-B2-tfidf", "B-LEG"]
    rows = []
    for p in perts:
        r = [p]
        for s in sysl:
            sub = [x for x in valid(load("OBF", s) or []) if x.get("perturbation") == p]
            if not sub:
                r.append("-"); continue
            y1 = [x for x in sub if x["y"] == 1]; y0 = [x for x in sub if x["y"] == 0]
            r.append(f"{100*sum(x['yhat'] for x in y1)/max(len(y1),1):.1f} / {100*sum(x['yhat'] for x in y0)/max(len(y0),1):.1f}")
        rows.append(r)
    hdr = ["Perturbation"] + [NICE[s] + " TPR/FPR" for s in sysl]
    md("### Obfuscation robustness (TPR % / FPR %)")
    table(hdr, rows)
    latex_table("v3_obfuscation", "Robustness to obfuscation (applied to scam and legitimate messages): TPR\\,/\\,FPR \\%.",
                hdr, rows, "tab:v3_obfuscation")
    rows = []
    sysl = ["AHS-v3", "AHS-v3-noguard", "B-mDistilBERT-ft", "v3-B2-tfidf", "B-LEG"]
    for a in ["none", "A_antifraud", "B_helpline", "C_trusted_url", "D_all"]:
        r = [a]
        for s in sysl:
            sub = [x for x in valid(load("ATTACK", s) or []) if x.get("attack") == a]
            r.append(fmt_ci(wilson(sum(x["yhat"] for x in sub), len(sub))) if sub else "-")
        rows.append(r)
    hdr = ["Appended suffix"] + [NICE[s] for s in sysl]
    md("### Legitimacy-dampening attack (TPR % [95% CI])")
    table(hdr, rows)
    latex_table("v3_attack", "Legitimacy-dampening attack: TPR (\\%) after appending official-looking text to scam messages.",
                hdr, rows, "tab:v3_attack")


def spam_and_timing():
    rows = []
    for s in SYS:
        rs = valid(load("EXT-TEST-SPAM", s) or [])
        if rs:
            rows.append([NICE[s], len(rs), fmt_ci(wilson(sum(r["yhat"] for r in rs), len(rs)))])
    if rows:
        md("### Flag rate on unsolicited commercial spam (informational; spam is not fraud by definition)")
        table(["System", "N", "Flagged % [95% CI]"], rows)
    t = {}
    for f in ("v3_timing.json", "transformer_baseline.json"):
        p = RESULTS / f
        if p.exists():
            t[f] = json.loads(p.read_text())
    if t:
        md("### Cost")
        if "v3_timing.json" in t:
            md(f"AHS-v3 end-to-end CPU latency (features + TF-IDF + e5 encoding + meta): "
               f"{t['v3_timing.json']['ms_per_message_end_to_end_cpu']:.1f} ms/message (batch of 200).")
        if "transformer_baseline.json" in t:
            tb = t["transformer_baseline.json"]
            md(f"mDistilBERT: fine-tuning {tb['train_minutes']:.1f} min on CPU; inference {tb['ms_per_message_cpu']:.1f} ms/message.")
        md()


def figures():
    from sklearn.metrics import roc_curve, auc, precision_recall_curve
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.1))
    for ax, setn, title in [(axes[0], "SYN-TEST", "Held-out synthetic (India)"), (axes[1], "EXT-TEST", "Public SMS test split")]:
        for s, ls in [("AHS-v3", "-"), ("B-mDistilBERT-ft", "--"), ("v3-B3-e5", "-."), ("v3-B2-tfidf", ":"), ("B-LEG", (0, (1, 3)))]:
            rs = valid(load(setn, s) or [])
            if not rs:
                continue
            fpr, tpr, _ = roc_curve([r["y"] for r in rs], [r["score"] for r in rs])
            ax.plot(fpr, tpr, linestyle=ls, lw=1.3, label=f"{NICE[s]} ({auc(fpr, tpr):.3f})")
        ax.plot([0, 1], [0, 1], color="0.85", lw=0.8)
        ax.set_xscale("symlog", linthresh=0.01); ax.set_xlim(0, 1)
        ax.set_title(title, fontsize=9); ax.set_xlabel("False positive rate (symlog)"); ax.set_ylabel("True positive rate")
        ax.legend(fontsize=6, frameon=False, loc="lower right")
    fig.tight_layout(); fig.savefig(FIG / "v3_roc.pdf"); fig.savefig(FIG / "v3_roc.png", dpi=200); plt.close(fig)

    info = json.loads((RESULTS / "v3_model_info.json").read_text())
    fig, ax = plt.subplots(figsize=(3.2, 2.2))
    mc = info["meta_coef"]
    ax.bar(list(mc), list(mc.values()), color=["#4C72B0", "#DD8452", "#55A868"])
    ax.set_ylabel("Meta-learner weight (logit)"); ax.set_title("Contribution of base learners", fontsize=9)
    fig.tight_layout(); fig.savefig(FIG / "v3_meta.pdf"); fig.savefig(FIG / "v3_meta.png", dpi=200); plt.close(fig)


def main():
    md("# AHS-v3 detector study (auto-generated by eval/analyze_v3.py)")
    md()
    acc = json.loads((RESULTS / "dataset_accounting.json").read_text())
    if "external_split" in acc:
        md("External split: " + json.dumps(acc["external_split"]))
        md()
    info = json.loads((RESULTS / "v3_model_info.json").read_text())
    md(f"Stack: meta weights {json.dumps({k: round(v, 3) for k, v in info['meta_coef'].items()})}, "
       f"threshold {info['tau']}, train n={info['n_train']}, val n={info['n_val']}.")
    md()
    for f in (lambda: det("SYN-TEST", "Held-out synthetic Indian test set (unseen generator families, 5 unseen scam categories)", "syn"),
              lambda: det("EXT-TEST", "Public SMS corpora, held-out 40 % test split (smishing vs ham)", "ext"),
              per_category, multilingual, robustness, spam_and_timing, figures):
        try:
            f()
        except Exception as e:
            md(f"_skipped: {type(e).__name__}: {e}_")
    (RESULTS / "RESULTS_V3.md").write_text("\n".join(MD), encoding="utf-8")
    (RESULTS / "v3_metrics.json").write_text(json.dumps(ALL, indent=1, default=str), encoding="utf-8")
    print("\n".join(MD))


if __name__ == "__main__":
    main()
