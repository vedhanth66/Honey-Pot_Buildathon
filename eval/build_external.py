"""Build the external (out-of-distribution) evaluation set from public corpora.

Sources (downloaded unmodified into eval/data/external/):
  * Mishra & Soni (2022), "SMS Phishing Dataset for Machine Learning and Pattern
    Recognition", Mendeley Data, doi:10.17632/f45bkkt8pr.1  (ham / spam / smishing)
  * Almeida, Gomez Hidalgo & Yamakami (2011), UCI SMS Spam Collection (ham / spam)

Labels used:
  smishing -> 1 (fraud);  ham -> 0 (legitimate);  spam -> kept separately as
  "spam" (unsolicited commercial messages are not necessarily fraud, so they are
  reported as a flag-rate, never mixed into precision/recall).
Exact and whitespace/punctuation-normalised duplicates are removed across both
corpora (the Mishra corpus re-uses many UCI ham messages).
None of these messages is used for training, threshold selection or design.
"""
from __future__ import annotations

import csv
import collections

from eval.common import DATA, PROC, write_jsonl, norm_text, sha

EXT = DATA / "external"


def load_mishra():
    rows = []
    with open(EXT / "mishra_smishing/x/Dataset_5971.csv", encoding="utf-8", errors="replace") as f:
        for r in csv.DictReader(f):
            lab = r["LABEL"].strip().lower()
            rows.append(("mishra2022", lab, r["TEXT"].replace("�", "").strip()))
    return rows


def load_uci():
    rows = []
    with open(EXT / "uci_sms/x/SMSSpamCollection", encoding="utf-8", errors="replace") as f:
        for line in f:
            lab, text = line.rstrip("\n").split("\t", 1)
            rows.append(("uci2011", lab.strip().lower(), text.strip()))
    return rows


def main():
    seen = {}
    conflicts = 0
    for src, lab, text in load_mishra() + load_uci():
        if not text:
            continue
        k = norm_text(text)
        if not k:
            continue
        if k in seen:
            prev = seen[k]
            if prev["label_raw"] != lab:
                if src == "uci2011" and "mishra2022" in prev["sources"]:
                    # Mishra & Soni re-annotated UCI spam into spam vs smishing: keep the finer label
                    pass
                else:
                    conflicts += 1
                    prev["label_conflict"] = True
            prev["sources"] = sorted(set(prev["sources"] + [src]))
            continue
        seen[k] = dict(id=f"ext-{sha(k)}", text=text, label_raw=lab, sources=[src], language="en",
                       label_conflict=False)
    rows = [r for r in seen.values() if not r["label_conflict"]]
    for r in rows:
        r["label"] = 1 if r["label_raw"] == "smishing" else (0 if r["label_raw"] == "ham" else "spam")
        r["split"] = "external"
        r["source"] = "+".join(r["sources"])
    write_jsonl(PROC / "external.jsonl", rows)
    c = collections.Counter(str(r["label"]) for r in rows)
    print(f"external: {len(rows)} unique messages {dict(c)}; dropped {conflicts} label-conflicting duplicates")


if __name__ == "__main__":
    main()
