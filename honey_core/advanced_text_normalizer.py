import re
import unicodedata

import logging
logger = logging.getLogger()

class AdvancedTextNormalizer:
    
    HOMOGRAPH_MAP = {
        'а': 'a', 'е': 'e', 'і': 'i', 'о': 'o', 'р': 'p', 'с': 'c', 'у': 'y', 'х': 'x',
        'А': 'A', 'В': 'B', 'Е': 'E', 'К': 'K', 'М': 'M', 'Н': 'H', 'О': 'O', 'Р': 'P',
        'С': 'C', 'Т': 'T', 'Х': 'X', 'Ү': 'Y'
    }
    
    CHAR_SUBSTITUTIONS = {
        '0': 'o', '1': 'i', '3': 'e', '4': 'a', '5': 's', '7': 't', '8': 'b',
        '@': 'a', '$': 's', '!': 'i', '|': 'l', '9': 'g', '6': 'b'
    }
    
    # Performs aggressive normalization to defeat obfuscation techniques:
    # - Homoglyph substitution (Cyrillic → Latin)
    # - Leetspeak normalization
    # - Unicode cleanup
    # - Fragment stitching (e.g., "v e r i f y" → "verify")
    # This is critical for detecting adversarial scam messages.

    @staticmethod
    def normalize_aggressive(text: str) -> str:
        if not text:
            return text
        
        original = text
        
        normalized = ''
        for char in text:
            normalized += AdvancedTextNormalizer.HOMOGRAPH_MAP.get(char, char)
        text = normalized
        
        text = unicodedata.normalize('NFKD', text)
        text = ''.join(char for char in text if unicodedata.category(char) != 'Cf')
        
        text = re.sub(r'one\s+time\s+password', 'otp', text, flags=re.IGNORECASE)
        text = re.sub(r'one-time\s+password', 'otp', text, flags=re.IGNORECASE)
        text = re.sub(r'onetime\s+password', 'otp', text, flags=re.IGNORECASE)
        
        text = re.sub(r'(\w)\s+(\w)\s+(\w)', r'\1\2\3', text)
        text = re.sub(r'(\w)\s+(\w)', r'\1\2', text)
        
        text = re.sub(r'(\w)[.\-_](\w)', r'\1\2', text)
        
        for old, new in AdvancedTextNormalizer.CHAR_SUBSTITUTIONS.items():
            text = text.replace(old, new)
        
        text = re.sub(r'(.)\1{2,}', r'\1\1', text)
        
        text = re.sub(r'[!?]{2,}', '!', text)
        
        if text != original:
            logger.info(f"Normalized: '{original[:50]}' -> '{text[:50]}'")
        
        return text
    
    @staticmethod
    def detect_word_fragments(text: str) -> tuple[bool, list[str]]:
        suspicious_keywords = [
            'verify', 'urgent', 'account', 'password', 'otp', 'bank', 
            'blocked', 'suspended', 'click', 'link', 'prize', 'won', 'refund'
        ]
        
        collapsed = re.sub(r'\s+', '', text.lower())
        
        found_fragments = []
        for keyword in suspicious_keywords:
            if keyword in collapsed and keyword not in text.lower():
                found_fragments.append(keyword)
        
        return len(found_fragments) > 0, found_fragments
    
    @staticmethod
    def detect_reverse_text(text: str) -> tuple[bool, str]:
        if len(text) > 100:
            return False, ""
        
        reversed_text = text[::-1].lower()
        
        dangerous_keywords = ['otp', 'password', 'urgent', 'bank', 'account', 
                            'verify', 'click', 'blocked', 'prize', 'tpircs', 'nepo', 'drowssap']
        
        for keyword in dangerous_keywords:
            if keyword in reversed_text:
                logger.warning(f"REVERSED TEXT DETECTED: '{text}' -> '{reversed_text}'")
                return True, reversed_text
        
        return False, ""
