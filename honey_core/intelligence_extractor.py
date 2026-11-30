"""Intelligence extraction (revision v2).

Seven entity types are extracted from each incoming (counter-party) message:
bank account numbers, IFSC codes, UPI IDs, Indian phone numbers, e-mail
addresses, URLs and monetary amounts.

Changes vs. the submitted version (kept in eval/legacy_v1 for comparison):
  * bank accounts require an account context cue (a/c, account, acct, khata,
    beneficiary, IFSC) within a 40-character window, and numbers preceded by
    reference/transaction/order/OTP/Aadhaar cues are rejected; 12-digit
    numbers in 4-4-4 grouping (Aadhaar format) are rejected unless an explicit
    account cue is present;
  * UPI IDs must use a known PSP handle (NPCI list subset) or appear next to
    the word "UPI"; addresses with a dotted domain are e-mails, not UPI IDs;
  * phone numbers are Indian mobiles ([6-9] + 9 digits, optional +91/0)
    and are normalised to +91-XXXXXXXXXX; toll-free 1800 numbers are
    reported separately (they are typically legitimate helplines);
  * URLs use the shared URL finder and carry the factor-based risk analysis;
  * extraction always runs on the raw text (never on the leet-normalised
    detection copy), so digits are never rewritten.
"""
from __future__ import annotations

import re
import logging

from .url_risk import find_urls, analyze_url

logger = logging.getLogger(__name__)

PSP_HANDLES = {
    'ybl', 'ibl', 'axl', 'paytm', 'pthdfc', 'ptsbi', 'ptyes', 'ptaxis', 'okhdfcbank', 'okicici', 'oksbi',
    'okaxis', 'apl', 'yapl', 'upi', 'icici', 'sbi', 'hdfcbank', 'axisbank', 'kotak', 'kmbl', 'pnb',
    'barodampay', 'boi', 'cnrb', 'idfcbank', 'idfcfirst', 'indus', 'federal', 'fbl', 'yesbank', 'yesbankltd',
    'unionbankofindia', 'uboi', 'aubank', 'airtel', 'jio', 'freecharge', 'mobikwik', 'ikwik', 'postbank',
    'abfspay', 'waicici', 'wahdfcbank', 'waaxis', 'wasbi', 'superyes', 'naviaxis', 'jupiteraxis', 'slc',
    'fam', 'timecosmos', 'dbs', 'rbl', 'hsbc', 'sc', 'citi', 'citigold', 'dlb', 'kvb', 'tjsb', 'equitas',
    'pockets', 'payzapp', 'amazonpay', 'apay', 'gpay', 'phonepe', 'okbizaxis', 'ezeepay', 'bhim',
}

ACCOUNT_CUE = re.compile(r'\b(a/?c|acc(?:oun)?t|acct|account\s*(?:no|number|num)|khata|beneficiary|bank\s+details|'
                         r'transfer\s+to|deposit\s+(?:in|to)|ifsc)\b', re.I)
REJECT_CUE = re.compile(r'\b(ref(?:erence)?|txn|transaction|utr|order|otp|code|aadhaar|aadhar|uid|pan|'
                        r'ticket|complaint|case|id|tracking|awb|policy|invoice|pnr|cif)\b[\s:#.no-]*$', re.I)
DIGITS = re.compile(r'(?<![\d+])(\d[\d -]{7,22}\d)(?!\d)')
IFSC = re.compile(r'\b([A-Z]{4}0[A-Z0-9]{6})\b')
UPI = re.compile(r'(?<![\w.@-])([a-zA-Z0-9][a-zA-Z0-9._-]{1,63})@([a-zA-Z][a-zA-Z0-9]{1,30})(?![\w@-]|\.[a-zA-Z])')
EMAIL = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b')
PHONE = re.compile(r'(?<![\d])(?:\+?91[\s-]?|0)?([6-9]\d{4}[\s-]?\d{5}|[6-9]\d{2}[\s-]?\d{3}[\s-]?\d{4})(?!\d)')
TOLLFREE = re.compile(r'\b(1800[\s-]?\d{2,4}[\s-]?\d{3,4})\b')
AMOUNT = re.compile(r'(?:₹|\brs\.?|\binr)\s*[\d,]+(?:\.\d+)?(?:\s*(?:lakh|lakhs|crore|crores|k)\b)?|'
                    r'\b\d[\d,]*(?:\.\d+)?\s*(?:rupees|lakh|lakhs|crore|crores)\b', re.I)

SUSPICIOUS_KEYWORDS = ['urgent', 'verify', 'blocked', 'suspended', 'expire', 'update', 'confirm', 'prize', 'won',
                       'lottery', 'refund', 'cashback', 'click', 'link', 'download', 'otp', 'password', 'pin', 'kyc']


