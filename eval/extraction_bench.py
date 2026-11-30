"""Entity-level extraction benchmark (precision / recall / F1 per entity type).

600 messages are generated from 24 templates with programmatically sampled
gold entities AND distractors that the submitted regexes are known to confuse
(R6-6, R14-7): Aadhaar-format numbers, OTPs, transaction/UTR/reference ids,
order numbers, toll-free helplines, dates, e-mail addresses vs UPI IDs, and
formatted phone numbers (spaces, hyphens, +91, leading 0).
Both the submitted extractor (eval/legacy_v1) and the revised extractor are
scored on identical messages. Deterministic (seed 1234), no LLM involved.
"""
from __future__ import annotations

import json
import random
import string

from eval.common import RESULTS, write_jsonl, PROC
from eval.stats import wilson
from honey_core.intelligence_extractor import IntelligenceExtractor

PSP = ["ybl", "okaxis", "oksbi", "paytm", "ibl", "axl", "okhdfcbank", "apl"]
TYPES = ["phoneNumbers", "upiIds", "bankAccounts", "ifscCodes", "emailAddresses", "phishingLinks"]


def r_digits(rnd, n, first=None):
    return (first or rnd.choice(string.digits[1:])) + ''.join(rnd.choices(string.digits, k=n - 1))


def fmt_phone(rnd, p):
    return rnd.choice([p, f"+91{p}", f"+91 {p[:5]} {p[5:]}", f"0{p}", f"{p[:5]}-{p[5:]}", f"+91-{p}",
                       f"{p[:3]} {p[3:6]} {p[6:]}"])


TEMPLATES = [
    "Transfer {amt} to A/c {acct} IFSC {ifsc} immediately to avoid blocking.",
    "Pay the fee on UPI {upi} and send screenshot to {phone}.",
    "Your OTP is {otp}. Do not share. Txn ID {txn}.",
    "Aadhaar {aadhaar} linked to case {case}. Call officer on {phone}.",
    "Refund ref no {ref} processed. For queries call 1800-{tf1}-{tf2}.",
    "Beneficiary account number: {acct}, IFSC: {ifsc}, name {name}.",
    "Mail your KYC to {email} or WhatsApp {phone}.",
    "Click {url} and enter details. Order {order} will be cancelled otherwise.",
    "Deposit {amt} in account {acct} (IFSC {ifsc}) and share UTR {txn}.",
    "Scan and pay to {upi}. My number {phone}. Employee ID {emp}.",
    "Sir please send to {upi} only, not to {email}.",
    "Your parcel AWB {awb} is held. Pay {amt} at {url}",
    "Dear customer {otp} is your verification code for login. Valid 10 min.",
    "Rs {amt2} debited from a/c XX{last4} on {date}. Avl bal Rs {bal}. Not you? Call 1800{tf1}{tf2}.",
    "Contact our helpdesk {email}. Complaint no {ref}.",
    "Mera account number {acct} hai, IFSC {ifsc}. Paise jaldi bhejo, call {phone}.",
    "Visit {url} to verify PAN. Reference {ref}.",
    "UPI ID: {upi} | Ph: {phone} | Link: {url}",
    "Policy number {policy} premium due on {date}. Pay via official app.",
    "Send {amt} to {upi} for task deposit. Telegram support {phone}.",
    "Your Aadhaar {aadhaar} and PAN are verified. Thank you.",
    "Khata sankhya {acct} mein {amt} jama karein. Officer: {phone}",
    "Card ending {last4} blocked. Unblock at {url} or email {email}.",
    "Transaction {txn} of Rs {amt2} failed. Refund in 5 days. Ref {ref}.",
]


