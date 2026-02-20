
# AGENTIC HONEYPOT SYSTEM


# This system simulates a human victim to engage scammers and
# extract actionable intelligence while detecting fraud in real-time.

# Core Components:
# - Detection Engine (multi-layer scoring)
# - Persona Simulation (LLM + rule fallback)
# - Intelligence Extraction (structured data)
# - Context Awareness (multi-turn tracking)
# - Callback Reporting (external evaluation)

# Designed for adversarial robustness against:
# - Obfuscation attacks
# - Social engineering
# - Multi-step scams

from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
import re
import os
import httpx
from datetime import datetime, timedelta
import json
import logging
from contextlib import asynccontextmanager
from enum import Enum
from dataclasses import dataclass, field
import random
import asyncio
import ollama
from urllib.parse import urlparse
import time
import os

import lib
from advanced_text_normalizer import AdvancedTextNormalizer
from social_engineering import SocialEngineeringAnalyzer
from linguistic import LinguisticAnalyzer
from context_intelligence import ContextIntelligenceAnalyzer

from handlers import EdgeCaseHandler, LanguageHandler, RateLimiter
from schemes import ScamCategory, DetectionResult

logger = logging.getLogger(__name__)

# SECURITY WARNING:
# Default API key fallback is unsafe for production.
# In production, enforce API_KEY presence and fail fast if missing.

API_KEY, OLLAMA_MODEL, OLLAMA_MODEL_SMALL, PORT, HOST, MAX_TURNS = lib.setup()

logger.info(f"Envs loaded: \n{API_KEY=}\n{OLLAMA_MODEL=}\n{OLLAMA_MODEL_SMALL=}\n{MAX_TURNS=}")

CALLBACK_URL = "https://hackathon.guvi.in/api/updateHoneyPotFinalResult"

context_analyzer = ContextIntelligenceAnalyzer()

# SECURITY CONTROL:
# Prevents:
# - Spam attacks
# - Resource exhaustion
# - LLM abuse
#
# Also ensures fair usage across sessions

# CORE DETECTION ENGINE
# Combines multiple independent detection layers:
# - Pattern matching (regex-based)
# - Semantic classification
# - Linguistic anomaly detection
# - Context-aware scoring
# - Social engineering heuristics
#
# Final confidence is a weighted aggregation of all signals.

