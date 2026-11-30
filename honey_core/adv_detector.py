"""Scam detector (revision v2).

Pipeline, in exact execution order:
  1. normalise a detection copy of the message (features.normalize_for_detection)
  2. compute the bounded feature vector x in [0,1]^d (features.extract_features)
  3. anti-dampening guard: if hard scam evidence is present, legitimacy
     features are set to 0 (a genuine institution never asks for an OTP,
     demands a fee under threat, or links to a high-risk URL)
  4. p = sigmoid(b + w . x)  -- logistic regression fitted on a training split
     disjoint from all evaluation data (eval/train_detector.py); weights are
     loaded from honey_core/detector_weights.json
  5. is_scam = p >= tau, where tau is selected on the validation split only

Because p is the output of a fitted logistic model, it is a calibrated
probability on the training distribution (reliability is reported in the
paper); it is not a sum of hand-set weights.

mode="legacy" reproduces the submitted hand-weighted formula (honey_core/
legacy_detector.py) and is used only as an ablation baseline.
"""
from __future__ import annotations

import json
import re
import math
import os
import logging
from pathlib import Path

from schemes import DetectionResult, ScamCategory

from .features import extract_features, conflicting_evidence, FEATURE_NAMES, FEATURE_GROUPS, P, count
from .legacy_detector import LegacyDetector
from .context_intelligence import ContextIntelligenceAnalyzer

logger = logging.getLogger(__name__)

WEIGHTS_PATH = Path(__file__).with_name("detector_weights.json")

CATEGORY_CUES = [
    (ScamCategory.MISSED_CALL, ['missed_call']),
    (ScamCategory.LOTTERY, ['prize']),
    (ScamCategory.REFUND, ['refund']),
    (ScamCategory.UPI, ['upi_mention']),
    (ScamCategory.KYC, []),
    (ScamCategory.TECH_SUPPORT, []),
    (ScamCategory.PHISHING, ['url_present', 'click_install']),
    (ScamCategory.BANKING, ['account_threat', 'bank_mention', 'credential_mention']),
]


def categorize(text: str, f: dict) -> ScamCategory:
    low = text.lower()
    if f['missed_call']:
        return ScamCategory.MISSED_CALL
    if 'kyc' in low or 'know your customer' in low:
        return ScamCategory.KYC
    if any(k in low for k in ['virus', 'malware', 'anydesk', 'teamviewer', 'tech support', 'hacked', 'remote']):
        return ScamCategory.TECH_SUPPORT
    scores = {
        ScamCategory.LOTTERY: f['prize'] * 1.2,
        ScamCategory.REFUND: f['refund'] * 1.1,
        ScamCategory.UPI: f['upi_mention'],
        ScamCategory.PHISHING: 0.6 * f['url_present'] + 0.4 * f['click_install'],
        ScamCategory.BANKING: max(f['account_threat'], 0.7 * f['bank_mention'], 0.6 * f['credential_mention']),
    }
    best = max(scores.items(), key=lambda kv: kv[1])
    return best[0] if best[1] > 0 else ScamCategory.UNKNOWN


def _threat_level(p: float) -> str:
    return ("active_exploitation" if p >= 0.9 else "critical" if p >= 0.8 else
            "high" if p >= 0.65 else "medium" if p >= 0.5 else "low")


V3_PATH = Path(__file__).with_name("v3_model") / "stack.joblib"
INDIC_SCRIPT = re.compile(r"[ऀ-ॿ஀-௿ఀ-౿ಀ-೿]")


