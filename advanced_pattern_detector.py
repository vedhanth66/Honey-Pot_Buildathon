import re
from schemes import ScamCategory

import logging
logger = logging.getLogger()

class AdvancedPatternDetector:
    
    @staticmethod
    def detect_numerical_abuse(text: str) -> tuple[float, list[str]]:
        indicators = []
        score = 0.0
        
        digits = sum(c.isdigit() for c in text)
        total_chars = len(text.replace(' ', ''))
        
        if total_chars > 0:
            numeric_density = digits / total_chars
            
            if numeric_density > 0.4:
                score += 0.35
                indicators.append(f"High numeric density: {numeric_density:.0%}")
        
        digit_blocks = re.findall(r'\d{4,}', text)
        if len(digit_blocks) >= 3:
            score += 0.30
            indicators.append(f"Multiple digit blocks: {len(digit_blocks)}")
        
        if re.search(r'(?:ref|reference|txn|transaction|id)[\s:#-]*\d{6,}', text, re.IGNORECASE):
            score += 0.20
            indicators.append("Reference number pattern")
        
        return score, indicators
    
    @staticmethod
    def detect_linkless_phishing(text: str) -> tuple[float, list[str]]:
        indicators = []
        score = 0.0
        
        callback_patterns = [
            r'call\s+(?:me|us|back|this\s+number)',
            r'give\s+(?:a\s+)?missed\s+call',
            r'dial\s+(?:this\s+)?number',
            r'call\s+(?:immediately|urgent|now)',
            r'reply\s+(?:yes|no|stop|start)',
            r'sms\s+(?:yes|no|ok)',
            r'text\s+back',
            r'respond\s+with'
        ]
        
        for pattern in callback_patterns:
            if re.search(pattern, text, re.IGNORECASE):
                score += 0.40
                indicators.append(f"Callback phishing: {pattern}")
                break
        
        return score, indicators
    
    @staticmethod
    def detect_missed_call_scam(text: str) -> tuple[float, ScamCategory]:
        missed_call_keywords = [
            'missed call', 'give missed call', 'dial and disconnect',
            'flash call', 'ring back', 'call back urgently',
            'give call', 'call kar do', 'missed call de'
        ]
        
        text_lower = text.lower()
        for keyword in missed_call_keywords:
            if keyword in text_lower:
                logger.info(f"MISSED CALL SCAM DETECTED: '{keyword}'")
                return 0.90, ScamCategory.MISSED_CALL
        
        return 0.0, ScamCategory.UNKNOWN
    
    @staticmethod
    def detect_payment_psychology(text: str) -> tuple[float, list[str]]:
        indicators = []
        score = 0.0
        
        small_amounts = re.findall(r'[₹Rs\.?\s]*([1-9]\d{1,2})\s*(?:rupees?|rs|only)?', text, re.IGNORECASE)
        
        psychology_keywords = [
            'refundable', 'registration fee', 'processing fee', 
            'unlock prize', 'claim amount', 'verification charge',
            'security deposit', 'token amount'
        ]
        
        if small_amounts and any(kw in text.lower() for kw in psychology_keywords):
            score += 0.50
            indicators.append(f"Small fee scam pattern: ₹{small_amounts[0]}")
        
        return score, indicators
    
    @staticmethod
    def detect_legal_threats(text: str) -> tuple[float, list[str]]:
        indicators = []
        score = 0.0
        
        legal_keywords = {
            'fir': 0.40,
            'arrest warrant': 0.45,
            'court notice': 0.40,
            'legal action': 0.35,
            'police case': 0.40,
            'cyber cell': 0.35,
            'income tax raid': 0.45,
            'tax notice': 0.35,
            'prosecution': 0.40,
            'jail': 0.35
        }
        
        text_lower = text.lower()
        for keyword, weight in legal_keywords.items():
            if keyword in text_lower:
                score += weight
                indicators.append(f"Legal threat: {keyword}")
        
        if score > 0 and any(w in text_lower for w in ['urgent', 'immediate', 'today', 'now']):
            score += 0.25
            indicators.append("Legal threat with urgency")
        
        return min(score, 1.0), indicators
