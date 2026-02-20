import re

class LinguisticAnalyzer:
    
    @staticmethod
    def detect_tone_inconsistency(text: str) -> tuple[float, list[str]]:
        indicators = []
        score = 0.0
        
        professional_words = ['kindly', 'request', 'hereby', 'pursuant', 'regards', 
                             'esteemed', 'respected', 'dear sir']
        casual_words = ['bro', 'dude', 'yaar', 'man', 'lol', 'btw', 'asap', 'plz']
        
        text_lower = text.lower()
        
        has_professional = any(word in text_lower for word in professional_words)
        has_casual = any(word in text_lower for word in casual_words)
        
        if has_professional and has_casual:
            score += 0.30
            indicators.append("Tone inconsistency: formal + casual mix")
        
        return score, indicators
    
    @staticmethod
    def detect_authority_reward_combo(text: str) -> tuple[float, list[str]]:
        indicators = []
        score = 0.0
        
        authority_terms = ['government', 'rbi', 'bank manager', 'official', 
                          'police', 'court', 'income tax']
        reward_terms = ['prize', 'won', 'winner', 'lottery', 'cashback', 
                       'refund', 'reward', 'bonus']
        
        text_lower = text.lower()
        
        has_authority = any(term in text_lower for term in authority_terms)
        has_reward = any(term in text_lower for term in reward_terms)
        
        if has_authority and has_reward:
            score += 0.55
            indicators.append("CRITICAL: Authority + Reward combo (very strong fraud signal)")
        
        return score, indicators
    
    @staticmethod
    def detect_phrase_combinations(text: str) -> tuple[float, list[str]]:
        indicators = []
        score = 0.0
        
        dangerous_combos = [
            (['otp', 'pin', 'password'], ['urgent', 'immediate', 'now'], 0.55),
            (['bank', 'account'], ['blocked', 'suspended', 'freeze'], 0.50),
            (['refund', 'cashback'], ['click', 'link', 'verify'], 0.45),
            (['police', 'legal', 'fir'], ['payment', 'fine', 'amount'], 0.55),
            (['prize', 'won', 'lottery'], ['claim', 'verify', 'confirm'], 0.45),
            (['verify', 'confirm'], ['immediately', 'urgent', 'now'], 0.40)
        ]
        
        text_lower = text.lower()
        
        for group1, group2, combo_score in dangerous_combos:
            has_group1 = any(word in text_lower for word in group1)
            has_group2 = any(word in text_lower for word in group2)
            
            if has_group1 and has_group2:
                score += combo_score
                indicators.append(f"Dangerous combo: {group1[0]}+{group2[0]}")
        
        return min(score, 1.0), indicators
    
    @staticmethod
    def detect_politeness_masking(text: str) -> tuple[float, list[str]]:
        indicators = []
        score = 0.0
        
        politeness_words = ['please', 'kindly', 'dear', 'respectfully', 
                           'humbly', 'grateful', 'appreciate']
        
        text_lower = text.lower()
        politeness_count = sum(text_lower.count(word) for word in politeness_words)
        
        if politeness_count >= 3:
            score += 0.50
            indicators.append(f"Excessive politeness: {politeness_count} markers")
        elif politeness_count >= 2:
            score += 0.25
            indicators.append(f"Polite persuasion detected")
        
        return score, indicators
    
    @staticmethod
    def detect_structured_instructions(text: str) -> tuple[float, list[str]]:
        indicators = []
        score = 0.0
        
        step_patterns = [
            r'(?:step|stage|point)\s*[:\-]?\s*\d+',
            r'^\d+[\.\)]\s+',
            r'(?:first|second|third|finally|lastly)',
        ]
        
        step_count = sum(1 for pattern in step_patterns if re.search(pattern, text, re.IGNORECASE | re.MULTILINE))
        
        if step_count >= 2:
            score += 0.30
            indicators.append("Structured phishing instructions")
        
        return score, indicators
    
    @staticmethod
    def detect_confidentiality_manipulation(text: str) -> tuple[float, list[str]]:
        indicators = []
        score = 0.0
        
        confidentiality_phrases = [
            'dont tell', 'do not tell', 'keep confidential', 'keep secret',
            'private matter', 'dont inform', 'do not inform',
            'dont share', 'do not share', 'between us',
            'confidential', 'secret', 'dont let anyone know'
        ]
        
        text_lower = text.lower()
        
        for phrase in confidentiality_phrases:
            if phrase in text_lower:
                score += 0.65
                indicators.append("Confidentiality manipulation")
                break
        
        return score, indicators