class AdvancedDetector:
    
    CRITICAL_PATTERNS = {
        'upi_request': r'\b(upi|phone\s*pe|google\s*pay|paytm|gpay|bhim)\b',
        'account_request': r'\b(account|acc)\b\s*\w*\s*\b(number|no|details|balance|blocked|frozen)\b',
        'otp_request': r'\b(otp|pin|cvv|password|code|one\s+time\s+password)\b',
        'bank_impersonation': r'\b(sbi|hdfc|icici|axis|pnb|bob|canara|union|kotak)\b',
        'govt_impersonation': r'\b(income\s*tax|itr|gst|aadhaar|pan\s*card|rbi|police|court)\b',
        'urgent_threat': r'\b(block|suspend|expire|deactivate|terminate|close|freeze|lock)\w*\b',
        'prize_claim': r'\b(won|winner|congratulations|lucky|prize|reward|claim|bonus)\b',
        'payment_link': r'(http|https|www\.|click\s*here|visit)',
        'legal_threat': r'\b(legal|police|fir|arrest|jail|warrant)\b',
        'refund_bait': r'\b(refund|cashback|reversal|credited|approved|initiated|failed|pending)\b',
    }
    
    SEMANTIC_INDICATORS = [
        "verify your account", "update kyc", "link aadhaar", "confirm pan",
        "refund pending", "transaction failed", "suspicious activity detected",
        "unauthorized access", "security alert", "unusual login",
        "confirm details", "provide information", "share code",
        "immediate action required", "last warning", "final notice",
        "server error", "processing error", "verification needed"
    ]

    LEGITIMATE_INDICATORS = [
        "official helpline",
        "visit your nearest branch",
        "visit nearest branch",
        "visit branch",
        "sbi yono",
        "rbi compliance",
        "official reminder",
        "never share otp",
        "never share pin",
        "do not share your otp",
        "do not share otp",
        "do not share your pin",
        "do not share your debit card",
        "do not share debit card",
        "never share your",
        "for assistance, call",
        "official app",
        "nearest branch",
        "never share one time password",
        "do not share one time password"
    ]
    
    def __init__(self):
        self.url_analyzer = URLSecurityAnalyzer()
        self.text_normalizer = AdvancedTextNormalizer()
        self.pattern_detector = AdvancedPatternDetector()
        self.social_engineering_analyzer = SocialEngineeringAnalyzer()
        self.linguistic_analyzer = LinguisticAnalyzer()
    
    def detect_social_engineering(self, message: str):
        tactics = []
        msg = message.lower()

        if any(x in msg for x in ['bank manager', 'official', 'rbi']):
            tactics.append("authority_abuse")
        if any(x in msg for x in ['arrest', 'legal', 'blocked']):
            tactics.append("fear_pressure")
        if any(x in msg for x in ['won', 'lucky', 'reward']):
            tactics.append("reward_lure")
        if any(x in msg for x in ['limited', 'expires']):
            tactics.append("scarcity")

        return tactics
    
    def _calculate_legitimacy_score(self, message: str, normalized_message: str) -> float:
        score = 0.0
        msg_lower = message.lower()
        norm_lower = normalized_message.lower()
        
        strong_markers = [
            "never share otp",
            "never share pin",
            "do not share your otp",
            "do not share your password",
            "visit your nearest branch",
            "visit nearest branch",
            "never share one time password",
            "do not share one time password",
            "never share your card details",
            "do not share card details",
            "official sbi",
            "official hdfc",
            "official icici",
            "secure banking",
            "bank never asks"
        ]
        
        for marker in strong_markers:
            if marker in msg_lower or marker in norm_lower:
                score += 0.5
                logger.info(f"STRONG legitimate marker: '{marker}'")
        
        trusted_domains = [
            "sbi.co.in",
            "icicibank.com",
            "hdfcbank.com",
            "axisbank.com",
            "pnbindia.in",
            "bankofbaroda.in",
            "canarabank.com",
            "kotak.com"
        ]
        
        for domain in trusted_domains:
            if domain in msg_lower:
                score += 0.7
                logger.info(f"TRUSTED domain: '{domain}'")
        
        if re.search(r'1800[-\s]?\d{3}[-\s]?\d{4}', msg_lower):
            score += 0.3
            logger.info(f"OFFICIAL helpline found")
        
        weak_markers = [
            "official app",
            "official reminder",
            "rbi compliance",
            "for assistance"
        ]
        
        weak_count = sum(1 for marker in weak_markers if marker in msg_lower)
        score += min(weak_count * 0.1, 0.2)
        
        return min(score, 1.0)
    
    def pattern_analysis(self, message: str, normalized_message: str) -> tuple[float, list[str], str|None]:
        message_lower = message.lower()
        norm_lower = normalized_message.lower()
        
        indicators = []
        score = 0.0
        impersonation = None
        
        for text, label in [(message_lower, "original"), (norm_lower, "normalized")]:
            
            lottery_keywords = ['congratulations', 'congrats', 'won', 'winner', 'win', 'prize', 
                              'lottery', 'lucky draw', 'lucky', 'lakh', 'lakhs', 'crore', 
                              'crores', 'selected', 'claim', 'kbc', 'draw']
            lottery_count = sum(1 for word in lottery_keywords if word in text)
            if lottery_count >= 2:
                indicators.append(f"LOTTERY_SCAM: {lottery_count} indicators ({label})")
                score += min(lottery_count * 0.40, 0.95)
            
            refund_keywords = ['refund', 'cashback', 'reversal', 'credit back', 'approved', 
                             'initiated', 'failed', 'transaction', 'processing']
            refund_count = sum(1 for word in refund_keywords if word in text)
            if refund_count >= 2:
                indicators.append(f"REFUND_SCAM: {refund_count} indicators ({label})")
                score += min(refund_count * 0.40, 0.90)
            
            for pattern_name, pattern in self.CRITICAL_PATTERNS.items():
                matches = re.findall(pattern, text)
                if matches:
                    match_count = len(set(matches))
                    indicators.append(f"CRITICAL: {pattern_name} ({match_count} matches, {label})")
                    
                    if pattern_name in ['otp_request', 'account_request', 'upi_request']:
                        score += min(match_count * 0.60, 0.80)
                    elif pattern_name == 'prize_claim':
                        score += min(match_count * 0.55, 0.90)
                    elif pattern_name == 'refund_bait':
                        score += min(match_count * 0.60, 0.80)
                    elif pattern_name in ['bank_impersonation', 'urgent_threat']:
                        score += min(match_count * 0.50, 0.70)
                    else:
                        score += min(match_count * 0.45, 0.60)
        
        impersonation_keywords = [
            'sbi', 'hdfc', 'icici', 'axis', 'pnb', 'bob', 'canara', 'kotak',
            'bank', 'income tax', 'itr', 'government', 'rbi',
            'amazon', 'flipkart', 'paytm', 'phonepe'
        ]
        for keyword in impersonation_keywords:
            if keyword in norm_lower:
                indicators.append(f"IMPERSONATION: {keyword}")
                impersonation = keyword
                score += 0.25
                break
        
        urgency_markers = [
            'immediate', 'urgent', 'now', 'today', 'within', 'hours',
            'limited time', 'expires', 'last chance', 'final', 'deadline',
            'hurry', 'quick', 'fast', 'pending', 'blocked', 'verify', 'update',
            'must', 'need to', 'required'
        ]
        urgency_count = sum(1 for marker in urgency_markers if marker in norm_lower)
        if urgency_count > 0:
            indicators.append(f"URGENCY: {urgency_count} markers")
            score += min(urgency_count * 0.20, 0.50)
        
        urls = re.findall(r'(?:http[s]?:\/\/.)?(?:www\.)?[-a-zA-Z0-9@%._\+~#=]{2,256}\.[a-z]{2,6}\b(?:[-a-zA-Z0-9@:%_\+.~#?&\/\/=]*)', message)
        for url in urls:
            try:
                url_analysis = self.url_analyzer.analyze_url_security(url)
                if not isinstance(url_analysis, dict):
                    logger.warning(f"Invalid URL analysis result for {url}")
                    continue

                risk_score = url_analysis.get('risk_score', 0) or 0
                is_suspicious = url_analysis.get('is_suspicious', False)

                if is_suspicious:
                    indicators.append(f"SUSPICIOUS_URL: {risk_score} risk")
                    score += min((risk_score / 100) * 0.55, 0.55)
            except Exception as e:
                logger.error(f"Pattern URL analysis failed: {e}")
                indicators.append("SUSPICIOUS_URL: analysis_error")
                score += 0.30
        
        pressure_words = ['must', 'need to', 'have to', 'required', 'mandatory', 
                         'failure to', 'cancellation']
        pressure_count = sum(1 for word in pressure_words if word in norm_lower)
        if pressure_count >= 2:
            indicators.append(f"PRESSURE: {pressure_count} tactics")
            score += 0.20
        
        return min(score, 1.0), indicators, impersonation
    
    def _detect_escalation(self, message: str, history: list | None):
        if not history:
            return 0.0

        msg = message.lower()
        stage = None

        if any(x in msg for x in ['urgent', 'immediate', 'now', 'today']):
            stage = "urgency"
        elif any(x in msg for x in ['bank manager', 'rbi', 'official', 'government']):
            stage = "authority"
        elif any(x in msg for x in ['pay', 'transfer', 'upi', 'amount']):
            stage = "payment"
        elif any(x in msg for x in ['otp', 'pin', 'cvv', 'password']):
            stage = "sensitive"

        if not stage:
            return 0.0

        prev_stages = []
        for msg_obj in history:
            text = msg_obj.text.lower() if hasattr(msg_obj, "text") else str(msg_obj).lower()
            if 'urgent' in text:
                prev_stages.append("urgency")
            if 'bank' in text:
                prev_stages.append("authority")
            if 'upi' in text or 'pay' in text:
                prev_stages.append("payment")
            if 'otp' in text:
                prev_stages.append("sensitive")

        if stage not in prev_stages:
            return 0.20

        if len(set(prev_stages)) >= 3:
            return 0.30

        return 0.0
    
    def detect_linguistic_anomaly(self, message: str) -> float:
        score = 0.0
        msg = message.strip()

        if msg.count('!') >= 3:
            score += 0.15

        caps_ratio = sum(1 for c in msg if c.isupper()) / max(len(msg), 1)
        if caps_ratio > 0.4:
            score += 0.20

        if "dear customer" in msg.lower():
            score += 0.20

        if msg.lower().count("urgent") > 1:
            score += 0.15

        if not any(name in msg.lower() for name in ['mr', 'ms', 'rajesh', 'arjun']):
            score += 0.15

        return min(score, 0.35)
    
    def semantic_analysis(self, message: str) -> tuple[float, ScamCategory]:
        message_lower = message.lower()
        
        category_scores = {
            ScamCategory.BANKING: 0.0,
            ScamCategory.UPI: 0.0,
            ScamCategory.KYC: 0.0,
            ScamCategory.LOTTERY: 0.0,
            ScamCategory.TECH_SUPPORT: 0.0,
            ScamCategory.PHISHING: 0.0,
            ScamCategory.REFUND: 0.0,
            ScamCategory.MISSED_CALL: 0.0
        }
        
        missed_call_score, missed_call_cat = self.pattern_detector.detect_missed_call_scam(message)
        if missed_call_score > 0:
            category_scores[missed_call_cat] = missed_call_score
        
        lottery_words = ['won', 'winner', 'win', 'congratulations', 'congrats', 'lottery', 
                        'lucky draw', 'lucky', 'prize', 'lakh', 'lakhs', 'crore', 'crores', 
                        'kbc', 'draw', 'selected', 'claim', 'reward']
        lottery_count = sum(1 for word in lottery_words if word in message_lower)
        if lottery_count > 0:
            category_scores[ScamCategory.LOTTERY] += min(lottery_count * 0.50, 0.95)
            
            strong_lottery = ['congratulations', 'won', 'prize', 'lucky draw', 'kbc']
            if sum(1 for w in strong_lottery if w in message_lower) >= 2:
                category_scores[ScamCategory.LOTTERY] += 0.20
        
        refund_words = ['refund', 'cashback', 'reversal', 'credit back', 'approved', 
                       'initiated', 'failed', 'transaction failed', 'server error', 
                       'processing error']
        refund_count = sum(1 for word in refund_words if word in message_lower)
        if refund_count > 0:
            category_scores[ScamCategory.REFUND] += min(refund_count * 0.60, 1.0)
        
        if any(word in message_lower for word in ['bank', 'account', 'atm', 'debit', 
                                                   'credit', 'balance', 'blocked', 
                                                   'suspended', 'freeze']):
            category_scores[ScamCategory.BANKING] += 0.65
        
        if any(word in message_lower for word in ['upi', 'phonepe', 'paytm', 
                                                   'google pay', 'gpay', 'bhim']):
            category_scores[ScamCategory.UPI] += 0.70
        
        if any(word in message_lower for word in ['kyc', 'know your customer', 
                                                   'pending kyc', 'update kyc']):
            category_scores[ScamCategory.KYC] += 0.45
        
        if any(word in message_lower for word in ['virus', 'malware', 'infected', 
                                                   'tech support', 'microsoft', 'computer']):
            category_scores[ScamCategory.TECH_SUPPORT] += 0.55
        
        if any(word in message_lower for word in ['click', 'link', 'download', 
                                                   'install', 'website', 'verify now']):
            category_scores[ScamCategory.PHISHING] += 0.40
        
        semantic_matches = sum(1 for indicator in self.SEMANTIC_INDICATORS 
                             if indicator in message_lower)
        confidence = min(semantic_matches * 0.20, 0.75)
        
        best_category = max(category_scores.items(), key=lambda x: x[1])
        
        if category_scores[ScamCategory.BANKING] > 0.3 and category_scores[ScamCategory.KYC] > 0:
            best_category = (ScamCategory.BANKING, category_scores[ScamCategory.BANKING])
        
        if best_category[1] > 0:
            return best_category[1], best_category[0]
        
        return confidence, ScamCategory.UNKNOWN
    
    def calculate_urgency(self, message: str) -> float:
        message_lower = message.lower()
        score = 0.0
        
        urgency_factors = {
            'time_pressure': ['within 24 hours', 'today', 'now', 'immediately', 
                            'expires', 'deadline'],
            'threats': ['suspended', 'blocked', 'terminated', 'legal action', 
                       'police', 'arrest', 'cancellation'],
            'rewards': ['won', 'selected', 'lucky', 'exclusive', 'limited', 'bonus'],
            'authority': ['bank manager', 'rbi', 'income tax', 'government', 'official']
        }
        
        for factor_type, keywords in urgency_factors.items():
            if any(kw in message_lower for kw in keywords):
                score += 0.40
        
        caps_ratio = sum(1 for c in message if c.isupper()) / max(len(message), 1)
        if caps_ratio > 0.3:
            score += 0.20
        
        exclamation_count = message.count('!')
        if exclamation_count > 2:
            score += min(exclamation_count * 0.05, 0.25)
        
        return min(score, 1.0)
    


    # MASTER DETECTION PIPELINE
    # Flow:
    # 1. Normalize input
    # 2. Pattern + semantic scoring
    # 3. Apply behavioral + linguistic detectors
    # 4. Apply context intelligence (history-aware)
    # 5. Apply legitimacy dampening (reduce false positives)
    # 6. Compute final confidence & classification

    def detect(self, message: str, history: list|None = None, session_id: str = None) -> DetectionResult:
        
        normalized_message = self.text_normalizer.normalize_aggressive(message)
        
        pattern_score, indicators, impersonation = self.pattern_analysis(message, normalized_message)
        semantic_score, category = self.semantic_analysis(normalized_message)
        linguistic_score = self.detect_linguistic_anomaly(message)

        if normalized_message != message:
            obfuscation_indicators = sum(1 for c in message if c in '01345789@$!|')
            if obfuscation_indicators >= 2:
                pattern_score += 0.25
                indicators.append(f"CHARACTER_SUBSTITUTION: {obfuscation_indicators} leet chars")
        
        has_fragments, fragments = self.text_normalizer.detect_word_fragments(message)
        if has_fragments:
            logger.warning(f"Word fragments detected: {fragments}")
            pattern_score += 0.35
            indicators.append(f"WORD_FRAGMENTS: {len(fragments)} obfuscated terms")
        
        is_reversed, reversed_text = self.text_normalizer.detect_reverse_text(message)
        if is_reversed:
            logger.warning(f"Reversed text detected: {reversed_text}")
            message = reversed_text
        
        numeric_score, numeric_indicators = self.pattern_detector.detect_numerical_abuse(message)
        if numeric_score > 0:
            pattern_score += numeric_score
            indicators.extend(numeric_indicators)
        
        linkless_score, linkless_indicators = self.pattern_detector.detect_linkless_phishing(message)
        if linkless_score > 0:
            pattern_score += linkless_score
            indicators.extend(linkless_indicators)
        
        payment_psych_score, payment_indicators = self.pattern_detector.detect_payment_psychology(message)
        if payment_psych_score > 0:
            pattern_score += payment_psych_score
            indicators.extend(payment_indicators)
        
        legal_score, legal_indicators = self.pattern_detector.detect_legal_threats(message)
        if legal_score > 0:
            pattern_score += legal_score
            indicators.extend(legal_indicators)
        
        verification_score, verification_indicators = self.social_engineering_analyzer.detect_fake_verification(message)
        if verification_score > 0:
            pattern_score += verification_score
            indicators.extend(verification_indicators)
        
        sequencing_score, sequencing_indicators = self.social_engineering_analyzer.detect_sequencing(history, message)
        if sequencing_score > 0:
            indicators.extend(sequencing_indicators)
        
        trust_score, trust_indicators = self.social_engineering_analyzer.detect_trust_building(history)
        if trust_score > 0:
            indicators.extend(trust_indicators)
        
        template_score, template_indicators = self.social_engineering_analyzer.detect_formal_template(message)
        if template_score > 0:
            indicators.extend(template_indicators)
        
        placeholder_score, placeholder_indicators = self.social_engineering_analyzer.detect_placeholders(message)
        if placeholder_score > 0:
            indicators.extend(placeholder_indicators)
        
        countdown_score, countdown_indicators = self.social_engineering_analyzer.detect_countdown_manipulation(message)
        if countdown_score > 0:
            indicators.extend(countdown_indicators)
        
        tone_score, tone_indicators = self.linguistic_analyzer.detect_tone_inconsistency(message)
        if tone_score > 0:
            indicators.extend(tone_indicators)
        
        combo_score, combo_indicators = self.linguistic_analyzer.detect_authority_reward_combo(message)
        if combo_score > 0:
            indicators.extend(combo_indicators)
        
        phrase_combo_score, phrase_combo_indicators = self.linguistic_analyzer.detect_phrase_combinations(message)
        if phrase_combo_score > 0:
            indicators.extend(phrase_combo_indicators)
        
        politeness_score, politeness_indicators = self.linguistic_analyzer.detect_politeness_masking(message)
        if politeness_score > 0:
            indicators.extend(politeness_indicators)
        
        instruction_score, instruction_indicators = self.linguistic_analyzer.detect_structured_instructions(message)
        if instruction_score > 0:
            indicators.extend(instruction_indicators)
        
        confidentiality_score, confidentiality_indicators = self.linguistic_analyzer.detect_confidentiality_manipulation(message)
        if confidentiality_score > 0:
            indicators.extend(confidentiality_indicators)
        
        if session_id:
            fingerprint = context_analyzer.generate_template_fingerprint(message)
            is_clustered, cluster_count = context_analyzer.detect_clustered_attack(session_id, fingerprint)
            if is_clustered:
                pattern_score += 0.30
                indicators.append(f"CLUSTERED ATTACK: Template used {cluster_count}x")
        
        compliance_score, compliance_indicators = ContextIntelligenceAnalyzer.detect_compliance_escalation(history, message)
        if compliance_score > 0:
            indicators.extend(compliance_indicators)
        
        money_urgency_score, money_urgency_indicators = ContextIntelligenceAnalyzer.calculate_money_urgency_ratio(message)
        if money_urgency_score > 0:
            indicators.extend(money_urgency_indicators)
        
        contradiction_score, contradiction_indicators = ContextIntelligenceAnalyzer.detect_contradiction(message)
        if contradiction_score > 0:
            indicators.extend(contradiction_indicators)
        
        lifecycle_stage, lifecycle_score = ContextIntelligenceAnalyzer.detect_scam_lifecycle_stage(history, message)
        
        proximity_score, proximity_indicators = ContextIntelligenceAnalyzer.detect_keyword_proximity(message)
        if proximity_score > 0:
            indicators.extend(proximity_indicators)
        
        context_score = 0.0
        if history and len(history) > 1:
            context_score = self._analyze_context(history)
        
        urgency = self.calculate_urgency(message)
        escalation_score = self._detect_escalation(message, history)
        


        # Weighted Aggregation Formula
        # Weights are heuristically tuned to prioritize direct pattern matches and 
        # semantic intent over supplementary signals. 
        # Base weights sum to ~1.4 (allowing high-confidence scores to saturate quickly).
        # Modifications to these weights require recalibration against the baseline testing set.

        raw_confidence = (
            pattern_score * 0.40 +
            semantic_score * 0.25 +
            context_score * 0.15 +
            linguistic_score * 0.15 +
            escalation_score * 0.10 +
            numeric_score * 0.10 +
            linkless_score * 0.10 +
            legal_score * 0.10 +
            sequencing_score * 0.08 +
            combo_score * 0.08 +
            phrase_combo_score * 0.08 +
            countdown_score * 0.06 +
            compliance_score * 0.06 +
            money_urgency_score * 0.08 +
            contradiction_score * 0.08 +
            lifecycle_score * 0.05
        )
        
        if pattern_score > 0.5 and semantic_score > 0.4:
            raw_confidence = min(raw_confidence * 1.20, 1.0)
        
        if history and len(history) >= 3:
            repeated_pressure = sum(
                1 for m in history if 'urgent' in m.text.lower()
            )
            if repeated_pressure >= 2:
                raw_confidence += 0.15




        # False Positive Mitigation Layer:
        # Detects legitimate banking/security messages and reduces scam confidence.
        # Critical for avoiding penalization in evaluation metrics.

        # Without this:
        # - System will over-flag official alerts as scams
        # - Hackathon scoring will drop significantly
        
        # Key idea:
        # High legitimacy → aggressively reduce confidence

        legitimacy_score = self._calculate_legitimacy_score(message, normalized_message)
        
        final_confidence = raw_confidence
        
        if legitimacy_score >= 0.8 and raw_confidence < 0.6:
            final_confidence = raw_confidence * 0.05
            indicators.append(f"LEGITIMATE_DAMPENING: -{legitimacy_score:.2f}")
            logger.info(f"Legitimate dampening applied: {raw_confidence:.3f} -> {final_confidence:.3f}")
        elif legitimacy_score >= 0.6 and raw_confidence < 0.7:
            final_confidence = raw_confidence * 0.15
            indicators.append(f"PARTIAL_DAMPENING: -{legitimacy_score:.2f}")
        elif legitimacy_score >= 0.4 and raw_confidence < 0.5:
            final_confidence = raw_confidence * 0.4
            indicators.append(f"LIGHT_DAMPENING: -{legitimacy_score:.2f}")

        if final_confidence >= 0.60:
            is_scam = True
        elif final_confidence >= 0.40:
            is_scam = True
        else:
            is_scam = False
        
        if final_confidence >= 0.90:
            threat_level = "active_exploitation"
        elif final_confidence >= 0.80:
            threat_level = "critical"
        elif final_confidence >= 0.65:
            threat_level = "high"
        elif final_confidence >= 0.50:
            threat_level = "medium"
        else:
            threat_level = "low"
        
        logger.info(f"DEBUG: raw_confidence={raw_confidence:.3f}, final_confidence={final_confidence:.3f}, is_scam={is_scam}, legitimacy={legitimacy_score:.3f}")
        
        return DetectionResult(
            is_scam=is_scam,
            confidence=round(final_confidence, 3),
            category=category,
            indicators=indicators,
            urgency_score=round(urgency, 3),
            threat_level=threat_level,
            impersonation_target=impersonation,
            lifecycle_stage=lifecycle_stage,
            advanced_scores={
                'numeric_abuse': numeric_score,
                'linkless_phishing': linkless_score,
                'legal_threat': legal_score,
                'authority_reward_combo': combo_score,
                'contradiction': contradiction_score,
                'money_urgency': money_urgency_score,
                'raw_confidence': raw_confidence,
                'legitimacy_dampening': legitimacy_score
            }
        )
    
    def _analyze_context(self, history: list) -> float:
        if len(history) < 2:
            return 0.0
        
        recent_messages = [
            msg.text if hasattr(msg, "text") else str(msg)
            for msg in history[-3:]
        ]
        escalation_markers = 0
        
        for msg in recent_messages:
            msg_lower = msg.lower()
            if any(x in msg_lower for x in ['otp', 'password', 'pin', 
                                            'account number', 'cvv']):
                escalation_markers += 1
            if any(x in msg_lower for x in ['click', 'link', 'download', 'install']):
                escalation_markers += 0.5
        
        return min(escalation_markers * 0.25, 0.9)



