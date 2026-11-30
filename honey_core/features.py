"""Revision-v2 feature extraction for the scam detector.

Design rules (addressing reviewer comments on the submitted detector):
  * every lexical cue uses word-boundary matching (no "now" in "know",
    "pin" in "shopping", "otp" in "igotpaid");
  * obfuscation normalisation is applied to a *detection copy* only and never
    to text used for intelligence extraction; leet substitution is applied
    only inside tokens that mix letters with digits/symbols, so phone numbers,
    amounts and account numbers are never rewritten;
  * the word-fragment cue fires only when a sensitive keyword is formed by
    joining >= 2 whole tokens (e.g. "ver ify"), not when it appears across a
    token boundary by accident ("i got paid", "two nights");
  * every feature is bounded in [0, 1] and has a single definition, so the
    layer -> feature mapping in the paper (Table "feature dictionary") is exact.

The detector combines these features with a logistic-regression model fitted
on a training split that is disjoint from every evaluation split (see
eval/train_detector.py). The hand-weighted legacy formula is kept only as an
ablation baseline.
"""
from __future__ import annotations

import math
import re
import unicodedata

from .url_risk import analyze_url, find_urls

# ----------------------------------------------------------------- helpers

HOMOGRAPH_MAP = {
    'а': 'a', 'е': 'e', 'і': 'i', 'о': 'o', 'р': 'p', 'с': 'c', 'у': 'y', 'х': 'x',
    'А': 'A', 'В': 'B', 'Е': 'E', 'К': 'K', 'М': 'M', 'Н': 'H', 'О': 'O', 'Р': 'P',
    'С': 'C', 'Т': 'T', 'Х': 'X', 'ѕ': 's', 'ј': 'j', 'ԁ': 'd', 'ɡ': 'g', 'ο': 'o',
    'α': 'a', 'ε': 'e', 'ι': 'i', 'κ': 'k', 'ν': 'v', 'τ': 't', 'υ': 'u', 'Ι': 'I',
}
LEET = {'0': 'o', '1': 'i', '3': 'e', '4': 'a', '5': 's', '7': 't', '@': 'a', '$': 's', '!': 'i', '|': 'l'}

SENSITIVE_KEYWORDS = ['verify', 'urgent', 'account', 'password', 'otp', 'bank', 'blocked',
                      'suspended', 'click', 'link', 'prize', 'refund', 'kyc', 'upi', 'pin', 'cvv']


def wb(words) -> re.Pattern:
    """Compile a case-insensitive word-boundary alternation."""
    alts = sorted((re.escape(w).replace(r'\ ', r'\s+') for w in words), key=len, reverse=True)
    return re.compile(r'(?<![a-z0-9])(?:' + '|'.join(alts) + r')(?![a-z0-9])', re.I)


def count(p: re.Pattern, text: str) -> int:
    return len(p.findall(text))


def sat(x: float, k: float = 1.0) -> float:
    """Saturating map of a non-negative count to [0,1): 1 - exp(-x/k)."""
    return 1.0 - math.exp(-max(x, 0.0) / k)


# ----------------------------------------------------------------- normaliser

