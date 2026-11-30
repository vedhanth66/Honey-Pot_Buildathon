"""URL risk analysis (revision v2).

The submitted version assigned a constant risk of 70 to every URL. This module
implements the factor-based analysis described in the paper with a single,
explicit sign convention: every factor ADDS non-negative risk points, the sum
is capped at 100, and higher means more dangerous. Trusted official domains
short-circuit to 0.

Factor table (points are added, then capped at 100):
    plain HTTP (no TLS)                         +20
    suspicious TLD (.tk .ml .ga .cf .gq .xyz
        .top .click .buzz .rest .icu .live ...) +25
    raw IP address as host                      +30
    punycode (xn--) or non-ASCII/homograph host +35
    brand name in a non-brand registered domain +40
    sensitive keyword in host (verify, kyc, pay, ...) +15
    known URL shortener                         +20
    sensitive keyword in path/query             +10 each (max +20)
    more than two hyphens in host               +10
    host longer than 30 characters              +10
    deep sub-domain nesting (> 3 labels)        +10
Thresholds: low < 30 <= medium < 50 <= high < 70 <= critical.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

SUSPICIOUS_TLDS = {
    "tk", "ml", "ga", "cf", "gq", "xyz", "top", "click", "buzz", "rest", "icu",
    "live", "online", "site", "club", "work", "loan", "win", "bid", "monster",
    "cyou", "sbs", "cfd", "lol", "shop", "info", "support",
}
SHORTENERS = {
    "bit.ly", "bit.do", "tinyurl.com", "goo.gl", "t.co", "ow.ly", "is.gd",
    "cutt.ly", "rb.gy", "shorturl.at", "tiny.cc", "smsg.io", "s.id", "rebrand.ly",
    "v.gd", "t.ly", "lnkd.in",
}
TRUSTED_DOMAINS = {
    "sbi.co.in", "onlinesbi.sbi", "icicibank.com", "hdfcbank.com", "axisbank.com",
    "pnbindia.in", "bankofbaroda.in", "canarabank.com", "kotak.com", "rbi.org.in",
    "npci.org.in", "incometax.gov.in", "uidai.gov.in", "india.gov.in",
    "cybercrime.gov.in", "digilocker.gov.in", "irctc.co.in", "amazon.in",
    "flipkart.com", "paytm.com", "phonepe.com", "airtel.in", "jio.com",
}
BRANDS = [
    "sbi", "hdfc", "icici", "axis", "kotak", "pnb", "canara", "paytm", "phonepe",
    "gpay", "googlepay", "amazon", "flipkart", "rbi", "npci", "uidai", "aadhaar",
    "incometax", "irctc", "airtel", "jio", "bsnl", "indiapost", "fedex", "dhl",
]
PATH_KEYWORDS = ["verify", "update", "kyc", "login", "secure", "account", "refund",
                 "claim", "reward", "otp", "unlock", "confirm", "urgent", "bank"]

URL_RE = re.compile(
    r"(?:(?:https?://)|(?:www\.))[^\s<>\"']+"
    r"|\b(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2,24})(?:/[^\s<>\"']*)?",
    re.IGNORECASE,
)


def _registered_domain(host: str) -> str:
    parts = host.split(".")
    if len(parts) >= 3 and parts[-2] in {"co", "gov", "org", "net", "ac", "nic"} and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def analyze_url(url: str, financial_context: bool = False) -> dict:
    raw = url.strip().rstrip(".,;:!?)\"'")
    to_parse = raw if re.match(r"^[a-z]+://", raw, re.I) else "http://" + raw
    p = urlparse(to_parse)
    host = (p.hostname or "").lower()
    path = (p.path or "") + ("?" + p.query if p.query else "")
    has_scheme = bool(re.match(r"^https?://", raw, re.I))
    factors: list[tuple[str, int]] = []

    reg = _registered_domain(host)
    if reg in TRUSTED_DOMAINS or host in TRUSTED_DOMAINS:
        return {"url": raw, "host": host, "risk_score": 0, "threat_level": "low",
                "factors": [("trusted_domain", 0)], "is_suspicious": False}

    if has_scheme and raw.lower().startswith("http://"):
        factors.append(("plain_http", 20))
    elif not has_scheme and financial_context:
        factors.append(("no_tls_scheme_financial", 10))
    tld = host.rsplit(".", 1)[-1] if "." in host else ""
    if tld in SUSPICIOUS_TLDS:
        factors.append(("suspicious_tld", 25))
    if re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", host):
        factors.append(("ip_host", 30))
    if "xn--" in host or any(ord(c) > 127 for c in (p.netloc or raw.split("/")[0])):
        factors.append(("punycode_or_homograph", 35))
    brand_hits = [b for b in BRANDS if b in host.replace("-", "").replace(".", "")]
    if brand_hits and reg not in TRUSTED_DOMAINS:
        factors.append(("brand_in_foreign_domain", 40))
    flat = host.replace("-", "").replace(".", "")
    if any(k in flat for k in PATH_KEYWORDS + ["pay", "help", "care", "support", "offer", "redeliver"]):
        factors.append(("sensitive_keyword_in_host", 15))
    if reg in SHORTENERS or host in SHORTENERS:
        factors.append(("url_shortener", 20))
    kw = [k for k in PATH_KEYWORDS if k in path.lower()]
    if kw:
        factors.append(("sensitive_path_keywords", min(10 * len(kw), 20)))
    if host.count("-") > 2:
        factors.append(("many_hyphens", 10))
    if len(host) > 30:
        factors.append(("long_host", 10))
    if host.count(".") >= 3:
        factors.append(("deep_subdomains", 10))

    score = min(sum(v for _, v in factors), 100)
    level = ("critical" if score >= 70 else "high" if score >= 50 else
             "medium" if score >= 30 else "low")
    return {"url": raw, "host": host, "risk_score": score, "threat_level": level,
            "factors": factors, "is_suspicious": score >= 30}


def find_urls(text: str) -> list[str]:
    out = []
    for m in URL_RE.finditer(text or ""):
        # strip trailing punctuation and Markdown/chat formatting (**, __, `, ], >)
        u = m.group(0).rstrip(".,;:!?)\"'*_`]>")
        # reject e-mail addresses and amounts like Rs.500 / 1.5
        start = m.start()
        if start > 0 and text[start - 1] == "@":
            continue
        if "@" in u.split("/")[0]:
            continue
        if re.fullmatch(r"(?:rs|inr)\.?\d.*", u, re.I) or re.fullmatch(r"[\d.]+", u):
            continue
        host = u.split("//")[-1].split("/")[0].lower()
        tld = host.rsplit(".", 1)[-1]
        if not re.match(r"^(https?://|www\.)", u, re.I):
            # bare domains must end with a real-looking TLD to avoid "a.m" or "e.g"
            if len(tld) < 2 or tld in {"m", "g", "e", "i"} or host.count(".") < 1:
                continue
            if tld not in SUSPICIOUS_TLDS and tld not in {
                "com", "in", "net", "org", "co", "io", "me", "ly", "do", "gl", "at", "cc",
                "id", "gd", "be", "us", "uk", "info", "biz", "app", "link", "page", "sbi"}:
                continue
        out.append(u)
    return list(dict.fromkeys(out))