class V3Scorer:
    """AHS-v3 stacked detector (features + TF-IDF + multilingual-e5 embeddings).
    Artefacts are produced by eval/v3_detector.py. Runs fully on CPU and needs
    no translation: the e5 encoder is multilingual."""

    def __init__(self, path=V3_PATH):
        import joblib
        import numpy as np
        from sentence_transformers import SentenceTransformer
        self.np = np
        self.a = joblib.load(path)
        root = Path(__file__).resolve().parents[1]
        self.enc = SentenceTransformer(str(root / self.a["e5_path"]), device="cpu")
        self.enc.max_seq_length = 128

    def score(self, text: str, f: dict) -> float:
        np = self.np
        x = np.array([[f[k] for k in self.a["feature_names"]]])
        e = self.enc.encode(["query: " + text], normalize_embeddings=True)
        b = np.array([self.a["b1"].predict_proba(x)[0, 1], self.a["b2"].score([text])[0],
                      self.a["b3"].predict_proba(e)[0, 1]])
        b = np.clip(b, 1e-4, 1 - 1e-4)
        if INDIC_SCRIPT.search(text):
            # script-aware routing: lexical learners were trained on Latin script, so native
            # Indic-script input is scored by the multilingual encoder alone, rescaled so that
            # its own validation threshold maps onto the stack threshold
            t_e5, tau = self.a["base_tau"][2], self.a["tau"]
            pe = float(b[2])
            return tau * pe / t_e5 if pe < t_e5 else tau + (1 - tau) * (pe - t_e5) / (1 - t_e5)
        p = float(self.a["meta"].predict_proba(np.log(b / (1 - b))[None, :])[0, 1])
        if conflicting_evidence(f):
            p = max(p, 0.5 + 0.5 * float(b[0]))
        return p


class AdvancedDetector:
    def __init__(self, context_analyzer=None, mode: str | None = None,
                 weights: dict | None = None, guard: bool = True,
                 disabled_groups: tuple[str, ...] = ()):
        self.context_analyzer = context_analyzer or ContextIntelligenceAnalyzer()
        self.mode = mode or os.getenv("DETECTOR_MODE", "v3")
        self.guard = guard
        self.disabled = set()
        for g in disabled_groups:
            self.disabled.update(FEATURE_GROUPS[g])
        self.legacy = LegacyDetector(self.context_analyzer)
        self.weights = weights
        self.v3 = None
        if self.mode == "v3":
            if V3_PATH.exists():
                self.v3 = V3Scorer()
            else:
                logger.warning("v3 model missing -> falling back to calibrated mode")
                self.mode = "calibrated"
        if self.mode in ("calibrated", "v3") and self.weights is None:
            if WEIGHTS_PATH.exists():
                self.weights = json.loads(WEIGHTS_PATH.read_text(encoding="utf-8"))
            else:
                logger.warning("detector_weights.json missing -> falling back to legacy mode")
                self.mode = "legacy"

    # --------------------------------------------------------------- scoring
    def score(self, f: dict) -> tuple[float, bool]:
        x = dict(f)
        guard_fired = False
        if self.guard and conflicting_evidence(x):
            for k in FEATURE_GROUPS['LEG_legitimacy']:
                if x[k] > 0:
                    guard_fired = True
                x[k] = 0.0
        for k in self.disabled:
            x[k] = 0.0
        w = self.weights
        z = w['intercept'] + sum(w['coef'][k] * x[k] for k in FEATURE_NAMES if k in w['coef'])
        p = 1.0 / (1.0 + math.exp(-z))
        return p, guard_fired

    def detect(self, message: str, history: list | None = None, session_id: str | None = None) -> DetectionResult:
        if self.mode == "legacy":
            return self.legacy.detect(message, history, session_id)

        f, diag = extract_features(message, history)
        p, guard_fired = self.score(f)
        tau = self.weights.get('threshold', 0.5)
        if self.v3 is not None:
            p = self.v3.score(message, f)
            tau = self.v3.a["tau"]
        category = categorize(diag['normalized'], f)
        lifecycle_stage, _ = ContextIntelligenceAnalyzer.detect_scam_lifecycle_stage(history or [], message)
        indicators = [k for k in FEATURE_NAMES if f[k] > 0 and self.weights['coef'].get(k, 0) > 0.3]
        if guard_fired:
            indicators.append("LEGITIMACY_IGNORED: conflicting scam evidence")
        urgency = max(f['urgency'], f['countdown'], f['legal_threat'])
        return DetectionResult(
            is_scam=p >= tau,
            confidence=round(p, 4),
            category=category,
            indicators=indicators,
            urgency_score=round(urgency, 3),
            threat_level=_threat_level(p),
            impersonation_target=None,
            lifecycle_stage=lifecycle_stage,
            advanced_scores={'features': f, 'guard_fired': guard_fired, 'threshold': tau,
                             'url_analysis': diag['urls'], 'obfuscation': diag['obfuscation']},
        )
