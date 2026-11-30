"""Baseline detectors evaluated on exactly the same data as AHS.

B-KW    keyword filter: flags a message containing any term of a fixed list of
        28 scam keywords (word-boundary match) -- the "static filter" of the
        related-work comparison.
B-LEG   the detector exactly as submitted (frozen copy in eval/legacy_v1,
        hand-set weights, threshold 0.40).
B-L1    single-layer version of AHS: logistic regression on the Layer-1
        lexical features only.
B-TFIDF word(1-2)+char(3-5) TF-IDF + logistic regression, fitted on the same
        training split, threshold chosen on the validation split.
B-ZS-*  zero-shot LLM classifiers (same prompt for every model).
"""
from __future__ import annotations

import asyncio
import re

import numpy as np
from scipy.sparse import hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from eval.common import gather_limited
from eval.llm_cache import LLMCache
from honey_core.llm_client import LLMClient

KEYWORDS = ['otp', 'pin', 'cvv', 'password', 'kyc', 'blocked', 'suspended', 'verify', 'urgent', 'winner', 'won',
            'prize', 'lottery', 'refund', 'cashback', 'click', 'link', 'upi', 'account', 'bank', 'claim', 'reward',
            'expire', 'arrest', 'police', 'fee', 'anydesk', 'congratulations']
KW_RE = re.compile(r'(?<![a-z0-9])(' + '|'.join(KEYWORDS) + r')(?![a-z0-9])', re.I)


def keyword_baseline(texts):
    return [1.0 if KW_RE.search(t) else 0.0 for t in texts]


class TfidfLR:
    def __init__(self):
        self.w = TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True, lowercase=True)
        self.c = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=2, sublinear_tf=True)
        self.m = None
        self.tau = 0.5

    def _X(self, texts, fit=False):
        if fit:
            return hstack([self.w.fit_transform(texts), self.c.fit_transform(texts)]).tocsr()
        return hstack([self.w.transform(texts), self.c.transform(texts)]).tocsr()

    def fit(self, texts, y, val_texts, val_y):
        X = self._X(texts, fit=True)
        self.m = LogisticRegression(C=3.0, max_iter=5000, class_weight="balanced").fit(X, y)
        pv = self.score(val_texts)
        self.tau = best_threshold(pv, val_y)
        return self

    def score(self, texts):
        return list(self.m.predict_proba(self._X(texts))[:, 1])


def best_threshold(scores, y):
    scores, y = np.asarray(scores), np.asarray(y)
    best = (-1, 0.5)
    for tau in np.round(np.arange(0.05, 0.96, 0.01), 2):
        yh = scores >= tau
        tp = int((yh & (y == 1)).sum()); fp = int((yh & (y == 0)).sum()); fn = int((~yh & (y == 1)).sum())
        f1 = 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else 0
        if f1 >= best[0]:
            best = (f1, float(tau))
    return best[1]


ZS_SYSTEM = ("You are a fraud-detection classifier for SMS and chat messages received in India. "
             "Decide whether the message is a SCAM (fraud, phishing, social engineering, or an attempt to obtain "
             "money, credentials or personal data under false pretences) or LEGIT (genuine, including marketing "
             "and genuine bank/OTP alerts). Answer with exactly one word: SCAM or LEGIT.")


async def zero_shot(model: str, texts: list[str], limit=8):
    cache = LLMCache("zeroshot")
    client = LLMClient(model=model, timeout=120, max_retries=3)

    async def one(t):
        k = cache.key("zs-v1", model, t)
        hit = cache.get(k)
        if hit:
            return hit["score"]
        r = await client.achat([{"role": "system", "content": ZS_SYSTEM}, {"role": "user", "content": t}],
                               temperature=0.0, max_tokens=8)
        out = (r.text or "").strip().upper()
        score = 1.0 if out.startswith("SCAM") else (0.0 if out.startswith("LEGIT") else None)
        if r.ok and score is not None:
            cache.put(k, {"model": model, "out": out, "score": score, "latency_ms": r.latency_ms})
        return score
    return await gather_limited([one(t) for t in texts], limit=limit)
