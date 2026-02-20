import re
from collections import defaultdict
from urllib.parse import urlparse

import logging
logger = logging.getLogger()

class ContextIntelligenceAnalyzer:
    
    def __init__(self):
        self.session_fingerprints = defaultdict(list)
    
    def generate_template_fingerprint(self, text: str) -> str:
        keywords = ['urgent', 'bank', 'account', 'otp', 'verify', 'click', 
                   'prize', 'won', 'refund', 'blocked']
        
        keyword_sequence = []
        text_lower = text.lower()
        for kw in keywords:
            if kw in text_lower:
                keyword_sequence.append(kw)
        
        has_url = bool(re.search(r'(?:http[s]?:\/\/.)?(?:www\.)?[-a-zA-Z0-9@%._\+~#=]{2,256}\.[a-z]{2,6}\b(?:[-a-zA-Z0-9@:%_\+.~#?&\/\/=]*)', text))
        
        sentences = re.split(r'[.!?]+', text)
        structure = f"{len(sentences)}sent_{'url' if has_url else 'nourl'}_{'_'.join(keyword_sequence[:3])}"
        
        return structure
    
    def detect_clustered_attack(self, session_id: str, fingerprint: str) -> tuple[bool, int]:
        self.session_fingerprints[fingerprint].append(session_id)
        
        count = len(self.session_fingerprints[fingerprint])
        
        if count >= 3:
            logger.warning(f"CLUSTERED ATTACK DETECTED: Template '{fingerprint}' in {count} sessions")
            return True, count
        
        return False, count
    
    @staticmethod
    def detect_compliance_escalation(history: list, current_message: str) -> tuple[float, list[str]]:
        if not history or len(history) < 2:
            return 0.0, []
        
        indicators = []
        score = 0.0
        
        compliance_phrases = ['i will', 'ok', 'yes', 'sure', 'done', 'sent', 
                             'okay', 'fine', 'alright']
        
        last_msg = history[-1].text.lower() if hasattr(history[-1], 'text') else str(history[-1]).lower()
        
        victim_complied = any(phrase in last_msg for phrase in compliance_phrases)
        
        if victim_complied:
            current_lower = current_message.lower()
            escalation_words = ['now', 'also', 'next', 'additionally', 'one more', 
                               'another', 'and', 'finally', 'last step']
            
            if any(word in current_lower for word in escalation_words):
                score += 0.35
                indicators.append("Exploitation escalation after compliance")
        
        return score, indicators
    
    @staticmethod
    def calculate_suspicion_momentum(history: list, current_score: float) -> tuple[float, list[str]]:
        if not history or len(history) < 2:
            return 0.0, []
        
        indicators = []
        score = 0.0
        
        if hasattr(history[-1], 'confidence'):
            prev_confidence = getattr(history[-1], 'confidence', 0.3)
            
            momentum = current_score - prev_confidence
            
            if momentum > 0.4:
                score += 0.25
                indicators.append(f"Suspicion spike: +{momentum:.0%}")
        
        return score, indicators
    
    @staticmethod
    def detect_url_context_mismatch(text: str, urls: list[str]) -> tuple[float, list[str]]:
        if not urls:
            return 0.0, []
        
        indicators = []
        score = 0.0
        
        text_lower = text.lower()
        
        topics = {
            'bank': ['bank', 'account', 'atm', 'credit', 'debit'],
            'govt': ['government', 'tax', 'aadhaar', 'pan', 'rbi'],
            'ecommerce': ['amazon', 'flipkart', 'order', 'delivery'],
            'telecom': ['airtel', 'jio', 'vodafone', 'recharge']
        }
        
        detected_topic = None
        for topic_name, keywords in topics.items():
            if any(kw in text_lower for kw in keywords):
                detected_topic = topic_name
                break
        
        if detected_topic:
            for url in urls:
                try:
                    domain = urlparse(url.lower()).netloc
                    
                    if detected_topic == 'bank' and 'bank' not in domain:
                        score += 0.35
                        indicators.append(f"URL mismatch: {detected_topic} topic but domain {domain}")
                    elif detected_topic == 'govt' and '.gov.in' not in domain:
                        score += 0.40
                        indicators.append(f"Fake govt domain: {domain}")
                except:
                    pass
        
        return score, indicators
    
    @staticmethod
    def calculate_money_urgency_ratio(text: str) -> tuple[float, list[str]]:
        indicators = []
        score = 0.0
        
        text_lower = text.lower()
        
        has_amount = bool(re.search(r'[₹Rs\.?\s]*\d+', text))
        has_urgency = any(w in text_lower for w in ['urgent', 'immediate', 'now', 'today', 'quickly'])
        has_action = any(w in text_lower for w in ['pay', 'send', 'transfer', 'click', 'share'])
        
        if has_amount and has_urgency and has_action:
            score += 0.60
            indicators.append("CRITICAL: Amount + Urgency + Action (classic scam)")
        elif has_amount and (has_urgency or has_action):
            score += 0.35
            indicators.append("Monetary pressure detected")
        
        return score, indicators
    
    @staticmethod
    def detect_contradiction(text: str) -> tuple[float, list[str]]:
        indicators = []
        score = 0.0
        
        contradictions = [
            (['rbi', 'reserve bank'], ['otp', 'password', 'pin', 'one time password'], 
             "RBI never asks for OTP/password"),
            
            (['bank', 'official'], ['whatsapp', 'telegram'], 
             "Banks don't use WhatsApp/Telegram officially"),
            
            (['government', 'income tax'], ['immediate payment', 'urgent payment'], 
             "Government doesn't demand immediate payment via message"),
            
            (['lottery', 'prize'], ['pay', 'fee', 'charge'], 
             "Legitimate lotteries don't ask winners to pay"),
            
            (['refund', 'credit'], ['otp', 'cvv'], 
             "Refunds don't require OTP/CVV"),
        ]
        
        text_lower = text.lower()
        
        for group1, group2, reason in contradictions:
            has_group1 = any(term in text_lower for term in group1)
            has_group2 = any(term in text_lower for term in group2)
            
            if has_group1 and has_group2:
                score += 0.45
                indicators.append(f"CONTRADICTION: {reason}")
        
        return min(score, 1.0), indicators
    
    @staticmethod
    def calculate_turn_depth_risk(turn_number: int, sensitive_request: bool) -> float:
        if not sensitive_request:
            return 0.0
        
        if turn_number >= 5:
            return 0.30
        elif turn_number >= 3:
            return 0.20
        
        return 0.0
    
    @staticmethod
    def detect_scam_lifecycle_stage(history: list, current_message: str) -> tuple[str, float]:
        stages = {
            'reconnaissance': 0.1, 
            'grooming': 0.2,
            'extraction': 0.4,   
            'exploitation': 0.6,  
            'abandonment': 0.3    
        }
        
        text_lower = current_message.lower()
        
        if any(w in text_lower for w in ['pay', 'send', 'transfer', 'otp', 'password', 'cvv', 'one time password']):
            return 'exploitation', stages['exploitation']
        
        elif any(w in text_lower for w in ['account number', 'details', 'information', 'provide']):
            return 'extraction', stages['extraction']
        
        elif any(w in text_lower for w in ['trust', 'dont worry', 'safe', 'secure']):
            return 'grooming', stages['grooming']
        
        elif len(history) <= 2:
            return 'reconnaissance', stages['reconnaissance']
        
        return 'unknown', 0.0
    
    @staticmethod
    def detect_keyword_proximity(text: str) -> tuple[float, list[str]]:
        indicators = []
        score = 0.0
        
        dangerous_pairs = [
            ('otp', 'urgent'),
            ('password', 'immediate'),
            ('bank', 'blocked'),
            ('account', 'suspended'),
            ('prize', 'claim'),
            ('refund', 'click')
        ]
        
        text_lower = text.lower()
        words = text_lower.split()
        
        for word1, word2 in dangerous_pairs:
            if word1 in text_lower and word2 in text_lower:
                try:
                    idx1 = next(i for i, w in enumerate(words) if word1 in w)
                    idx2 = next(i for i, w in enumerate(words) if word2 in w)
                    
                    distance = abs(idx1 - idx2)
                    
                    if distance <= 5:
                        score += 0.30
                        indicators.append(f"High-risk proximity: '{word1}' near '{word2}'")
                except:
                    pass
        
        return min(score, 0.75), indicators