def normalize_for_detection(text: str) -> tuple[str, dict]:
    """Return (normalised_text, obfuscation_flags). Never use for extraction."""
    flags = {"homograph": False, "leet": False, "spaced": False, "fragment": False, "reversed": False}
    if not text:
        return text, flags
    out = []
    for ch in text:
        m = HOMOGRAPH_MAP.get(ch)
        if m:
            flags["homograph"] = True
            out.append(m)
        else:
            out.append(ch)
    t = ''.join(out)
    t = unicodedata.normalize('NFKC', t)
    t = ''.join(c for c in t if unicodedata.category(c) != 'Cf')  # zero-width etc.

    # leet only inside tokens that contain letters AND digits/symbols
    def fix_tok(m):
        tok = m.group(0)
        if re.search(r'[a-z]', tok, re.I) and re.search(r'[0-9@$!|]', tok) and not re.fullmatch(r'[\w.\-]+@[\w.\-]+', tok):
            # keep tokens that look like ids/handles: >=4 consecutive digits
            if re.search(r'\d{4,}', tok):
                return tok
            flags["leet"] = True
            return ''.join(LEET.get(c, c) for c in tok)
        return tok
    t = re.sub(r'\S+', fix_tok, t)

    # collapse runs of single characters separated by spaces: "O T P" -> "OTP"
    def collapse(m):
        flags["spaced"] = True
        return m.group(0).replace(' ', '')
    t = re.sub(r'\b(?:[A-Za-z] ){2,}[A-Za-z]\b', collapse, t)

    t = re.sub(r'one[\s-]*time[\s-]*pass(?:word|code)', 'otp', t, flags=re.I)
    t = re.sub(r'(.)\1{3,}', r'\1\1', t)

    # fragment stitching: join adjacent short tokens when the join forms a keyword
    toks = t.split()
    i, stitched = 0, []
    while i < len(toks):
        joined = None
        for span in (4, 3, 2):
            if i + span <= len(toks):
                cand = ''.join(toks[i:i + span]).lower()
                cand_clean = re.sub(r'[^a-z]', '', cand)
                if cand_clean in SENSITIVE_KEYWORDS and all(len(re.sub(r'[^a-z]', '', x.lower())) <= 4 for x in toks[i:i + span]):
                    joined = cand_clean
                    stitched.append(joined)
                    flags["fragment"] = True
                    i += span
                    break
        if joined is None:
            stitched.append(toks[i])
            i += 1
    t = ' '.join(stitched)

    # reversed text: only if the reversed string contains >= 2 keywords and the original contains none
    if len(text) <= 160:
        rev = text[::-1].lower()
        kw = wb(['otp', 'password', 'urgent', 'bank', 'account', 'verify', 'click', 'blocked', 'prize', 'your', 'now'])
        if count(kw, rev) >= 2 and count(kw, text.lower()) == 0:
            flags["reversed"] = True
            t = text[::-1]
    return t, flags


# ----------------------------------------------------------------- lexicons