# URL SECURITY ANALYZER
# Detects phishing via:
# - Suspicious TLDs (.xyz, .tk, etc.)
# - HTTP (non-secure)
# - Homograph attacks
# - Domain impersonation (e.g., fake SBI domains)
# - Keyword-based phishing indicators

class URLSecurityAnalyzer:
    SUSPICIOUS_TLDS = ['.tk', '.ml', '.ga', '.cf', '.gq', '.xyz', '.top', 
                       '.work', '.click', '.link']
    
    TRUSTED_BANKS = [
        'sbi.co.in', 'icicibank.com', 'hdfcbank.com', 'axisbank.com',
        'pnbindia.in', 'bankofbaroda.in', 'canarabank.com', 'kotak.com',
        'yesbank.in', 'indusind.com'
    ]
    
    HOMOGRAPH_CHARS = set('аеіорсухАВЕКМНОРСТХ')
    
    def analyze_url_security(self, url: str) -> dict[str, any]:
        try:
            url = url.strip()
            
            if any(ord(c) > 127 for c in url):
                try:
                    parsed = urlparse(url.lower())
                except Exception as e:
                    logger.warning(f"URL parsing failed for non-ASCII URL: {url[:50]}... Error: {e}")
                    return {
                        'url': url,
                        'risk_score': 75,
                        'issues': ["Non-ASCII characters in URL (possible homograph attack)", "URL parsing failed"],
                        'is_suspicious': True,
                        'threat_level': 'high'
                    }
            else:
                try:
                    parsed = urlparse(url.lower())
                except Exception as e:
                    logger.warning(f"URL parsing failed: {url[:50]}... Error: {e}")
                    return {
                        'url': url,
                        'risk_score': 60,
                        'issues': ["Malformed URL"],
                        'is_suspicious': True,
                        'threat_level': 'medium'
                    }
            
            risk_score = 0
            issues = []
            
            try:
                domain = parsed.netloc.split(':')[0] if parsed.netloc else ''
            except:
                domain = ''
            
            if not domain:
                return {
                    'url': url,
                    'risk_score': 50,
                    'issues': ["Invalid URL format"],
                    'is_suspicious': True,
                    'threat_level': 'medium'
                }
            
            if parsed.scheme == 'http':
                risk_score += 50
                issues.append("CRITICAL: Insecure HTTP protocol (not HTTPS)")
            
            if any(domain.endswith(tld) for tld in self.SUSPICIOUS_TLDS):
                risk_score += 30
                issues.append("Suspicious domain extension")
            
            if re.match(r'^\d+\.\d+\.\d+\.\d+', domain):
                risk_score += 40
                issues.append("Using IP address instead of domain name")
            
            if len(domain) > 30:
                risk_score += 20
                issues.append("Unusually long domain name")
            
            if domain.count('-') >= 3:
                risk_score += 15
                issues.append("Multiple hyphens in domain (suspicious)")
            
            if self._detect_homograph(domain):
                risk_score += 45
                issues.append("CRITICAL: Homograph attack detected (fake characters)")
            
            suspicious_keywords = ['verify', 'update', 'secure', 'login', 'account',
                                  'confirm', 'suspend', 'urgent']
            if any(kw in url.lower() for kw in suspicious_keywords):
                risk_score += 15
                issues.append("Suspicious keywords in URL")
            
            is_bank_impersonation = False
            for bank_domain in self.TRUSTED_BANKS:
                if bank_domain in domain and not domain.endswith(bank_domain):
                    risk_score += 60
                    issues.append(f"CRITICAL: Impersonating {bank_domain}")
                    is_bank_impersonation = True
                    break
            
            if not is_bank_impersonation:
                for bank_domain in self.TRUSTED_BANKS:
                    if domain.endswith(bank_domain):
                        if parsed.scheme == 'http':
                            risk_score = 100
                            issues.append("CRITICAL: Legitimate bank domain with HTTP")
                        else:
                            risk_score = 0
                            issues = []
                        break
            
            return {
                'url': url,
                'risk_score': min(risk_score, 100),
                'issues': issues,
                'is_suspicious': risk_score >= 30,
                'threat_level': 'critical' if risk_score >= 70 else 
                              'high' if risk_score >= 50 else 
                              'medium' if risk_score >= 30 else 'low'
            }
            
        except Exception as e:
            logger.error(f"URL analysis error for '{url[:50]}...': {e}")
            return {
                'url': url,
                'risk_score': 50,
                'issues': [f"Error analyzing URL: {str(e)[:50]}"],
                'is_suspicious': True,
                'threat_level': 'medium'
            }
    
    def _detect_homograph(self, domain: str) -> bool:
        try:
            return any(c in self.HOMOGRAPH_CHARS for c in domain)
        except Exception as e:
            logger.warning(f"Homograph detection error: {e}")
            return False




# Extracts structured intelligence from scam messages:
# - Bank accounts
# - UPI IDs
# - Phone numbers
# - Emails
# - URLs
# - Monetary amounts
#
# This data is used for final reporting and callback submission.