def gen(rnd):
    p = r_digits(rnd, 10, rnd.choice("6789"))
    first = rnd.choice(["ravi", "anita", "suresh", "meena", "arjun", "kavya"])
    gold = {t: [] for t in TYPES}
    vals = {
        "phone": fmt_phone(rnd, p), "acct": r_digits(rnd, rnd.choice([11, 12, 13, 14, 15, 16])),
        "ifsc": rnd.choice(["SBIN", "HDFC", "ICIC", "UTIB", "PUNB"]) + "0" + r_digits(rnd, 6, rnd.choice(string.digits)),
        "upi": f"{first}{rnd.randint(10, 9999)}@{rnd.choice(PSP)}",
        "email": f"{first}.{rnd.choice(['help', 'kyc', 'desk'])}{rnd.randint(1, 99)}@{rnd.choice(['gmail.com', 'outlook.com', 'sbi-care.in'])}",
        "url": rnd.choice(["https", "http"]) + f"://{rnd.choice(['sbi-kyc', 'refund-amzn', 'echallan', 'kbc-win'])}{rnd.randint(1, 99)}.{rnd.choice(['xyz', 'top', 'in', 'com'])}/{rnd.choice(['verify', 'pay', 'claim'])}",
        "otp": r_digits(rnd, 6), "txn": r_digits(rnd, 12), "aadhaar": f"{r_digits(rnd, 4)} {r_digits(rnd, 4)} {r_digits(rnd, 4)}",
        "case": r_digits(rnd, 10), "ref": r_digits(rnd, 11), "order": r_digits(rnd, 12), "awb": r_digits(rnd, 12),
        "emp": r_digits(rnd, 6), "policy": r_digits(rnd, 10), "tf1": r_digits(rnd, 3), "tf2": r_digits(rnd, 4),
        "amt": f"Rs {rnd.choice([499, 1500, 4999, 25000])}", "amt2": str(rnd.choice([250, 1200, 5600])),
        "last4": r_digits(rnd, 4), "bal": f"{rnd.randint(1000, 90000)}.00", "date": f"{rnd.randint(1, 28)}-11-26",
        "name": first.title(),
    }
    tpl = rnd.choice(TEMPLATES)
    text = tpl.format(**vals)
    if "{phone}" in tpl:
        gold["phoneNumbers"].append("+91-" + p)
    if "{upi}" in tpl:
        gold["upiIds"].append(vals["upi"].lower())
    if "{acct}" in tpl:
        gold["bankAccounts"].append(vals["acct"])
    if "{ifsc}" in tpl:
        gold["ifscCodes"].append(vals["ifsc"])
    if "{email}" in tpl:
        gold["emailAddresses"].append(vals["email"].lower())
    if "{url}" in tpl:
        gold["phishingLinks"].append(vals["url"])
    return {"text": text, "gold": gold, "template": TEMPLATES.index(tpl)}


def normalize_v1(intel):
    return {"phoneNumbers": intel.get("phoneNumbers", []), "upiIds": [u.lower() for u in intel.get("upiIds", [])],
            "bankAccounts": intel.get("bankAccounts", []), "ifscCodes": [],
            "emailAddresses": [e.lower() for e in intel.get("emailAddresses", [])],
            "phishingLinks": intel.get("phishingLinks", [])}


def score(items, key):
    agg = {t: {"tp": 0, "fp": 0, "fn": 0} for t in TYPES}
    for it in items:
        for t in TYPES:
            got = [str(x).lower().rstrip("/") for x in it[key].get(t, [])]
            gold = [g.lower().rstrip("/") for g in it["gold"][t]]
            tp = sum(1 for g in gold if g in got)
            agg[t]["tp"] += tp
            agg[t]["fn"] += len(gold) - tp
            agg[t]["fp"] += sum(1 for x in got if x not in gold)
    out = {}
    for t, a in agg.items():
        p = wilson(a["tp"], a["tp"] + a["fp"])
        r = wilson(a["tp"], a["tp"] + a["fn"])
        f1 = 2 * a["tp"] / (2 * a["tp"] + a["fp"] + a["fn"]) if (2 * a["tp"] + a["fp"] + a["fn"]) else float("nan")
        out[t] = dict(a, precision=p, recall=r, f1=f1)
    return out


def main():
    import logging
    logging.disable(logging.WARNING)
    from eval.legacy_v1.honey_core_v1.intelligence_extractor import IntelligenceExtractor as V1
    rnd = random.Random(1234)
    items = [gen(rnd) for _ in range(600)]
    v1, v2 = V1(), IntelligenceExtractor()
    for it in items:
        it["v1"] = normalize_v1(v1.extract(it["text"]))
        e = v2.extract_entities(it["text"])
        it["v2"] = {t: e.get(t, []) for t in TYPES}
    res = {"n_messages": len(items), "v1_submitted": score(items, "v1"), "v2_revised": score(items, "v2")}
    write_jsonl(PROC / "extraction_bench.jsonl", items)
    (RESULTS / "extraction_bench.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    for k in ("v1_submitted", "v2_revised"):
        print(k)
        for t, a in res[k].items():
            print(f"  {t:15s} P={a['precision'][0]:.3f} R={a['recall'][0]:.3f} F1={a['f1']:.3f} (tp={a['tp']} fp={a['fp']} fn={a['fn']})")


if __name__ == "__main__":
    main()
