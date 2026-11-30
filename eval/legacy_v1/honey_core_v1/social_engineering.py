import re

class SocialEngineeringAnalyzer:
    
    @staticmethod
    def detect_fake_verification(text: str) -> tuple[float, list[str]]:
        indicators = []
        score = 0.0
        
        verification_patterns = [
            r'confirm\s+your\s+(?:name|dob|date of birth|address)',
            r'verify\s+(?:last|first)\s+\d+\s+digits',
            r'provide\s+your\s+(?:name|age|address)',
            r'share\s+your\s+(?:personal|account)\s+details',
            r'what\s+is\s+your\s+(?:mother|father)',
            r'security\s+questions?'
        ]
        
        for pattern in verification_patterns:
            if re.search(pattern, text, re.IGNORECASE):
                score += 0.40
                indicators.append(f"Fake verification request")
                break
        
        return score, indicators
    
    @staticmethod
    def detect_sequencing(history: list, current_message: str) -> tuple[float, list[str]]:
        if not history or len(history) < 2:
            return 0.0, []
        
        indicators = []
        score = 0.0
        
        stages = {
            'authority': ['bank', 'rbi', 'manager', 'official', 'government', 'police'],
            'urgency': ['urgent', 'immediate', 'now', 'today', 'expires', 'blocked'],
            'sensitive': ['otp', 'password', 'account number', 'cvv', 'pin', 'upi'],
            'action': ['click', 'pay', 'transfer', 'send', 'share', 'provide']
        }
        
        found_stages = []
        for msg in history[-5:]:
            msg_text = msg.text.lower() if hasattr(msg, 'text') else str(msg).lower()
            for stage_name, keywords in stages.items():
                if any(kw in msg_text for kw in keywords):
                    if stage_name not in found_stages:
                        found_stages.append(stage_name)
        
        current_lower = current_message.lower()
        current_stage = None
        for stage_name, keywords in stages.items():
            if any(kw in current_lower for kw in keywords):
                current_stage = stage_name
                break
        
        if len(found_stages) >= 2 and current_stage == 'sensitive':
            score += 0.40
            indicators.append(f"Classic scam sequence: {' -> '.join(found_stages)} -> {current_stage}")
        
        return score, indicators
    
    @staticmethod
    def detect_trust_building(history: list) -> tuple[float, list[str]]:
        if not history or len(history) < 3:
            return 0.0, []
        
        indicators = []
        score = 0.0
        
        trust_keywords = ['trust me', 'i promise', 'guarantee', 'assured', 
                         'dont worry', 'no risk', 'safe', 'secure']
        
        reassurance_count = 0
        for msg in history[-5:]:
            msg_text = msg.text.lower() if hasattr(msg, 'text') else str(msg).lower()
            if any(kw in msg_text for kw in trust_keywords):
                reassurance_count += 1
        
        if reassurance_count >= 2:
            score += 0.55
            indicators.append(f"Repeated reassurance: {reassurance_count} instances")
        elif reassurance_count >= 1:
            score += 0.25
            indicators.append(f"Trust building attempt detected")
        
        return score, indicators
    
    @staticmethod
    def detect_formal_template(text: str) -> tuple[float, list[str]]:
        indicators = []
        score = 0.0
        
        text_lower = text.lower().strip()
        
        opening_patterns = [
            (r'^dear\s+(?:customer|sir|madam|user|valued\s+customer)', 0.40, "Generic salutation"),
            (r'^respected\s+(?:customer|sir|madam)', 0.35, "Respected opening"),
            (r'^greetings', 0.30, "Greetings opening"),
            (r'^attention', 0.25, "Attention opening"),
            (r'^notice', 0.25, "Notice opening"),
            (r'^important', 0.20, "Important announcement"),
        ]
        
        for pattern, weight, label in opening_patterns:
            if re.search(pattern, text_lower):
                score += weight
                indicators.append(label)
        
        closing_patterns = [
            (r'(?:regards|sincerely|best\s+wishes|thank\s+you),?\s*$', 0.30, "Formal closing"),
            (r'(?:customer\s+care|customer\s+support|customer\s+service)\s*(?:team|department|center)?', 0.45, "Impersonating customer service"),
            (r'(?:banking\s+team|support\s+team|help\s+desk)', 0.35, "Team signature"),
        ]
        
        for pattern, weight, label in closing_patterns:
            if re.search(pattern, text_lower):
                score += weight
                indicators.append(label)
        
        template_markers = [
            (r'reference\s*(?:number|id|#)?\s*[:\\-]?\s*[a-z0-9]+', 0.25, "Reference number"),
            (r'ticket\s*(?:number|id|#)?\s*[:\\-]?\s*[a-z0-9]+', 0.25, "Ticket number"),
            (r'account\s*(?:number|id|#)?\s*[:\\-]?\s*[x\d]+', 0.30, "Account reference"),
            (r'date\s*[:\\-]?\s*\\d{1,2}[/-]\\d{1,2}[/-]\\d{2,4}', 0.20, "Date stamp"),
            (r'\\d{1,2}:\\d{2}\\s*(?:am|pm)?', 0.15, "Time stamp"),
        ]
        
        for pattern, weight, label in template_markers:
            if re.search(pattern, text_lower):
                score += weight
                indicators.append(label)
        
        generic_phrases = [
            (r'we\\s+(?:regret|inform|notify|wish)', 0.20, "Institutional we"),
            (r'your\\s+(?:account|service|request|complaint)', 0.15, "Generic reference"),
            (r'please\\s+(?:find|note|see|refer)', 0.15, "Formal instruction"),
            (r'enclosed|attached|below', 0.15, "Document reference"),
        ]
        
        for pattern, weight, label in generic_phrases:
            if re.search(pattern, text_lower):
                score += weight
                indicators.append(label)
        
        formal_count = len(indicators)
        if formal_count >= 3:
            score += 0.25
            indicators.append("Multiple formal elements")
        elif formal_count >= 2:
            score += 0.15
            indicators.append("Formal structure detected")
        
        return min(score, 0.95), indicators
    
    @staticmethod
    def detect_placeholders(text: str) -> tuple[float, list[str]]:
        indicators = []
        score = 0.0
        
        placeholder_patterns = [
            r'\[.*?\]',
            r'XXXX+',
            r'____+',
            r'\*\*\*\*+',
            r'ending\s+in\s+\d{4}'
        ]
        
        for pattern in placeholder_patterns:
            if re.search(pattern, text):
                score += 0.30
                indicators.append(f"Placeholder detected: {pattern}")
        
        return min(score, 0.75), indicators
    
    @staticmethod
    def detect_countdown_manipulation(text: str) -> tuple[float, list[str]]:
        indicators = []
        score = 0.0
        
        countdown_patterns = [
            r'\d+\s+(?:hours?|minutes?|days?)\s+(?:left|remaining)',
            r'expires?\s+(?:in|within|today|tonight)',
            r'last\s+(?:chance|opportunity|day|hour)',
            r'final\s+(?:notice|warning|reminder)',
            r'deadline\s+(?:today|tonight|approaching)',
            r'only\s+\d+\s+(?:hours?|days?)',
            r'limited\s+time'
        ]
        
        for pattern in countdown_patterns:
            if re.search(pattern, text, re.IGNORECASE):
                score += 0.35
                indicators.append("Countdown manipulation")
                break
        
        return score, indicators