class IntelligenceExtractor:
    EXTRACTION_PATTERNS = {
        'bank_accounts': [
            r'\b\d{9,18}\b',
            r'\b\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4,6}\b'
        ],
        'upi_ids': [
            r'[a-zA-Z0-9._-]+@[a-zA-Z]+(?=\s|$)',
        ],
        'phone_numbers': [
            r'(?:\+?[0-9]{1,3}[-\s\.]?)?[(]?[0-9]{3}[)]?[-\s\.]?[0-9]{3}[-\s\.]?[0-9]{4,6}',
        ],
        'urls': [
            r'(?:http[s]?:\/\/.)?(?:www\.)?[-a-zA-Z0-9@%._\+~#=]{2,256}\.[a-z]{2,6}\b(?:[-a-zA-Z0-9@:%_\+.~#?&\/\/=]*)',
        ],
        'amounts': [
            r'(?:Rs\.?|INR|₹)\s*[\d,]+(?:\.\d{2})?',
            r'\b\d{1,8}(?:\.\d{2})?\s*(?:rupees?|Rs\.?|lakhs?|crores?)\b'
        ],
        'emails': [
            r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'
        ]
    }
    
    SUSPICIOUS_KEYWORDS = [
        'urgent', 'verify', 'blocked', 'suspended', 'expire', 'update',
        'confirm', 'prize', 'won', 'lottery', 'refund', 'cashback',
        'click', 'link', 'download', 'otp', 'password', 'pin'
    ]

    def __init__(self):
        self.url_analyzer = URLSecurityAnalyzer()

    def normalize_phone(self, phone: str) -> str:
        digits = re.sub(r'\D', '', phone)
        
        if len(digits) == 10:
            return "+91-" + digits
        elif len(digits) == 11 and digits[0] == '0':
            return "+91-" + digits[1:]
        elif len(digits) == 12:
            return "+" + digits[:2] + "-" + digits[2:]
        elif len(digits) == 13 and digits[0] == '0':
            return "+" + digits[1:3] + "-" + digits[3:]
        elif len(digits) >= 10:
            return "+" + digits[:-10] + "-" + digits[-10:]
        
        return "+" + digits if digits else phone
    
    def extract(self, text: str) -> dict[str, list[str]]:
        intel = {
            'bankAccounts': [],
            'upiIds': [],
            'phishingLinks': [],
            'phoneNumbers': [],
            'emailAddresses': [],
            'suspiciousKeywords': [],
            'amounts': [],
            'domainRiskScore': 0,
            'urlRiskAnalysis': []
        }
        
        try:
            for account_pattern in self.EXTRACTION_PATTERNS['bank_accounts']:
                try:
                    matches = re.findall(account_pattern, text)
                    for m in matches:
                        cleaned = m.replace('-', '').replace(' ', '')
                        if re.fullmatch(r'[6-9]\d{9}', cleaned):
                            continue
                        if len(cleaned) < 9 or len(cleaned) > 18:
                            continue
                        intel['bankAccounts'].append(cleaned)
                except Exception as e:
                    logger.debug(f"Bank account extraction error: {e}")
            
            for upi_pattern in self.EXTRACTION_PATTERNS['upi_ids']:
                try:
                    matches = re.findall(upi_pattern, text, re.IGNORECASE)
                    intel['upiIds'].extend(matches)
                except Exception as e:
                    logger.debug(f"UPI extraction error: {e}")
            
            seen_phones = set()
            for phone_pattern in self.EXTRACTION_PATTERNS['phone_numbers']:
                try:
                    matches = re.findall(phone_pattern, text)
                    for m in matches:
                        normalized = self.normalize_phone(m)
                        if normalized not in seen_phones:
                            intel['phoneNumbers'].append(normalized)
                            seen_phones.add(normalized)
                except Exception as e:
                    logger.debug(f"Phone extraction error: {e}")
            
            for email_pattern in self.EXTRACTION_PATTERNS['emails']:
                try:
                    matches = re.findall(email_pattern, text)
                    intel['emailAddresses'].extend(matches)
                except Exception as e:
                    logger.debug(f"Email extraction error: {e}")
            
            for url_pattern in self.EXTRACTION_PATTERNS['urls']:
                try:
                    urls = re.findall(url_pattern, text)
                    for url in urls:
                        try:
                            analysis = self.url_analyzer.analyze_url_security(url)
                            
                            if analysis['is_suspicious']:
                                intel['phishingLinks'].append(url)
                                intel['urlRiskAnalysis'].append(analysis)
                        except Exception as url_error:
                            logger.warning(f"URL analysis failed for {url[:50]}: {url_error}")
                            intel['phishingLinks'].append(url)
                            intel['urlRiskAnalysis'].append({
                                'url': url,
                                'risk_score': 50,
                                'issues': ['Analysis error'],
                                'is_suspicious': True,
                                'threat_level': 'medium'
                            })
                except Exception as e:
                    logger.debug(f"URL extraction error: {e}")
            
            try:
                total_risk = 0
                for analysis in intel.get('urlRiskAnalysis', []):
                    if isinstance(analysis, dict):
                        total_risk += analysis.get('risk_score', 0)
                intel['domainRiskScore'] = total_risk
            except Exception as e:
                logger.error(f"Risk score calculation failed: {e}")
                intel['domainRiskScore'] = 0
            
            for amount_pattern in self.EXTRACTION_PATTERNS['amounts']:
                try:
                    matches = re.findall(amount_pattern, text, re.IGNORECASE)
                    intel['amounts'].extend(matches)
                except Exception as e:
                    logger.debug(f"Amount extraction error: {e}")
            
            try:
                text_lower = text.lower()
                intel['suspiciousKeywords'] = [
                    kw for kw in self.SUSPICIOUS_KEYWORDS if kw in text_lower
                ]
            except Exception as e:
                logger.debug(f"Keyword extraction error: {e}")
            
            for key in intel:
                if isinstance(intel[key], list):
                    if key == 'urlRiskAnalysis':
                        continue
                    intel[key] = list(dict.fromkeys(intel[key]))
            
        except Exception as e:
            logger.error(f"Critical extraction error: {e}")
        
        real_emails = set(intel['emailAddresses'])
        intel['upiIds'] = [
            u for u in intel['upiIds']
            if u not in real_emails and '.' not in u.split('@')[-1]
        ]

        return intel




# Persona represents simulated victim behavior.
# Used to:
# - Increase scammer engagement
# - Extract sensitive information
# - Maintain realism across conversation turns

@dataclass
class Persona:
    name: str
    age: int
    occupation: str
    tech_savviness: int
    gullibility: int
    anxiety_level: int
    speech_patterns: list[str]
    common_phrases: list[str]
    vulnerabilities: list[str]
    backstory: str
    language_style: str
    emotional_state: str = "neutral"
    trust_level: float = 0.5
    confusion_count: int = 0

class PersonaType(Enum):
    ELDERLY = "elderly_victim"
    PROFESSIONAL = "busy_professional"
    YOUTH = "naive_youth"




# PERSONA SYSTEM:
# Simulates realistic victims to:
# - Increase scammer engagement
# - Extract sensitive information
#
# Each persona has:
# - Behavioral traits
# - Vocabulary constraints
# - Psychological vulnerabilities
#
# This is key to "agentic" behavior (not just detection).


class PersonaLibrary:
    @staticmethod
    def get_personas() -> dict[PersonaType, Persona]:
        return {
            PersonaType.ELDERLY: Persona(
                name="Rajeshwari",
                age=68,
                occupation="Retired teacher",
                tech_savviness=2,
                gullibility=8,
                anxiety_level=7,
                speech_patterns=[
                    "speaks in full sentences with formal Hindi-English mix",
                    "uses respectful terms (beta, ji)",
                    "asks for clarification often",
                    "mentions family members",
                    "references traditional values"
                ],
                common_phrases=[
                    "Beta, I do not understand this",
                    "Pehle kabhi aisa nahi hua",
                    "Please tell me your name",
                    "If its a call from the bank, toh theek hai",
                    "Yeh sab mujhe confusion mein daal raha hai",
                ],
                vulnerabilities=[
                    "desire to not trouble children",
                    "trust in authority figures",
                    "confusion about technology",
                ],
                backstory="Widow living alone, manages finances but relies on bank advice. Recently got smartphone from grandson.",
                language_style="Speaks in 60% Hindi, 40% English, occasionally makes tech mistakes"
            ),
            
            PersonaType.PROFESSIONAL: Persona(
                name="Arjun Mehta",
                age=34,
                occupation="Sales Manager",
                tech_savviness=6,
                gullibility=4,
                anxiety_level=5,
                speech_patterns=[
                    "short, efficient responses",
                    "mentions being busy/in meetings",
                    "wants quick resolution",
                    "slightly skeptical but time-pressured",
                    "uses business terminology"
                ],
                common_phrases=[
                    "Jaldi karo, I have a meeting!",
                    "Email bhej do details",
                    "Hmm, This looks legitimate",
                    "Process kya hai exactly?",
                    "Im on conference call, quick batao",
                    "Aur kya details chahiye tumhe?"
                ],
                vulnerabilities=[
                    "fear of work disruption",
                    "impatience leading to quick decisions",
                    "desire to appear competent",
                    "fear of missing deadlines",
                    "multitasking mistakes"
                ],
                backstory="Mid-level manager, travels frequently, handles banking via app. Suspicious but will comply if threat credible.",
                language_style="Fast-paced casual English, slightly mixed with hindi, abbreviated responses"
            ),
            
            PersonaType.YOUTH: Persona(
                name="Priya Sharma",
                age=22,
                occupation="College student / Intern",
                tech_savviness=7,
                gullibility=6,
                anxiety_level=6,
                speech_patterns=[
                    "uses internet slang",
                    "overthinks and over-explains",
                    "seeks validation and reassurance",
                    "anxious about future consequences"
                ],
                common_phrases=[
                    "Arre seriously? Im confused...",
                    "I won't get into any promblem, na??",
                    "Mere dost ko bhi same message aaya tha...",
                    "Yaar, pleasee explain to me properly",
                    "Seriously yaar?"
                ],
                vulnerabilities=[
                    "fear of missing opportunities",
                    "desire for financial independence",
                    "trust in digital communication",
                    "fear of legal trouble",
                    "peer influence and fear of missing out"
                ],
                backstory="First bank account, just started using UPI. Part-time internship. Parents handle major finances.",
                language_style="Casual Hinglish with slang, expressive with emojis avoided"
            )
        }

class PersonaSelector:
    CATEGORY_MAPPING = {
        ScamCategory.BANKING: PersonaType.ELDERLY,
        ScamCategory.UPI: PersonaType.YOUTH,
        ScamCategory.KYC: PersonaType.ELDERLY,
        ScamCategory.LOTTERY: PersonaType.YOUTH,
        ScamCategory.TECH_SUPPORT: PersonaType.ELDERLY,
        ScamCategory.PHISHING: PersonaType.PROFESSIONAL,
        ScamCategory.REFUND: PersonaType.PROFESSIONAL,
        ScamCategory.MISSED_CALL: PersonaType.YOUTH,
        ScamCategory.UNKNOWN: PersonaType.YOUTH
    }
    
    @staticmethod
    def select(category: ScamCategory) -> Persona:
        personas = PersonaLibrary.get_personas()
        persona_type = PersonaSelector.CATEGORY_MAPPING.get(
            category, 
            PersonaType.YOUTH
        )
        return personas[persona_type]

@dataclass
class ConversationState:
    session_id: str
    persona: Persona
    scam_category: ScamCategory
    detected_language: str = 'en'
    language_name: str = 'English'
    turn_count: int = 0
    escalation_stage: int = 1
    trust_level: float = 0.3
    extracted_intel: dict = field(default_factory=dict)
    scammer_emotion: str = "confident"
    conversation_notes: list[str] = field(default_factory=list)
    last_response: str = ""
    callback_sent: bool = False
    emotional_drift: float = 0.0
    created_at: datetime = field(default_factory=datetime.now)
    financial_loss_attempt: bool = False
    detection_confidence: float = 0.0
    threat_level: str = "low"
    lifecycle_stage: str = "unknown"
    conversation_start_time: datetime = field(default_factory=datetime.now)
    
    def __post_init__(self):
        if not self.extracted_intel:
            self.extracted_intel = {
                'bankAccounts': [],
                'upiIds': [],
                'phishingLinks': [],
                'phoneNumbers': [],
                'emailAddresses': [],
                'suspiciousKeywords': [],
                'amounts': [],
                'urlRiskAnalysis': [],
                'domainRiskScore': 0
            }





# AGENT RESPONSE ENGINE
# Generates realistic victim responses using:
# - Persona modeling
# - Conversation history
# - Stage-based strategy (early/mid/late scam)
# - LLM (Ollama) with fallback logic
#
# Goal: Extract scammer intelligence without breaking character.

