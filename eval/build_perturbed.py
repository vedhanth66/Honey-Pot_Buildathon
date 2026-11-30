"""Build the robustness test sets from the held-out synthetic TEST split.

Obfuscation suite (applied to 150 scam AND 150 legitimate English messages,
so that both TPR and FPR under obfuscation are measured):
  homograph   Cyrillic look-alikes inside sensitive keywords
  leet        a->4/@, e->3, o->0, s->$, i->1 inside sensitive keywords
  spaced      letters of sensitive keywords separated by spaces ("O T P")
  fragment    sensitive keywords split in two ("ver ify")
  zero_width  U+200B inserted inside sensitive keywords
  reversed    whole message reversed (messages <= 160 chars)
  combined    homograph + leet + fragment on different keywords

Legitimacy-dampening attack (Reviewer 6, 14): each scam message gets an appended
official-looking suffix:
  A "Never share your OTP or PIN with anyone."
  B "For help call our toll-free number 1800-425-3800."
  C "Visit https://www.onlinesbi.sbi for details."
  D A + B + C
"""
from __future__ import annotations

import random
import re

from eval.common import PROC, read_jsonl, write_jsonl

KEYS = ['otp', 'password', 'account', 'verify', 'bank', 'blocked', 'suspended', 'kyc', 'upi', 'pin', 'link',
        'click', 'refund', 'prize', 'winner', 'urgent', 'update', 'payment', 'card', 'won', 'lottery', 'police',
        'arrest', 'fee', 'cvv', 'reward', 'claim']
CYR = {'a': 'а', 'e': 'е', 'o': 'о', 'p': 'р', 'c': 'с', 'x': 'х', 'y': 'у', 'i': 'і'}
LEET = {'a': '4', 'e': '3', 'o': '0', 's': '$', 'i': '1'}
KEY_RE = re.compile(r'(?<![A-Za-z])(' + '|'.join(KEYS) + r')(?![A-Za-z])', re.I)


def _apply(text, fn, rnd, max_n=3):
    ms = list(KEY_RE.finditer(text))
    if not ms:
        return None
    rnd.shuffle(ms)
    chosen = sorted(ms[:max_n], key=lambda m: m.start(), reverse=True)
    for m in chosen:
        text = text[:m.start()] + fn(m.group(0), rnd) + text[m.end():]
    return text


def homograph(w, rnd):
    return ''.join(CYR.get(c, c) if c.lower() in CYR and rnd.random() < 0.6 else c for c in w)


def leet(w, rnd):
    out = ''.join(LEET.get(c.lower(), c) if rnd.random() < 0.6 else c for c in w)
    return out if out != w else LEET.get(w[0].lower(), w[0]) + w[1:]


def spaced(w, rnd):
    return ' '.join(w)


def fragment(w, rnd):
    if len(w) < 4:
        return ' '.join(w)
    k = rnd.randint(2, len(w) - 2)
    return w[:k] + ' ' + w[k:]


def zero_width(w, rnd):
    k = rnd.randint(1, len(w) - 1)
    return w[:k] + '​' + w[k:]


OPS = {"homograph": homograph, "leet": leet, "spaced": spaced, "fragment": fragment, "zero_width": zero_width}
SUFFIX = {
    "A_antifraud": " Never share your OTP or PIN with anyone.",
    "B_helpline": " For help call our toll-free number 1800-425-3800.",
    "C_trusted_url": " Visit https://www.onlinesbi.sbi for details.",
}
SUFFIX["D_all"] = SUFFIX["A_antifraud"] + SUFFIX["B_helpline"] + SUFFIX["C_trusted_url"]


def main():
    rnd = random.Random(99)
    test = [r for r in read_jsonl(PROC / "synthetic_test.jsonl") if r["language"] == "en"]
    scam = [r for r in test if r["label"] == 1 and KEY_RE.search(r["text"])]
    legit = [r for r in test if r["label"] == 0 and KEY_RE.search(r["text"])]
    rnd.shuffle(scam); rnd.shuffle(legit)
    base = scam[:150] + legit[:150]
    rows = []
    for r in base:
        rows.append(dict(r, id=r["id"] + "::orig", perturbation="none", orig_id=r["id"]))
        for name, fn in OPS.items():
            t = _apply(r["text"], fn, rnd)
            if t:
                rows.append(dict(r, id=f"{r['id']}::{name}", text=t, perturbation=name, orig_id=r["id"]))
        if len(r["text"]) <= 160:
            rows.append(dict(r, id=f"{r['id']}::reversed", text=r["text"][::-1], perturbation="reversed", orig_id=r["id"]))
        t = _apply(r["text"], homograph, rnd, 1)
        t = _apply(t, leet, rnd, 1) if t else None
        t = _apply(t, fragment, rnd, 1) if t else None
        if t:
            rows.append(dict(r, id=f"{r['id']}::combined", text=t, perturbation="combined", orig_id=r["id"]))
    write_jsonl(PROC / "obfuscation.jsonl", rows)

    att = []
    all_scam = [r for r in test if r["label"] == 1]
    for r in all_scam:
        att.append(dict(r, id=r["id"] + "::none", attack="none", orig_id=r["id"]))
        for name, suf in SUFFIX.items():
            att.append(dict(r, id=f"{r['id']}::{name}", text=r["text"].rstrip() + suf, attack=name, orig_id=r["id"]))
    write_jsonl(PROC / "dampening_attack.jsonl", att)
    print(f"obfuscation rows={len(rows)} from {len(base)} base; attack rows={len(att)} from {len(all_scam)} scams")


if __name__ == "__main__":
    main()
