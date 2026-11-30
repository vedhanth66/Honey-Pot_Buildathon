"""Analyse returned human rating sheets.

Put each rater's completed copy of persona_rating_sheet.csv in
eval/human/ratings/ (one CSV per rater, rater_id column filled), then run:
    python -m eval.human.analyze_human
Outputs eval/results/human_eval.json: Krippendorff's alpha (ordinal) per
dimension, per-condition means with bootstrap 95% CIs, and the proportion of
replies judged HUMAN with Wilson CIs.
"""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

from eval.common import RESULTS, EVAL
from eval.stats import krippendorff_alpha_ordinal, mean_ci, wilson

DIMS = ["human_likeness_1to5", "persona_consistency_1to5", "appropriateness_1to5"]


def main():
    hum = EVAL / "human"
    key = json.loads((hum / "persona_rating_KEY_do_not_share_with_raters.json").read_text(encoding="utf-8"))
    ratings = defaultdict(dict)  # item -> rater -> row
    files = sorted((hum / "ratings").glob("*.csv"))
    for fp in files:
        with open(fp, encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                if row.get(DIMS[0]):
                    ratings[row["item_id"]][row.get("rater_id") or fp.stem] = row
    out = {"n_raters": len(files), "n_items_rated": len(ratings), "alpha": {}, "by_condition": {}}
    for d in DIMS:
        units = [[float(r[d]) if r.get(d) else None for r in rs.values()] for rs in ratings.values()]
        out["alpha"][d] = krippendorff_alpha_ordinal(units)
    for cond in sorted({v["condition"] for v in key.values()}):
        items = [i for i in ratings if key[i]["condition"] == cond]
        res = {}
        for d in DIMS:
            vals = [sum(float(r[d]) for r in ratings[i].values()) / len(ratings[i]) for i in items]
            res[d] = mean_ci(vals)
        guesses = [r["guess_HUMAN_or_AI"].strip().upper() for i in items for r in ratings[i].values()
                   if r.get("guess_HUMAN_or_AI")]
        res["judged_human"] = wilson(sum(g == "HUMAN" for g in guesses), len(guesses))
        out["by_condition"][cond] = res
    (RESULTS / "human_eval.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