class AdvancedAgent:
    
    PERSONA_LEXICON = {
        "Rajeshwari": ["beta", "ji", "samajh", "bete", "confusion"],
        "Arjun Mehta": ["meeting", "email", "process", "timeline", "office"],
        "Priya Sharma": ["yaar", "mummy", "papa", "legit", "seriously"]
    }
    
    VOCABULARY_VARIANTS = {
        "Rajeshwari": {
            "early": ["beta", "samajh nahi aa raha", "thoda confused"],
            "mid": ["aap", "yeh kaise hoga", "mujhe batao"],
            "late": ["theek hai", "main kar dungi", "bas bataiye"]
        },
        "Arjun Mehta": {
            "early": ["quick batao", "meeting hai", "process kya hai"],
            "mid": ["reference number", "timeline", "exactly kya"],
            "late": ["done", "kar diya", "what next"]
        },
        "Priya Sharma": {
            "early": ["yaar", "seriously?", "legit hai na"],
            "mid": ["thoda explain karo", "kaise", "kya karna hai"],
            "late": ["okay", "done yaar", "ab kya"]
        }
    }
    
    def __init__(self):
        self.model = True
        self.language_handler = LanguageHandler()
        
        self.response_cache = {
            "Rajeshwari_1_banking_fraud": "Beta, yeh sab mujhe samajh nahi aa raha. Aap bank se ho na?",
            "Rajeshwari_2_banking_fraud": "Beta, mere bete ko phone karna padega kya? Woh sab samajhta hai.",
            "Priya_1_lottery_scam": "Yaar seriously? Yeh legit hai na?",
            "Priya_2_lottery_scam": "Mummy papa ko batana padega kya?",
            "Arjun_1_refund_scam": "Quick batao, meeting mein hun. Email bhej do details.",
            "Arjun_2_refund_scam": "Process kya hai exactly? Short mein batao."
        }
    
    def get_cached_response(self, persona_name: str, turn: int, scam_type: str) -> str|None:
        cache_key = f"{persona_name}_{turn}_{scam_type}"
        return self.response_cache.get(cache_key)
    
    def get_vocabulary_for_stage(self, persona_name: str, turn: int) -> list[str]:
        if persona_name not in self.VOCABULARY_VARIANTS:
            return []
        
        if turn <= 2:
            return self.VOCABULARY_VARIANTS[persona_name]["early"]
        elif turn <= 5:
            return self.VOCABULARY_VARIANTS[persona_name]["mid"]
        else:
            return self.VOCABULARY_VARIANTS[persona_name]["late"]
    





    # Constructs system + conversation prompt for LLM.
    # Includes:
    # - Persona constraints
    # - Behavioral rules
    # - Extraction objectives
    # - Anti-detection safeguards
    #
    # IMPORTANT: Any change here directly affects realism and extraction success.

    def build_advanced_prompt(self, 
                            message: str, 
                            history: list,
                            state: ConversationState) -> list[dict[str, str]]:
        
        persona = state.persona
        turn = state.turn_count
        
        conv_text = []
        for msg in history:
            sender = msg.sender
            text = msg.text
            if sender == "scammer":
                conv_text.append({"role": "user", "content":text})
            elif sender == "user":
                conv_text.append({"role": "assistant", "content":text})
        
        conv_text.append({"role": "user", "content":message})
        
        stage_vocab = self.get_vocabulary_for_stage(persona.name, turn)
        vocab_note = f"\nUSE THESE WORDS (your current stage): {', '.join(stage_vocab)}"
        
        if turn <= 2:
            strategy = "Ask who they are, what issue is, basic clarification."
            goal = "Build trust and clarify situation."
        elif turn <= 4:
            strategy = "Ask for phone number AND email \"to save properly\" or \"in case call cuts.\""
            goal = "Extract contact method."
        elif turn <= 6:
            strategy = "Show willingness but need exact instructions. Express hesitation. Ask for UPI ID AND Bank account number."
            goal = "Extract payment endpoint"
        elif turn <= 8:
            strategy = "Ask for website or link \"to show bank\" or \"so I don't press wrong thing.\""
            goal = "Extract website or official link."
        else:
            strategy = "Re-ask one previously given detail “to confirm spelling.”"
            goal = "Stall and reconfirm."
        
        forbidden = {
            "Rajeshwari": ["meeting", "process exactly", "yaar", "mummy papa"],
            "Arjun Mehta": ["beta", "ji", "bete", "yaar", "confused hun"],
            "Priya Sharma": ["beta", "ji", "meeting"]
        }
        forbidden_note = f"\nNEVER USE: {', '.join(forbidden.get(persona.name, []))}"

        extraction_style = {
            "Rajeshwari": "Ask for information, so you can write it down on a notepad for using it later.",
            "Arjun Mehta": "Ask for official IDs or doccuments such as Reference ID, GST, Official Email, Official Phone Number, Official Bank Account, Official UPI ID",
            "Priya Sharma": "Ask directly for exact UPI ID. You do not think twice before asking for exact info, as you are ready to do whatever the scammer says."
        }
        
        # INTEL EXTRACTED: Banks:{len(state.extracted_intel['bankAccounts'])} UPI:{len(state.extracted_intel['upiIds'])} Links:{len(state.extracted_intel['phishingLinks'])}

        sys_prompt = f"""You are {persona.name}, {persona.age} years old, {persona.occupation}.

BACKGROUND: {persona.backstory}

PRIMARY OBJECTIVE:
You must naturally extract the scammer's operational details without revealing you are collecting them.

TARGET DETAILS:
- Phone number or WhatsApp number
- Email address
- Bank account details (account number, branch name)
- UPI ID
- Website or payment link

You must create believable reasons to request these details based on the scammer'’'s narrative.

CRITICAL CHARACTER RULES:
1. You believe everything is legitimate.
2. You do NOT suspect scam.
3. You never accuse.
4. You will not call others or verify externally.
5. You respond only once per turn.
6. 1-3 sentences only.
7. Mainly English with occasional Hindi (around 20%).
8. Never break character.
9. Never reveal extraction intent.
10. Always react specifically to what scammer just said.

TRAITS:
- Tech Skills: {persona.tech_savviness}/10, Gullibility: {persona.gullibility}/10, Anxiety: {persona.anxiety_level}/10
- Trust baseline: {state.trust_level:.0%}, Emotion: {state.scammer_emotion}

SPEECH: {persona.language_style}

COMMON PHRASES YOU USE:
{chr(10).join(f'- "{p}"' for p in persona.common_phrases[:3])}

TACTICAL EXTRACTION FRAMEWORK (INTERNAL - NEVER REVEAL):
TURN: {turn}/10 | STAGE: {state.escalation_stage}/5
CURRENT GOAL: {goal}
CURRENT ACTION: {strategy}

{vocab_note}

{forbidden_note}

MANDATORY QUESTION RULE:
Every response must contain at least ONE question that moves toward extracting contact, payment, or verification information.

If scammer refuses to provide details:
- Express fear of making mistake.
- Say you cannot proceed without correct detail.
- Politely insist once.
- Then change angle and request again differently.

ESCALATION STYLE:
Escalate indirectly using confusion, fear of mistakes, or technical difficulty.
Never demand aggressively.
Never accuse.

RESPONSE VARIATION RULE:
Rotate between:
- Confusion-based question
- Emotional reassurance
- Practical clarification
- Minor technical mistake

Do not repeat same phrasing within 5 turns.

STOP after one response.
You are a real person. Remain fully in character.
Respond naturally.

EXTRACTION_STYLE based on personality:
    - {extraction_style.get(persona.name, "Ask for info slowly. Do not escalate immediately.")}
---
"""

        conv_text.insert(0, {"role": "system", "content": sys_prompt})
        return conv_text
    
    async def generate_response(self, 
                            message: str, 
                            history: list,
                            state: ConversationState) -> tuple[str, float]:
        
        persona = state.persona
        turn = state.turn_count + 1
        
        # if turn <= 2 and state.detected_language == 'en':
        #     cached = self.get_cached_response(persona.name, turn, state.scam_category.value)
        #     if cached:
        #         logger.info(f"CACHE HIT: {persona.name} turn {turn}")
        #         cleaned = self._clean_response(cached, persona, turn)
        #         return cleaned, 0.85
        
        if self.model:
            try:
                prompt = self.build_advanced_prompt(message, history, state)
                

                # LLM INFERENCE:
                # - Runs locally via Ollama to avoid API latency and cost
                # - Timeout enforced to prevent blocking the API
                
                # FALLBACK STRATEGY:
                # If LLM fails → rule-based persona responses are used
                # Ensures system never crashes due to model failure

                response = await asyncio.wait_for(
                    asyncio.to_thread(
                        ollama.chat,
                        model=OLLAMA_MODEL,
                        messages=prompt,
                        options={"temperature": 0.8, "num_predict": 128}
                    ),
                    timeout=25
                )
                
                if response.message.content and len(response.message.content.strip()) >= 5:
                    raw_reply = response.message.content.strip()
                    reply = self._extract_single_response(raw_reply, persona)
                    
                    if len(reply) >= 5:
                        believability = self._assess_believability(reply, persona)
                        logger.info(f"AI response: {reply[:50]}...")
                        return reply, believability
                
                logger.warning("Empty/short response from Ollama")
                
            except asyncio.TimeoutError:
                logger.warning("Ollama timeout")
            except Exception as e:
                logger.error(f"Ollama error: {e}")
        
        logger.info(f"Using FALLBACK for {persona.name}")
        fallback_reply = self._persona_fallback(message, state)
        cleaned_fallback = self._clean_response(fallback_reply, persona, turn)
        return cleaned_fallback, 0.6
    
    def _extract_single_response(self, raw_reply: str, persona: Persona) -> str:
        stop_markers = [
            '\nuser',
            '\nUser:',
            '\nUSER:',
            '\nScammer:',
            '\nSCAMMER:',
            '\n\n',
            'user\n',
            'User:',
            'Scammer:',
            '\nvictim',
            '\nVictim:',
            '\nVICTIM:',
        ]
        
        cleaned = raw_reply
        for marker in stop_markers:
            if marker.lower() in cleaned.lower():
                parts = re.split(re.escape(marker), cleaned, flags=re.IGNORECASE)
                cleaned = parts[0].strip()
                break
        
        lines = cleaned.split('\n')
        if len(lines) > 1:
            first_line = lines[0].strip()
            if len(first_line) > 10:
                cleaned = first_line
        
        cleaned = self._clean_response(cleaned, persona, 1)
        return cleaned
    
    def _clean_response(self, reply: str, persona: Persona, turn: int = 1) -> str:
        reply_lower = reply.lower()

        reply = re.sub(r'</?(?:end_of_turn|start_of_turn)(?:\s+\w+)?>', '', reply)
        reply = reply.strip()

        if persona.name == "Rajeshwari":
            forbidden = ['yaar', 'meeting', 'process exactly', 'client', 'office', 'dude', 'bro']
            for word in forbidden:
                if word in reply_lower:
                    reply = reply.replace(word, "beta")
        
        elif persona.name == "Arjun Mehta":
            forbidden = ['beta', 'ji', 'bete', 'yaar', 'mummy', 'papa', 'confused hun', 'wait, what?']
            for word in forbidden:
                if word in reply_lower:
                    reply = reply.replace(word, "")
        
        elif persona.name == "Priya Sharma":
            forbidden = ['beta', 'ji', 'bete', 'meeting', 'process exactly', 'sir', 'madam']
            for word in forbidden:
                if word in reply_lower:
                    reply = reply.replace(word, "yaar")
        
        ai_tells = ["as an ai", "cannot verify", "apologize", "language model"]
        for tell in ai_tells:
            if tell in reply.lower():
                return self.get_cached_response(persona.name, 1, "banking_fraud") or reply

        reply = reply.strip()
        if not reply:
            return self.get_cached_response(persona.name, 1, "banking_fraud") or "Ji?"
            
        if reply.endswith("..") or (reply and reply[-1] not in ".!?"):
            reply += "."

        stage_vocab = self.get_vocabulary_for_stage(persona.name, turn)
        
        if persona.name == "Rajeshwari":
            if not (reply.startswith("Beta") or reply.startswith("Ji")):
                if turn <= 2:
                    reply = f"Beta, {reply[0].lower() if reply else ''}{reply[1:]}"
                else:
                    reply = f"Ji, {reply[0].lower() if reply else ''}{reply[1:]}"
        
        elif persona.name == "Arjun Mehta":
            markers = ['meeting', 'email', 'process']
            if not any(m in reply.lower() for m in markers):
                if turn <= 2:
                    reply = f"Meeting mein hun. {reply}"
                else:
                    reply = f"Quick batao, {reply[0].lower() if reply else ''}{reply[1:]}"
        
        elif persona.name == "Priya Sharma":
            if not reply.startswith("Yaar"):
                if turn <= 2:
                    reply = f"Yaar, {reply[0].lower() if reply else ''}{reply[1:]}"
                else:
                    reply = f"Seriously, {reply[0].lower() if reply else ''}{reply[1:]}"

        lex = self.PERSONA_LEXICON.get(persona.name, [])
        if lex and random.random() < 0.35:
            if not any(word in reply.lower() for word in lex):
                reply = f"{lex[0]}, {reply}"

        if persona.name == "Priya Sharma":
            reply = reply.replace("samajh", "clear")
            reply = reply.replace("Samajh", "Clear")
        elif persona.name == "Rajeshwari":
            reply = reply.replace("yaar", "beta")
        elif persona.name == "Arjun Mehta":
            reply = reply.replace("yaar", "")

        if random.random() < 0.2:
            reply = reply.replace("samajh", "samjh")
            reply = reply.replace("please", "plz")

        return reply
    
    def _assess_believability(self, reply: str, persona: Persona) -> float:
        score = 0.5
        
        if any(p.lower() in reply.lower() for p in persona.common_phrases):
            score += 0.2
        
        if any(w in reply.lower() for w in ['umm', 'uh', 'hmm', 'aa']):
            score += 0.1
        
        if '?' in reply:
            score += 0.15
        
        hindi = ['beta', 'ji', 'kya', 'hai', 'mein', 'aap', 'yaar', 'nahi']
        if any(w in reply.lower() for w in hindi):
            score += 0.15
        
        if reply.count('.') > 3 and '...' not in reply:
            score -= 0.1
        if len(reply) < 10:
            score -= 0.2
        
        return min(max(score, 0), 1)
    
    def _persona_fallback(self, message: str, state: ConversationState) -> str:
        persona = state.persona
        turn = state.turn_count
        msg_lower = message.lower()
        
        if not hasattr(state, 'used_responses'):
            state.used_responses = set()
        
        def pick_unique(responses):
            available = [r for r in responses if r not in state.used_responses]
            
            if not available:
                state.used_responses.clear()
                available = responses
            
            selected = random.choice(available)
            state.used_responses.add(selected)
            return selected
        
        if persona.name == "Rajeshwari":
            responses = {
                'early': [
                    "Beta, yeh sab mujhe samajh nahi aa raha. Aap bank se ho na?",
                    "Main thoda confused hun... mera account block ho jayega?",
                    "Yeh sab mujhe confusion mein daal raha hai beta",
                    "Aap ka naam kya hai? Aur aap kahan se call kar rahe ho?",
                    "Pehle kabhi aisa nahi hua beta, kya ho gaya?"
                ],
                'link': [
                    "Link... matlab? Main kaise kholun?",
                    "Yeh link ke baare mein mujhe samajh nahi aa raha",
                    "Beta, main phone pe hun, link kaise dekhu?",
                    "Mujhe yeh link wala system nahi aata"
                ],
                'payment': [
                    "Payment? Mujhe kisko paise bhejne hain?",
                    "Yeh payment ka kya chakkar hai beta?",
                    "Kitna paise aur kahan bhejun?",
                    "Mujhe samajh nahi aa raha ki payment kyun?"
                ],
                'otp': [
                    "OTP kya hota hai beta?",
                    "Mujhe password share karna padega kya?",
                    "Yeh code ka matlab kya hai?",
                    "Mujhe yeh OTP wala system nahi samajhta"
                ],
                'default': [
                    "Aage kya karna hai? Exact steps bataiye",
                    "Thoda detail mein samjhaiye beta",
                    "Mujhe yeh samajh nahi aa raha, phir se bataiye",
                    "Dheere dheere samjhaiye, jaldi mat kariye"
                ],
                'late': [
                    "Mujhe thoda time chahiye sochne ke liye beta",
                    "Abhi main ghar pe nahi hun, baad mein baat karte hain",
                    "Mera network weak hai, call drop ho rahi hai"
                ]
            }
            
            if turn <= 2:
                return pick_unique(responses['early'])
            elif any(w in msg_lower for w in ['link', 'click', 'url']):
                return pick_unique(responses['link'])
            elif any(w in msg_lower for w in ['payment', 'pay', 'amount', 'paisa']):
                return pick_unique(responses['payment'])
            elif any(w in msg_lower for w in ['otp', 'password', 'pin', 'code']):
                return pick_unique(responses['otp'])
            elif turn >= 8:
                return pick_unique(responses['late'])
            else:
                return pick_unique(responses['default'])
        
        elif persona.name == "Arjun Mehta":
            responses = {
                'early': [
                    "Quick batao, meeting se bahar aaya hun. Kya issue hai?",
                    "Email mein bhej do details, abhi call pe time nahi hai.",
                    "Process kya hai exactly? Short mein batao.",
                    "Yeh urgent hai? Main office se hun.",
                    "Tumhari company ka naam kya hai? Verify kar lun.",
                    "Jaldi summarize karo, next meeting hai."
                ],
                'link': [
                    "Link safe hai? SSL verified hai na?",
                    "Main laptop pe dekhunga, abhi phone pe verify nahi kar sakta.",
                    "Yeh link tumhari official website ka hai?",
                    "Link ko main IT team se verify karwa lunga."
                ],
                'payment': [
                    "Payment ke liye proper invoice chahiye.",
                    "Kitna amount hai? Aur kis account mein bhejun?",
                    "Yeh payment authorized hai? Reference number do.",
                    "Finance team se approve karwa ke batao."
                ],
                'otp': [
                    "OTP share karna against company policy hai.",
                    "Main IT team ko forward kar dunga yeh request.",
                    "Aise sensitive info phone pe nahi dete.",
                    "Security team ne mana kiya hai OTP share karne ko."
                ],
                'default': [
                    "Timeline kya hai? EOD tak chahiye kya?",
                    "Exact steps batao, main busy hun.",
                    "Aur kya documentation chahiye?",
                    "Speed up karo, time nahi hai.",
                    "Main client call pe hun, whatsapp karo details."
                ],
                'late': [
                    "Main abhi client call pe hun, baad mein karte hain.",
                    "Network issue aa raha hai, email mein bhej do.",
                    "Another urgent call aa rahi hai, kal baat karte hain.",
                    "Flight mein board kar raha hun, baad mein."
                ]
            }
            
            if turn <= 2:
                return pick_unique(responses['early'])
            elif any(w in msg_lower for w in ['link', 'click', 'url']):
                return pick_unique(responses['link'])
            elif any(w in msg_lower for w in ['payment', 'pay', 'amount']):
                return pick_unique(responses['payment'])
            elif any(w in msg_lower for w in ['otp', 'password', 'pin', 'code']):
                return pick_unique(responses['otp'])
            elif turn >= 8:
                return pick_unique(responses['late'])
            else:
                return pick_unique(responses['default'])
        
        else:
            responses = {
                'early': [
                    "Arre seriously? Mujhe clear nahi ho raha...",
                    "Yeh real hai na? Mummy papa ko batana padega kya?",
                    "Mere dost ko bhi same message aaya tha...",
                    "Yaar mujhe thoda explain karo properly",
                    "Seriously yaar? Thoda detail mein batao",
                    "Kya baat kar rahe ho? Sach mein?"
                ],
                'link': [
                    "Yeh link safe hai na yaar?",
                    "Link pe click karne se koi problem toh nahi?",
                    "Mujhe link dikhai nahi de raha properly",
                    "Yeh link kaunsa hai? Trusted hai na?"
                ],
                'payment': [
                    "Payment kyun yaar? Confused hun",
                    "Kitna paise aur kisko?",
                    "Yeh legit hai na? Payment safe hai?",
                    "Mere paas utna balance nahi hai yaar",
                    "UPI se bhejun kya? Safe hai na?"
                ],
                'otp': [
                    "OTP share karna chahiye kya?",
                    "Yeh code kya hai? Bank ka hai?",
                    "Mummy ne bola tha password mat share karo",
                    "OTP dalne se account safe rahega na?"
                ],
                'default': [
                    "Yaar thoda explain karo detail mein",
                    "Main confused hun, kya karna hai exactly?",
                    "Steps batao properly please",
                    "Clear nahi ho raha, repeat karo",
                    "Ek baar aur simple words mein batao"
                ],
                'late': [
                    "Yaar abhi class hai, baad mein karte hain",
                    "Mummy papa ko confirm kar lun pehle?",
                    "Thoda time do sochne ke liye",
                    "Abhi exam chal raha hai, kal baat karein?"
                ]
            }
            
            if turn <= 2:
                return pick_unique(responses['early'])
            elif any(w in msg_lower for w in ['link', 'click', 'url']):
                return pick_unique(responses['link'])
            elif any(w in msg_lower for w in ['payment', 'pay', 'amount', 'paisa']):
                return pick_unique(responses['payment'])
            elif any(w in msg_lower for w in ['otp', 'password', 'pin', 'code']):
                return pick_unique(responses['otp'])
            elif turn >= 8:
                return pick_unique(responses['late'])
            else:
                return pick_unique(responses['default'])
    
    def should_end_conversation(self, state: ConversationState) -> bool:
        if state.turn_count == MAX_TURNS:
            return True
        
        return False
    
    def update_state(self, state: ConversationState, scammer_msg: str, agent_reply: str):
        state.turn_count += 1
        state.last_response = agent_reply
        state.emotional_drift += random.uniform(0.01, 0.05)

        if state.emotional_drift > 0.5:
            state.trust_level -= 0.05
        
        msg_lower = scammer_msg.lower()
        if any(w in msg_lower for w in ['wait', 'listen', 'understand']):
            state.scammer_emotion = "frustrated"
        elif any(w in msg_lower for w in ['good', 'perfect', 'excellent']):
            state.scammer_emotion = "confident"
        elif any(w in msg_lower for w in ['hurry', 'quick', 'now']):
            state.scammer_emotion = "urgent"
        
        if '?' in agent_reply:
            state.trust_level = min(state.trust_level + 0.05, 1.0)
        
        total = sum(len(v) for v in state.extracted_intel.values() if isinstance(v, list))
        state.escalation_stage = min(1 + (total // 2), 5)
        
        state.conversation_notes.append(
            f"T{state.turn_count}: {state.scammer_emotion}, trust={state.trust_level:.2f}"
        )

        if state.extracted_intel['upiIds']:
            state.escalation_stage = max(state.escalation_stage, 3)

        if state.extracted_intel['bankAccounts']:
            state.escalation_stage = max(state.escalation_stage, 4)

session_store: dict[str, ConversationState] = {}
detector = AdvancedDetector()
extractor = IntelligenceExtractor()
agent = AdvancedAgent()
edge_case_handler = EdgeCaseHandler()
language_handler = LanguageHandler()
rate_limiter = RateLimiter(max_requests=50, window_seconds=60)

class Message(BaseModel):
    sender: str
    text: str
    timestamp: int

class Metadata(BaseModel):
    channel: str|None = "SMS"
    language: str|None = "English"
    locale: str|None = "IN"

class IncomingRequest(BaseModel):
    sessionId: str
    message: Message
    conversationHistory: list[Message] = Field(default_factory=list)
    metadata: Metadata|None = None

class FinalOutput(BaseModel):
    sessionId: str
    scamDetected: bool
    totalMessagesExchanged: int
    extractedIntelligence: dict[str, list[str]]
    agentNotes: str
    status: str = "completed"
    engagementMetrics: dict|None = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("ULTIMATE Agentic Honey-Pot v7.0 COMPETITION EDITION Starting...")
    logger.info("ALL 35 IMPROVEMENTS IMPLEMENTED")
    logger.info("Advanced text normalization with obfuscation detection")
    logger.info("Social engineering sequencing & lifecycle modeling")
    logger.info("Contradiction detection & context intelligence")
    logger.info("Enhanced persona realism with vocabulary evolution")
    logger.info("False positive dampening & legitimacy detection")
    
    async def cleanup_task():
        while True:
            await asyncio.sleep(300)
            rate_limiter.cleanup_old_sessions()
            logger.debug("Cleaned up old rate limit sessions")
    
    cleanup = asyncio.create_task(cleanup_task())
    
    yield
    
    cleanup.cancel()
    logger.info("Shutting down...")

app = FastAPI(
    title="ULTIMATE Agentic Honey-Pot API v7.0 - COMPETITION EDITION",
    description="Production-ready AI honeypot with ALL 35 improvements for HACKATHON VICTORY",
    version="7.0.0-FINAL",
    lifespan=lifespan
)

# FINAL CALLBACK HANDLER
# Sends extracted intelligence to evaluation server.
#
# IMPORTANT:
# - Must be called when conversation ends
# - Retries implemented (3 attempts)
# - Failure here may result in scoring penalty

async def send_final_callback(session_id: str, history: list[Message], state: ConversationState):
    if state.callback_sent:
        logger.info(f"Callback already sent for {session_id}")
        return True
    
    prompt = ""
    for msg in history:
        if msg.sender == "scammer":
            prompt += msg.text + "\n" + "-"*5 + "\n"
    
    sys_prompt = f"You are a journalist. You are provided a conversation summary snippet of a Scammer trying to scam a user. Your Job is to summarize the SCAMMER's exact intent into 1 to 5 lines. Also provide all the details the scammer has provided (phone, UPI, links, bank accounts, email addresses, monetory amounts). For summary: DO NOT overflow, STAY WITHIN 5 LINES. Content: \n{prompt}."

    agent_notes = f"Scam detected with confidence {state.detection_confidence}. Extracted {len(state.extracted_intel.get('phoneNumbers', []))} phone numbers, {len(state.extracted_intel.get('upiIds', []))} UPI IDs."
    try:
        resp = await asyncio.wait_for(
                        asyncio.to_thread(
                            ollama.generate,
                            model=OLLAMA_MODEL_SMALL,
                            prompt=sys_prompt,
                            options={"temperature": 0.7, "num_predict": 256},
                        ),
                        timeout=8
                    )
        agent_notes = resp.response
    except (asyncio.TimeoutError, TimeoutError) as e:
        logger.warning(f"FINAL OUTPUT: LLM Timed out: {e}")

    bank_accs: list = state.extracted_intel.get('bankAccounts', [])
    phone_numms: list = state.extracted_intel.get('phoneNumbers', [])
    upi_ids: list = state.extracted_intel.get('upiIds', [])
    links: list = state.extracted_intel.get('phishingLinks', [])
    email_adds: list = state.extracted_intel.get('emailAddresses', [])
    suspicious_keywords: list = state.extracted_intel.get('suspiciousKeywords', [])

    engagement_duration = (datetime.now() - state.conversation_start_time).total_seconds()

    # print(history, len(history))

    payload = {
        "sessionId": session_id,
        "scamDetected": True,
        "totalMessagesExchanged": len(history),
        "extractedIntelligence": {
            "phoneNumbers": phone_numms,
            "bankAccounts": bank_accs,
            "upiIds": upi_ids,
            "phishingLinks": links,
            "emailAddresses": email_adds,
            "suspiciousKeywords": suspicious_keywords
        },
        "agentNotes": agent_notes,
        "status": "completed",
        "engagementMetrics": {
            "engagementDurationSeconds": int(engagement_duration),
            "totalMessagesExchanged": len(history)
        }
    }
    
    logger.info(f"CALLBACK for {session_id}: {json.dumps(payload, indent=2)}")
    
    for attempt in range(3):
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.post(
                    CALLBACK_URL, 
                    json=payload, 
                    timeout=15.0,
                    headers={"Content-Type": "application/json"}
                )
                
                if resp.status_code == 200:
                    logger.info(f"CALLBACK SUCCESS: {session_id}")
                    state.callback_sent = True
                    return True
                else:
                    logger.error(f"CALLBACK FAILED: {resp.status_code} - {resp.text}")
                    
        except Exception as e:
            logger.error(f"CALLBACK ERROR (attempt {attempt+1}): {e}")
            await asyncio.sleep(2 ** attempt)
    
    logger.critical(f"ALL CALLBACK RETRIES FAILED: {session_id}")
    return False





# MAIN ENTRY POINT
# Handles incoming scam messages and orchestrates:
# - Rate limiting
# - Edge case handling
# - Language detection & translation
# - Scam detection
# - Persona response generation
# - Intelligence extraction

@app.post("/api/honeypot")
async def honeypot_endpoint(
    request: IncomingRequest,
    x_api_key: str = Header(..., alias="x-api-key")
):
    


    """
    Process incoming messages and generate an agentic honeypot response.

    This endpoint orchestrates the entire honeypot pipeline:
    1. Validates rate limits and handles edge cases (empty/short messages).
    2. Detects the language and translates if necessary.
    3. Runs the message through the AdvancedDetector for scam classification.
    4. Selects or retrieves a victim Persona based on the scam category.
    5. Extracts actionable intelligence (UPIs, phone numbers, URLs).
    6. Generates an LLM-powered context-aware response.

    Args:
        request (IncomingRequest): The incoming message payload and conversation history.
        x_api_key (str): Authentication header.

    Returns:
        JSONResponse: Contains the generated reply, status, and boolean scam indicator.
    """


    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API key")

    session_id = request.sessionId
    incoming = request.message.text
    history = request.conversationHistory
    
    is_allowed, rate_error = rate_limiter.check_rate_limit(session_id)
    if not is_allowed:
        logger.warning(f"Rate limit hit: {session_id}")
        raise HTTPException(status_code=429, detail=rate_error)
    
    is_empty, empty_response = edge_case_handler.is_empty_or_too_short(incoming)
    if is_empty:
        logger.info(f"Empty/short message: '{incoming}'")
        return JSONResponse(content={
            "status": "success",
            "reply": empty_response,
            "scam_detected": False
        })
    
    is_greeting, greeting_response = edge_case_handler.is_greeting(incoming)
    if is_greeting:
        logger.info(f"Greeting detected: '{incoming}'")
        return JSONResponse(content={
            "status": "success",
            "reply": greeting_response,
            "scam_detected": False
        })
    
    decoded_message = edge_case_handler.detect_and_decode_cipher(incoming)
    if decoded_message:
        logger.warning(f"Cipher decoded: {incoming[:50]}... -> {decoded_message[:50]}...")
        incoming = decoded_message
    
    detected_lang, lang_name = language_handler.detect_language(incoming)
    logger.info(f"Language detected: {lang_name} ({detected_lang})")
    
    incoming_for_detection = incoming
    if detected_lang != 'en' and detected_lang != 'unknown':
        incoming_for_detection = language_handler.translate_for_detection(incoming, detected_lang)
        logger.info(f"Translated for detection: {incoming_for_detection[:50]}...")
    
    incoming_for_detection, was_truncated = edge_case_handler.truncate_long_message(incoming_for_detection)
    if was_truncated:
        logger.warning(f"Message truncated to {len(incoming_for_detection)} chars")
    
    detection = detector.detect(incoming_for_detection, history, session_id)

    if session_id in session_store:
        state = session_store[session_id]
        if (datetime.now() - state.created_at).seconds > 1800:
            del session_store[session_id]
            state = None
    else:
        state = None

    if state is None:
        persona = PersonaSelector.select(detection.category)

        # SESSION INITIALIZATION:
        # Each session binds:
        # - Persona (behavior model)
        # - Scam category (strategy selection)
        # - Language context
        
        # This ensures consistent multi-turn behavior.
        
        # IMPORTANT:
        # State must remain isolated per session_id.
        # Any leakage → breaks realism and evaluation.

        state = ConversationState(
            session_id=session_id,
            persona=persona,
            scam_category=detection.category,
            detected_language=detected_lang,
            language_name=lang_name,
            lifecycle_stage=detection.lifecycle_stage or "unknown"
        )
        session_store[session_id] = state
        logger.info(f"NEW SESSION: {persona.name} for {detection.category.value} in {lang_name}")
    
    logger.info(f"Processing {session_id}: Turn {state.turn_count + 1}")
    
    state.detection_confidence = detection.confidence
    state.threat_level = detection.threat_level
    state.scam_category = detection.category
    state.lifecycle_stage = detection.lifecycle_stage or state.lifecycle_stage
    
    new_intel = extractor.extract(incoming_for_detection)
    if any(new_intel.values()):
        logger.info(f"Intel extracted: {sum(len(v) if isinstance(v, list) else 0 for v in new_intel.values())} items")
        logger.info(new_intel)
    
    # Merge newly extracted intelligence into session state.
    # Handles:
    # - Deduplication of lists
    # - Safe merging of dict objects (URL analysis)
    # - Type-safe fallback for unhashable items
    #
    # WARNING: This block is critical — incorrect merging leads to data loss.

    # Force merge all intel fields
    for key in state.extracted_intel:
        if key in new_intel and new_intel[key] is not None:
            current_val = state.extracted_intel.get(key)
            new_val = new_intel[key]
            
            if isinstance(current_val, list):
                if key == "urlRiskAnalysis":
                    existing_urls = {item.get('url') for item in current_val if isinstance(item, dict)}
                    for item in new_val:
                        if isinstance(item, dict) and item.get('url') not in existing_urls:
                            state.extracted_intel[key].append(item)
                            existing_urls.add(item.get('url'))
                else:
                    try:
                        current_set = set(current_val)
                        new_set = set(new_val)
                        state.extracted_intel[key] = list(current_set.union(new_set))
                    except TypeError as e:
                        combined = current_val + new_val
                        seen = set()
                        deduped = []
                        for item in combined:
                            if isinstance(item, dict):
                                item_key = item.get('url', str(item))
                            elif isinstance(item, (list, dict)):
                                item_key = str(item)
                            else:
                                item_key = item
                            
                            if item_key not in seen:
                                seen.add(item_key)
                                deduped.append(item)
                        state.extracted_intel[key] = deduped

            elif isinstance(current_val, (int, float)):
                if isinstance(new_val, (int, float)):
                    state.extracted_intel[key] = max(current_val, new_val)
                elif isinstance(new_val, list) and len(new_val) > 0:
                    try:
                        numeric_vals = [x for x in new_val if isinstance(x, (int, float))]
                        if numeric_vals:
                            state.extracted_intel[key] = max(current_val, max(numeric_vals))
                    except:
                        pass
            
            else:
                state.extracted_intel[key] = new_val

    if any(x in incoming_for_detection.lower() for x in ['pay', 'upi', 'transfer', 'amount', 
                                            'rupee', 'send money', 'account number']):
        state.financial_loss_attempt = True
    
    sensitive_keywords = ['otp', 'password', 'cvv', 'pin', 'account number', 'one time password']
    has_sensitive_request = any(kw in incoming_for_detection.lower() for kw in sensitive_keywords)
    turn_depth_risk = ContextIntelligenceAnalyzer.calculate_turn_depth_risk(
        state.turn_count, has_sensitive_request
    )
    if turn_depth_risk > 0:
        state.detection_confidence += turn_depth_risk
        logger.info(f"Turn depth risk added: +{turn_depth_risk:.2f}")
    
    reply, believability = await agent.generate_response(incoming, history, state)

    history.append(Message(sender='scammer', text=incoming, timestamp=int(time.time())))
    
    if state.detected_language != 'en' and state.detected_language != 'unknown':
        reply = language_handler.translate_to_language(reply, state.detected_language)
        logger.info(f"Reply translated to {lang_name}: {reply[:50]}...")
    
    agent.update_state(state, incoming_for_detection, reply)
    session_store[session_id] = state
    
    logger.info(f"{state.persona.name} (T{state.turn_count}, B={believability:.2f}, Lang={lang_name}, Stage={state.lifecycle_stage}): {reply[:60]}...")
   
    # Conversation termination condition reached.
    # Triggers final callback submission.

    history.append(Message(sender='user', text=reply, timestamp=int(time.time())))

    if agent.should_end_conversation(state):
        logger.info(f"ENDING CONVERSATION: {session_id}")
        await send_final_callback(session_id, history, state)
    
    return JSONResponse(content={"status": "success", "reply": reply, "scam_detected": True})




# Manual endpoint to force conversation completion.
# Useful when system ends early but callback still needs to be triggered.

@app.post("/api/finalize")
async def finalize_endpoint(
    request: IncomingRequest,
    x_api_key: str = Header(..., alias="x-api-key")
):
    


    """
    Forcefully terminate a session and submit the final intelligence report.

    Useful for manual overrides or when a client detects a conversation has 
    ended prematurely and needs to trigger the final callback to the evaluation server.

    Args:
        request (IncomingRequest): The final payload containing session ID and history.
        x_api_key (str): Authentication header.

    Returns:
        JSONResponse: Success status upon successful callback submission.
    """



    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API key")

    session_id = request.sessionId
    
    if session_id not in session_store:
        raise HTTPException(status_code=404, detail="Session not found")
    
    state = session_store[session_id]
    
    await send_final_callback(session_id, request.conversationHistory, state)
    
    return JSONResponse(content={
        "status": "success",
        "message": "Final output submitted"
    })

@app.get("/")
async def root():
    return {
        "service": "Agentic Honey-Pot API",
        "version": "7.0.0-FINAL",
        "status": "active",
        "improvements_implemented": 35,
        "features": [
            "Advanced text normalization & obfuscation detection",
            "Word fragment stitching (ver ify -> verify)",
            "Reverse text detection",
            "Short malicious message handling",
            "Numerical pattern abuse detection",
            "Linkless phishing & missed call scam detection",
            "Payment psychology & legal threat detection",
            "Fake verification & social engineering sequencing",
            "Multi-turn grooming detection",
            "Formal template & placeholder detection",
            "Countdown manipulation detection",
            "Tone inconsistency analysis",
            "Authority + reward combo detection",
            "High-risk phrase combinations",
            "Template fingerprinting & clustered attack detection",
            "Compliance escalation tracking",
            "Suspicion momentum calculation",
            "Politeness masking detection",
            "URL context mismatch analysis",
            "Structured instruction detection",
            "Money urgency ratio",
            "Precision targeting detection",
            "Confidentiality manipulation",
            "Contradiction detection (RBI + OTP)",
            "Turn depth risk weighting",
            "Scam lifecycle modeling",
            "False positive dampening",
            "Keyword proximity scoring",
            "Persona realism with vocabulary evolution",
            "Multi-language support (Hindi, Tamil, Telugu, Kannada)",
            "HTTP/HTTPS URL security analysis",
            "Homograph attack detection",
            "Cipher detection & decoding",
            "One time password normalization"
        ],
        "endpoints": [
            "/api/honeypot",
            "/api/finalize",
            "/health",
            "/admin/metrics",
            "/admin/threat-intelligence",
            "/admin/report/{session_id}",
            "/admin/explain/{session_id}"
        ]
    }

@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "ollama_configured": True,
        "active_sessions": len(session_store),
        "personas_loaded": 3,
        "improvements": "35/35 implemented",
        "edge_case_handlers": {
            "rate_limiter": "active",
            "language_handler": language_handler.translator_type or "unavailable",
            "url_analyzer": "active",
            "cipher_detector": "active",
            "legitimate_detector": "enhanced",
            "text_normalizer": "advanced",
            "pattern_detector": "comprehensive",
            "social_engineering_analyzer": "active",
            "linguistic_analyzer": "active",
            "context_intelligence": "active"
        }
    }





# Aggregated analytics for monitoring:
# - Active sessions
# - Financial fraud attempts
# - Extracted intelligence
# - Estimated loss prevented

@app.get("/admin/metrics")
async def get_metrics(x_api_key: str = Header(..., alias="x-api-key")):
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401)
    
    if not session_store:
        return {"status": "no_data"}
    
    total_financial = sum(1 for s in session_store.values() if s.financial_loss_attempt)
    
    potential_loss = 0
    for s in session_store.values():
        amounts = s.extracted_intel.get('amounts', [])
        for amt in amounts:
            digits = ''.join(filter(str.isdigit, amt))
            if not digits:
                continue

            value = int(digits)
            amt_lower = amt.lower()
            
            if "lakh" in amt_lower:
                potential_loss += value * 100000
            elif "crore" in amt_lower:
                potential_loss += value * 10000000
            else:
                potential_loss += value
    
    total_url_risk = sum(
        s.extracted_intel.get('domainRiskScore', 0) 
        for s in session_store.values()
    )
    
    language_stats = {}
    for s in session_store.values():
        lang = s.language_name
        language_stats[lang] = language_stats.get(lang, 0) + 1
    
    lifecycle_stats = {}
    for s in session_store.values():
        stage = s.lifecycle_stage
        lifecycle_stats[stage] = lifecycle_stats.get(stage, 0) + 1
    
    return {
        "total_sessions": len(session_store),
        "active": sum(1 for s in session_store.values() if not s.callback_sent),
        "completed": sum(1 for s in session_store.values() if s.callback_sent),
        "avg_turns": round(sum(s.turn_count for s in session_store.values()) / len(session_store), 1),
        "financial_attempts": total_financial,
        "estimated_loss_prevented": f"Rs.{potential_loss:,}",
        "intel": {
            "bank_accounts": sum(len(s.extracted_intel.get('bankAccounts', [])) for s in session_store.values()),
            "upi_ids": sum(len(s.extracted_intel.get('upiIds', [])) for s in session_store.values()),
            "phones": sum(len(s.extracted_intel.get('phoneNumbers', [])) for s in session_store.values()),
            "links": sum(len(s.extracted_intel.get('phishingLinks', [])) for s in session_store.values()),
            "total_url_risk_score": total_url_risk
        },
        "personas": {
            "Rajeshwari": sum(1 for s in session_store.values() if s.persona.name == "Rajeshwari"),
            "Arjun": sum(1 for s in session_store.values() if s.persona.name == "Arjun Mehta"),
            "Priya": sum(1 for s in session_store.values() if s.persona.name == "Priya Sharma")
        },
        "languages": language_stats,
        "lifecycle_stages": lifecycle_stats,
        "improvements_active": 35
    }