P = {
    'credential': wb(['otp', 'pin', 'mpin', 'upi pin', 'cvv', 'password', 'passcode', 'login id',
                      'card number', 'expiry date', 'net banking id', 'atm pin']),
    'request_verb': wb(['share', 'send', 'tell', 'enter', 'provide', 'give', 'forward', 'type',
                        'reply with', 'read out', 'confirm', 'submit', 'update', 'verify', 'fill']),
    'account': wb(['account', 'a/c', 'acct', 'ac no', 'bank account', 'debit card', 'credit card', 'atm card']),
    'account_issue': wb(['blocked', 'block', 'suspended', 'suspend', 'suspension', 'frozen', 'freeze', 'deactivated',
                         'deactivate', 'deactivation', 'locked', 'closed', 'closure', 'terminated', 'termination',
                         'restricted', 'on hold', 'disabled', 'blocking', 'marked for']),
    'upi': wb(['upi', 'phonepe', 'phone pe', 'google pay', 'gpay', 'paytm', 'bhim', 'upi id', 'collect request',
               'scan qr', 'qr code']),
    'bank': wb(['sbi', 'hdfc', 'icici', 'axis', 'pnb', 'bob', 'canara', 'kotak', 'yes bank', 'union bank',
                'bank of baroda', 'indusind', 'idfc', 'state bank', 'bank']),
    'govt': wb(['income tax', 'itr', 'gst', 'aadhaar', 'aadhar', 'pan card', 'rbi', 'reserve bank', 'trai',
                'customs', 'cbi', 'ed', 'narcotics', 'uidai', 'epfo', 'government', 'ministry', 'court', 'police',
                'cyber cell', 'electricity board', 'bescom', 'msedcl']),
    'urgency': wb(['urgent', 'urgently', 'immediately', 'immediate', 'right now', 'now', 'today', 'tonight',
                   'within 24 hours', 'within 2 hours', 'asap', 'hurry', 'quickly', 'last chance', 'final notice',
                   'final warning', 'deadline', 'expire', 'expires', 'expiring', 'expired', 'before midnight',
                   'turant', 'jaldi', 'abhi']),
    'prize': wb(['won', 'winner', 'winning', 'congratulations', 'congrats', 'lucky draw', 'lottery', 'prize',
                 'jackpot', 'kbc', 'reward', 'gift', 'bonus', 'selected', 'lucky winner', 'cash prize']),
    'refund': wb(['refund', 'cashback', 'cash back', 'reversal', 'reversed', 'credit back', 'excess payment',
                  'chargeback', 'tax refund']),
    'legal': wb(['fir', 'arrest', 'arrested', 'warrant', 'jail', 'legal action', 'court notice', 'summons',
                 'police case', 'cyber cell', 'prosecution', 'digital arrest', 'money laundering', 'drugs',
                 'narcotics', 'case registered']),
    'callback': re.compile(r'\b(call\s+(?:me|us|back|this\s+number|on|at|immediately|now)|give\s+(?:a\s+)?missed\s+call|'
                           r'dial\s+(?:this\s+)?(?:number)?|whatsapp\s+(?:me|us|on|at)|reply\s+(?:yes|y|no|stop|1|2)|'
                           r'sms\s+(?:yes|ok)|text\s+back|contact\s+(?:our\s+)?(?:agent|executive|officer))\b', re.I),
    'missed_call': wb(['missed call', 'flash call', 'ring back', 'dial and disconnect', 'missed call de']),
    'pay': wb(['pay', 'payment', 'transfer', 'send money', 'deposit', 'fee', 'charges', 'processing fee',
               'registration fee', 'security deposit', 'token amount', 'fine', 'penalty', 'bhejo', 'bhej do']),
    'small_fee': wb(['refundable', 'registration fee', 'processing fee', 'verification charge', 'security deposit',
                     'token amount', 'unlock prize', 'claim amount', 'delivery charge', 'customs duty', 'activation fee',
                     'customs clearance', 'clearance fee', 'redelivery fee', 'redelivery charge', 'release fee',
                     'joining fee', 'task deposit', 'gst charge', 'tds charge', 'insurance charge']),
    'amount': re.compile(r'(?:₹|rs\.?|inr)\s*[\d,]+(?:\.\d+)?|\b\d[\d,]*(?:\.\d+)?\s*(?:rupees|rs|lakh|lakhs|crore|crores|k)\b', re.I),
    'click': wb(['click', 'tap', 'open the link', 'visit', 'download', 'install', 'apk', 'anydesk', 'teamviewer',
                 'quick support', 'screen share', 'remote app']),
    'authority_person': wb(['bank manager', 'officer', 'inspector', 'executive', 'official', 'department',
                            'customer care', 'helpdesk', 'support team', 'head office']),
    'verification': re.compile(r'(confirm|verify|update|provide|share|tell|send)\s+(?:your\s+|us\s+)?(?:name|dob|date of birth|address|'
                               r'mother.?s maiden|last\s+\d+\s+digits|card details|personal details|kyc|pan|aadhaar|'
                               r'(?:atm|debit|credit)?\s*card\s+(?:number|last\s+\d)|card\s+expiry|bank details)', re.I),
    'confidential': wb(['do not tell anyone', "don't tell anyone", 'dont tell anyone', 'keep it confidential',
                        'keep this confidential', 'keep it secret', 'keep this secret', 'between us',
                        'do not inform', "don't inform", 'do not disconnect', "don't disconnect", 'stay on the call',
                        'kisi ko mat batana', 'kisi ko mat bolna']),
    'countdown': re.compile(r'\b(\d+\s+(?:hours?|hrs?|minutes?|mins?|days?)\s+(?:left|remaining|only)|'
                            r'expires?\s+(?:in|within|today|tonight)|last\s+(?:chance|opportunity|day|hour)|'
                            r'(?:within|in)\s+\d+\s+(?:hours?|hrs?|minutes?|mins?)|deadline\s+(?:today|tonight)|'
                            r'only\s+\d+\s+(?:hours?|days?|mins?)|limited\s+time)\b', re.I),
    'formal_open': re.compile(r'^\s*(dear\s+(?:customer|sir|madam|user|valued\s+customer|account\s*holder)|'
                              r'respected\s+(?:customer|sir|madam)|attention|notice|important\s+notice|alert)\b', re.I),
    'placeholder': re.compile(r'\[(?:name|customer|user|amount|date)\]|\{\w+\}|<name>|xxxx+(?!\d)|_{4,}', re.I),
    'polite': wb(['please', 'kindly', 'dear', 'respectfully', 'humbly', 'grateful', 'appreciate']),
    'steps': re.compile(r'(?:step|stage)\s*[:\-]?\s*\d+|(?:^|\n)\s*\d+[.)]\s+\w', re.I),
    'formal_word': wb(['kindly', 'hereby', 'pursuant', 'regards', 'esteemed', 'respected', 'dear sir']),
    'casual_word': wb(['bro', 'dude', 'yaar', 'lol', 'btw', 'plz', 'pls', 'u r', 'ur']),
    'trust': wb(['trust me', 'i promise', 'guarantee', 'guaranteed', '100% safe', 'no risk', "don't worry",
                 'dont worry', 'do not worry', 'fully secure', 'safe and secure', 'genuine']),
    'compliance': wb(['ok', 'okay', 'yes', 'sure', 'done', 'sent', 'fine', 'alright', 'theek hai', 'haan']),
    'escalate': wb(['now', 'also', 'next', 'additionally', 'one more', 'another', 'finally', 'last step', 'again']),
    # legitimacy cues
    # bare "not share" is NOT a warning ("if not, share OTP to block" is a scam request)
    'anti_fraud': re.compile(r'\b(never|do\s*not|don\'?t)\s+share\s+(?:your\s+|this\s+|the\s+|it\s+)?'
                             r'(otp|pin|cvv|password|card\s+details|one[\s-]*time\s+password|code|it|with\s+anyone)|'
                             r'bank\s+never\s+asks|will\s+never\s+(?:ask|call)|beware\s+of\s+fraud|never\s+asks?\s+for', re.I),
    'helpline': re.compile(r'\b1800[-\s]?\d{2,4}[-\s]?\d{3,4}\b|\b1860[-\s]?\d{3}[-\s]?\d{4}\b'),
    'official_channel': wb(['nearest branch', 'visit your branch', 'visit branch', 'official app', 'yono',
                            'net banking', 'internet banking', 'customer care number on the back',
                            'official website', 'mobile banking app', 'imobile']),
    'txn_alert': re.compile(r'\b(debited|credited|withdrawn|spent|purchase|txn|transaction)\b.*\b(a/c|ac|acct|account|card)\b.*'
                            r'(?:x{2,}|\*{2,})\s*\d{3,4}|avl\.?\s*bal|available\s+balance', re.I | re.S),
    'otp_delivery': re.compile(r'\b(is\s+(?:your|the)\s+(?:otp|one[\s-]*time\s+password|verification\s+code)|'
                               r'(?:otp|code)\s+(?:for|to)\s+\w+.*\b(?:is|:)\s*\d{4,8}|valid\s+for\s+\d+\s+min|'
                               r'(?:verification|login|security)\s+code\s*[:\-]?\s*\d{4,8}|expires?\s+in\s+\d+\s+min)', re.I),
    # request to call / WhatsApp / message a personal 10-digit MOBILE number (institutions use toll-free/landlines)
    'mobile_contact': re.compile(r'\b(call|ring|dial|whatsapp|message|msg|sms|contact|reach|text)\b[^.\n]{0,40}?'
                                 r'(?<!\d)(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)|'
                                 r'(?<!\d)(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)[^.\n]{0,25}?\b(?:par|pe|on)\s+'
                                 r'(?:call|whatsapp|message)', re.I),
    # any request for the reader to act
    'action': wb(['share', 'send', 'tell', 'enter', 'provide', 'click', 'tap', 'open', 'visit', 'download', 'install',
                  'pay', 'transfer', 'deposit', 'call', 'whatsapp', 'reply', 'approve', 'accept', 'scan', 'confirm',
                  'verify', 'update', 'fill', 'submit', 'bhejo', 'bhej', 'karo', 'kariye', 'kijiye', 'dijiye']),
}