def _kw(word, text):
    return re.search(r'(?<![a-z])' + re.escape(word) + r'(?![a-z])', text, re.I) is not None


class IntelligenceExtractor:

    @staticmethod
    def normalize_phone(raw: str) -> str:
        d = re.sub(r'\D', '', raw)
        if len(d) == 12 and d.startswith('91'):
            d = d[2:]
        elif len(d) == 11 and d.startswith('0'):
            d = d[1:]
        return f"+91-{d[-10:]}"

    def extract_entities(self, text: str) -> dict[str, list[str]]:
        text = text or ''
        ent = {k: [] for k in ['bankAccounts', 'ifscCodes', 'upiIds', 'phoneNumbers', 'tollFreeNumbers',
                               'emailAddresses', 'phishingLinks', 'amounts']}
        emails = EMAIL.findall(text)
        ent['emailAddresses'] = [e.lower() for e in emails]
        email_spans = [m.span() for m in EMAIL.finditer(text)]

        for m in UPI.finditer(text):
            if any(a <= m.start() < b for a, b in email_spans):
                continue
            user, handle = m.group(1), m.group(2).lower()
            near = text[max(0, m.start() - 25):m.start()].lower()
            if handle in PSP_HANDLES or 'upi' in near:
                ent['upiIds'].append(f"{user}@{handle}".lower())

        ent['ifscCodes'] = [x.upper() for x in IFSC.findall(text)]

        for m in TOLLFREE.finditer(text):
            ent['tollFreeNumbers'].append(re.sub(r'\D', '', m.group(1)))
        tf_spans = [m.span() for m in TOLLFREE.finditer(text)]

        phone_spans = []
        for m in PHONE.finditer(text):
            if any(a <= m.start() < b for a, b in tf_spans):
                continue
            before = text[max(0, m.start() - 25):m.start()]
            digits = re.sub(r'\D', '', m.group(0))
            # numbers explicitly labelled as ids/references are not phone numbers
            if REJECT_CUE.search(before) and not re.search(r'\b(call|phone|mobile|whatsapp|contact|ph|no\.?)\s*[:\-]?\s*$', before, re.I):
                continue
            # a bare 12-digit "91..." run after an account cue is an account number, not +91 phone
            if len(digits) == 12 and not m.group(0).startswith('+') and ACCOUNT_CUE.search(before):
                continue
            ent['phoneNumbers'].append(self.normalize_phone(m.group(0)))
            phone_spans.append(m.span())

        for m in DIGITS.finditer(text):
            raw = m.group(1)
            d = re.sub(r'\D', '', raw)
            if not (9 <= len(d) <= 18):
                continue
            if any(a <= m.start() < b or a < m.end() <= b for a, b in phone_spans) and len(d) <= 12:
                continue
            before = text[max(0, m.start() - 40):m.start()]
            after = text[m.end():m.end() + 25]
            if REJECT_CUE.search(before[-25:]) and not ACCOUNT_CUE.search(before[-25:]):
                continue
            has_cue = bool(ACCOUNT_CUE.search(before) or ACCOUNT_CUE.search(after))
            if re.fullmatch(r'\d{4}[ -]\d{4}[ -]\d{4}', raw.strip()) and not has_cue:
                continue  # Aadhaar-format
            if has_cue:
                ent['bankAccounts'].append(d)

        for u in find_urls(text):
            ent['phishingLinks'].append(u)
        ent['amounts'] = [a.strip() for a in AMOUNT.findall(text)]
        for k in ent:
            ent[k] = list(dict.fromkeys(ent[k]))
        return ent

    def extract(self, text: str) -> dict:
        """Backwards-compatible output used by the API/session state."""
        ent = self.extract_entities(text)
        fin = bool(re.search(r'bank|upi|account|a/c|kyc|pay', text or '', re.I))
        url_analysis = [analyze_url(u, fin) for u in ent['phishingLinks']]
        return {
            'bankAccounts': ent['bankAccounts'],
            'ifscCodes': ent['ifscCodes'],
            'upiIds': ent['upiIds'],
            'phishingLinks': ent['phishingLinks'],
            'phoneNumbers': ent['phoneNumbers'],
            'tollFreeNumbers': ent['tollFreeNumbers'],
            'emailAddresses': ent['emailAddresses'],
            'amounts': ent['amounts'],
            'suspiciousKeywords': [k for k in SUSPICIOUS_KEYWORDS if _kw(k, text or '')],
            'urlRiskAnalysis': url_analysis,
            'domainRiskScore': max((a['risk_score'] for a in url_analysis), default=0),
        }