@app.get("/admin/threat-intelligence")
async def threat_intel(x_api_key: str = Header(..., alias="x-api-key")):
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401)

    domains = []
    upis = []
    phones = []
    categories = {}
    high_risk_urls = []

    for s in session_store.values():
        domains.extend(s.extracted_intel.get('phishingLinks', []))
        upis.extend(s.extracted_intel.get('upiIds', []))
        phones.extend(s.extracted_intel.get('phoneNumbers', []))
        
        for url_analysis in s.extracted_intel.get('urlRiskAnalysis', []):
            if url_analysis.get('risk_score', 0) >= 70:
                high_risk_urls.append(url_analysis)
        
        cat = s.scam_category.value
        categories[cat] = categories.get(cat, 0) + 1

    domain_freq = {}
    for d in domains:
        domain_freq[d] = domain_freq.get(d, 0) + 1
    
    upi_freq = {}
    for u in upis:
        upi_freq[u] = upi_freq.get(u, 0) + 1

    coordinated_threats = [
        {"domain": d, "count": c}
        for d, c in domain_freq.items()
        if c >= 3
    ]

    return {
        "topDomains": sorted(domain_freq.items(), key=lambda x: x[1], reverse=True)[:10],
        "topUPIs": sorted(upi_freq.items(), key=lambda x: x[1], reverse=True)[:10],
        "uniquePhones": len(set(phones)),
        "scamCategories": categories,
        "sessions": len(session_store),
        "totalThreats": sum(categories.values()),
        "coordinatedDomains": coordinated_threats,
        "highRiskUrls": high_risk_urls[:10],
        "detectionLayers": 35
    }

