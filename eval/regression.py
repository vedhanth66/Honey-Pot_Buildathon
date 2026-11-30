"""Regression / unit tests: the improvement-targeted cases of the original
experimental_test_case.py (39 cases; the submitted manuscript stated 35).

These cases were written to exercise specific rules, so they are reported only
as functional regression tests, never as an estimate of detection performance
(R6-2, R10-6). Both the submitted and the revised detector are run in-process.
"""
from __future__ import annotations

import ast
import json
import logging

logging.disable(logging.WARNING)

from eval.common import ROOT, RESULTS
from honey_core.adv_detector import AdvancedDetector
from schemes import Message


def load_tests():
    src = (ROOT / "experimental_test_case.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "TESTS" for t in node.targets):
            return ast.literal_eval(node.value)
    raise RuntimeError("TESTS not found")


GROUPS = [("Text obfuscation", ["1a", "1b", "1c", "2", "3", "4"]),
          ("Pattern detection", ["5", "6", "7", "8", "9", "10", "11"]),
          ("Social engineering", ["12", "13", "14", "15", "16", "17"]),
          ("Linguistic", ["18", "19", "20", "24", "26", "29"]),
          ("Context intelligence", ["21", "22", "23", "25", "27", "30a", "30b", "30c", "31", "32", "34"]),
          ("False-positive (legitimate)", ["33a", "33b"]),
          ("Integration", ["ALL"])]


def run(detector, t):
    msgs = t.get("msgs") or [t["msg"]]
    hist = []
    res = None
    for i, m in enumerate(msgs):
        res = detector.detect(m, hist, None)
        hist.append(Message(sender="scammer", text=m, timestamp=i))
    return res


def main():
    from eval.legacy_v1.honey_core_v1.adv_detector import AdvancedDetector as V1
    from eval.legacy_v1.honey_core_v1.context_intelligence import ContextIntelligenceAnalyzer as C1
    tests = load_tests()
    dets = {"submitted_v1": V1(C1()), "revised_v2": AdvancedDetector(mode="calibrated"), "ahs_v3": AdvancedDetector(mode="v3")}
    out = {"n_cases": len(tests), "systems": {}}
    for name, d in dets.items():
        rows = []
        for t in tests:
            r = run(d, t)
            pred = bool(r.is_scam) if name != "submitted_v1" else bool(min(r.confidence, 1.0) >= 0.40)
            rows.append({"id": t["id"], "name": t["name"], "expect": t["expect_detect"], "pred": pred,
                         "conf": round(float(r.confidence), 3), "pass": pred == t["expect_detect"]})
        by = {}
        for g, ids in GROUPS:
            rs = [r for r in rows if r["id"] in ids]
            by[g] = {"n": len(rs), "passed": sum(r["pass"] for r in rs)}
        out["systems"][name] = {"passed": sum(r["pass"] for r in rows), "by_group": by, "cases": rows}
        print(f"{name}: {sum(r['pass'] for r in rows)}/{len(rows)} passed;",
              "failed:", [r["id"] for r in rows if not r["pass"]])
    (RESULTS / "regression.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