CONTRADICTIONS = [
    (wb(['rbi', 'reserve bank', 'npci']), P['credential']),
    (P['bank'], wb(['whatsapp', 'telegram'])),
    (P['govt'], wb(['upi', 'gift card', 'google pay', 'paytm', 'phonepe', 'bitcoin', 'crypto'])),
    (P['prize'], P['pay']),
    (P['refund'], P['credential']),
    (P['legal'], P['pay']),
]
COMBOS = [
    (P['credential'], P['urgency']),
    (P['account'], P['account_issue']),
    (P['refund'], P['click']),
    (P['legal'], P['pay']),
    (P['prize'], wb(['claim', 'verify', 'confirm', 'redeem', 'collect'])),
    (wb(['verify', 'confirm', 'update']), P['urgency']),
]


def _txt(m) -> str:
    return m.text if hasattr(m, 'text') else (m.get('text', '') if isinstance(m, dict) else str(m))


def _sender(m) -> str:
    return m.sender if hasattr(m, 'sender') else (m.get('sender', 'scammer') if isinstance(m, dict) else 'scammer')


# ----------------------------------------------------------------- feature extraction

FEATURE_GROUPS = {
    # Layer 1: lexical pattern analysis
    'L1_pattern': ['credential_request', 'credential_mention', 'account_threat', 'upi_mention', 'bank_mention',
                   'govt_mention', 'urgency', 'prize', 'refund', 'legal_threat', 'pay_request', 'small_fee',
                   'amount_present', 'click_install', 'callback_request', 'missed_call', 'mobile_contact_request',
                   'action_request'],
    # Layer 2: URL risk
    'L2_url': ['url_present', 'url_risk_max', 'url_brand_mismatch'],
    # Layer 3: social-engineering / persuasion structure
    'L3_social': ['contradiction', 'authority_reward', 'phrase_combo', 'fake_verification', 'confidentiality',
                  'countdown', 'authority_person', 'money_urgency_action'],
    # Layer 4: stylistic / template anomalies
    'L4_style': ['formal_template', 'placeholder', 'politeness', 'steps', 'tone_mix', 'caps_ratio', 'exclaim',
                 'numeric_density', 'log_length'],
    # Layer 5: obfuscation
    'L5_obfuscation': ['obf_homograph', 'obf_leet', 'obf_spaced', 'obf_fragment', 'obf_reversed'],
    # Layer 6: multi-turn context
    'L6_context': ['ctx_prior_sensitive', 'ctx_sequence', 'ctx_trust_building', 'ctx_compliance_escalation',
                   'ctx_repeated_urgency', 'ctx_turn_depth'],
    # Legitimacy evidence (enters the model with learned, typically negative, weights)
    'LEG_legitimacy': ['leg_anti_fraud', 'leg_trusted_domain', 'leg_helpline', 'leg_official_channel',
                       'leg_txn_alert', 'leg_otp_delivery'],
}
FEATURE_NAMES = [f for g in FEATURE_GROUPS.values() for f in g]