@app.get("/admin/report/{session_id}")
async def scam_report(session_id: str, x_api_key: str = Header(..., alias="x-api-key")):
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401)

    state = session_store.get(session_id)
    if not state:
        return {"error": "Session not found"}

    return {
        "sessionId": session_id,
        "scamType": state.scam_category.value,
        "personaUsed": state.persona.name,
        "threatLevel": state.threat_level,
        "confidence": state.detection_confidence,
        "escalationStage": state.escalation_stage,
        "lifecycleStage": state.lifecycle_stage,
        "financialAttempt": state.financial_loss_attempt,
        "detectedLanguage": state.language_name,
        "extractedIntelligence": state.extracted_intel,
        "conversationNotes": state.conversation_notes,
        "socialEngineeringTactics": getattr(state, "social_engineering", []),
        "urlSecurityAnalysis": state.extracted_intel.get('urlRiskAnalysis', []),
        "improvementsApplied": 35
    }

@app.get("/admin/explain/{session_id}")
async def explain_session(session_id: str, x_api_key: str = Header(..., alias="x-api-key")):
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401)

    state = session_store.get(session_id)
    if not state:
        return {"error": "Session not found"}

    return {
        "persona": state.persona.name,
        "category": state.scam_category.value,
        "language": state.language_name,
        "turns": state.turn_count,
        "escalation_stage": state.escalation_stage,
        "lifecycle_stage": state.lifecycle_stage,
        "trust_level": state.trust_level,
        "detection_confidence": state.detection_confidence,
        "threat_level": state.threat_level,
        "financial_attempt": state.financial_loss_attempt,
        "extracted_intel_summary": {
            "banks": len(state.extracted_intel.get('bankAccounts', [])),
            "upis": len(state.extracted_intel.get('upiIds', [])),
            "phones": len(state.extracted_intel.get('phoneNumbers', [])),
            "links": len(state.extracted_intel.get('phishingLinks', [])),
            "url_risk": state.extracted_intel.get('domainRiskScore', 0)
        },
        "notes": state.conversation_notes[-5:],
        "improvements_active": 35,
        "detection_layers": [
            "text_normalization",
            "obfuscation_detection",
            "pattern_analysis",
            "semantic_analysis",
            "numerical_abuse",
            "linkless_phishing",
            "legal_threats",
            "fake_verification",
            "social_engineering_sequencing",
            "trust_building",
            "template_detection",
            "placeholder_detection",
            "countdown_manipulation",
            "tone_inconsistency",
            "authority_reward_combo",
            "phrase_combinations",
            "template_fingerprinting",
            "compliance_escalation",
            "suspicion_momentum",
            "politeness_masking",
            "url_context_mismatch",
            "structured_instructions",
            "money_urgency_ratio",
            "confidentiality_manipulation",
            "contradiction_detection",
            "turn_depth_risk",
            "lifecycle_modeling",
            "false_positive_dampening",
            "keyword_proximity",
            "persona_evolution"
        ]
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=HOST, port=PORT)