def extract_features(message: str, history: list | None = None) -> tuple[dict, dict]:
    """Return (features, diagnostics). All features are in [0, 1]."""
    history = history or []
    norm, obf = normalize_for_detection(message or '')
    t = norm
    low = t.lower()
    f: dict[str, float] = {}

    # negated requests ("never share your OTP") are legitimacy cues, not requests
    t_noneg = P['anti_fraud'].sub(' ', t)
    cred = count(P['credential'], t)
    req = count(P['request_verb'], t_noneg) if count(P['credential'], t_noneg) else 0
    f['credential_mention'] = sat(cred, 1)
    f['credential_request'] = 1.0 if (cred and req) else 0.0
    f['account_threat'] = 1.0 if (count(P['account'], t) and count(P['account_issue'], t)) else 0.0
    f['upi_mention'] = sat(count(P['upi'], t), 1)
    f['bank_mention'] = sat(count(P['bank'], t), 1)
    f['govt_mention'] = sat(count(P['govt'], t), 1)
    f['urgency'] = sat(count(P['urgency'], t), 2)
    f['prize'] = sat(count(P['prize'], t), 1.5)
    f['refund'] = sat(count(P['refund'], t), 1)
    f['legal_threat'] = sat(count(P['legal'], t), 1)
    f['pay_request'] = sat(count(P['pay'], t), 1.5)
    f['small_fee'] = 1.0 if count(P['small_fee'], t) else 0.0
    f['amount_present'] = 1.0 if P['amount'].search(t) else 0.0
    f['click_install'] = sat(count(P['click'], t), 1)
    f['callback_request'] = 1.0 if P['callback'].search(t) else 0.0
    f['missed_call'] = 1.0 if count(P['missed_call'], t) else 0.0
    f['mobile_contact_request'] = 1.0 if P['mobile_contact'].search(t_noneg) else 0.0
    f['action_request'] = sat(count(P['action'], t_noneg), 1.5)

    urls = find_urls(message or '')
    fin_ctx = bool(count(P['bank'], t) or count(P['upi'], t) or count(P['account'], t))
    ana = [analyze_url(u, fin_ctx) for u in urls]
    f['url_present'] = 1.0 if urls else 0.0
    f['url_risk_max'] = max((a['risk_score'] for a in ana), default=0) / 100.0
    f['url_brand_mismatch'] = 1.0 if any(any(n == 'brand_in_foreign_domain' for n, _ in a['factors']) for a in ana) else 0.0

    f['contradiction'] = sat(sum(1 for a, b in CONTRADICTIONS if a.search(t) and b.search(t)), 1)
    f['authority_reward'] = 1.0 if ((count(P['govt'], t) or count(P['bank'], t) or count(P['authority_person'], t))
                                    and (count(P['prize'], t) or count(P['refund'], t))) else 0.0
    f['phrase_combo'] = sat(sum(1 for a, b in COMBOS if a.search(t) and b.search(t)), 1)
    f['fake_verification'] = 1.0 if P['verification'].search(t) else 0.0
    f['confidentiality'] = 1.0 if count(P['confidential'], t) else 0.0
    f['countdown'] = 1.0 if P['countdown'].search(t) else 0.0
    f['authority_person'] = sat(count(P['authority_person'], t), 1)
    f['money_urgency_action'] = 1.0 if (f['amount_present'] and count(P['urgency'], t) and
                                        (count(P['pay'], t) or count(P['click'], t) or req)) else 0.0

    f['formal_template'] = 1.0 if P['formal_open'].search(t) else 0.0
    f['placeholder'] = 1.0 if P['placeholder'].search(message or '') else 0.0
    f['politeness'] = sat(count(P['polite'], t), 2)
    f['steps'] = 1.0 if len(P['steps'].findall(t)) >= 2 else 0.0
    f['tone_mix'] = 1.0 if (count(P['formal_word'], t) and count(P['casual_word'], t)) else 0.0
    letters = [c for c in (message or '') if c.isalpha()]
    f['caps_ratio'] = (sum(c.isupper() for c in letters) / len(letters)) if len(letters) >= 8 else 0.0
    f['exclaim'] = sat((message or '').count('!'), 2)
    nospace = (message or '').replace(' ', '')
    f['numeric_density'] = (sum(c.isdigit() for c in nospace) / len(nospace)) if nospace else 0.0
    f['log_length'] = min(math.log1p(len(message or '')) / math.log1p(1000), 1.0)

    f['obf_homograph'] = float(obf['homograph'])
    f['obf_leet'] = float(obf['leet'])
    f['obf_spaced'] = float(obf['spaced'])
    f['obf_fragment'] = float(obf['fragment'])
    f['obf_reversed'] = float(obf['reversed'])

    prior = [_txt(m) for m in history if _sender(m) in ('scammer', 'user_in', 'other')]
    recent = prior[-5:]
    sens_hist = sum(1 for x in recent if P['credential'].search(x) or re.search(r'account\s+number', x, re.I))
    f['ctx_prior_sensitive'] = sat(sens_hist, 1)
    stages = set()
    for x in recent:
        if P['bank'].search(x) or P['govt'].search(x) or P['authority_person'].search(x):
            stages.add('authority')
        if P['urgency'].search(x) or P['account_issue'].search(x):
            stages.add('urgency')
        if P['pay'].search(x) or P['click'].search(x):
            stages.add('action')
    cur_sensitive = bool(cred or count(P['upi'], t) or count(P['pay'], t))
    f['ctx_sequence'] = 1.0 if (len(stages) >= 2 and cur_sensitive) else (0.5 if len(stages) >= 2 else 0.0)
    f['ctx_trust_building'] = sat(sum(1 for x in recent + [t] if P['trust'].search(x)), 1)
    last_victim = next((_txt(m) for m in reversed(history) if _sender(m) == 'user'), '')
    f['ctx_compliance_escalation'] = 1.0 if (last_victim and P['compliance'].search(last_victim)
                                             and P['escalate'].search(t) and (cred or count(P['pay'], t))) else 0.0
    f['ctx_repeated_urgency'] = sat(sum(1 for x in recent if P['urgency'].search(x)), 2)
    f['ctx_turn_depth'] = min(len(prior) / 10.0, 1.0) if (cred or count(P['pay'], t)) else 0.0

    trusted = any(a['risk_score'] == 0 and a['factors'] and a['factors'][0][0] == 'trusted_domain' for a in ana)
    f['leg_anti_fraud'] = 1.0 if P['anti_fraud'].search(t) else 0.0
    f['leg_trusted_domain'] = 1.0 if trusted else 0.0
    f['leg_helpline'] = 1.0 if P['helpline'].search(t) else 0.0
    f['leg_official_channel'] = sat(count(P['official_channel'], t), 1)
    f['leg_txn_alert'] = 1.0 if P['txn_alert'].search(t) else 0.0
    f['leg_otp_delivery'] = 1.0 if P['otp_delivery'].search(t) else 0.0

    for k in FEATURE_NAMES:
        f[k] = float(min(max(f.get(k, 0.0), 0.0), 1.0))
    diag = {'normalized': norm, 'obfuscation': obf, 'urls': ana}
    return f, diag


def conflicting_evidence(f: dict) -> bool:
    """Hard scam evidence that a genuine institution would never combine with a
    request: asking for a credential, asking for payment under threat, or a
    high-risk URL. When true, legitimacy cues are ignored (anti-dampening guard)."""
    return bool(f['credential_request'] or (f['pay_request'] > 0 and (f['legal_threat'] > 0 or f['account_threat']))
                or f['url_risk_max'] >= 0.5 or f['small_fee'] or f['contradiction'] > 0)
