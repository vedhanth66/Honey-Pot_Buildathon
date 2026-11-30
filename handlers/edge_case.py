import re
import random

import logging
logger = logging.getLogger()

class EdgeCaseHandler:
    MAX_MESSAGE_LENGTH = 2000
    MIN_MESSAGE_LENGTH = 3
    
    CIPHER_PATTERNS = {
        'numeric': r'^[\d\s,.-]+$',
        'repeated_numbers': r'(\d+[\s,.-]){5,}'
    }
    
    GREETING_PATTERNS = r'^(hi+|hello+|hey+|namaste|namaskar|hlo+|sup|hola|whatsup|wassup|yo)\s*[!.]*$'
    
    HOMOGRAPH_CHARS = 'аеіорсухАВЕКМНОРСТХ'  # Cyrillic look-alikes (was mojibake in v1)
    
    @staticmethod
    def is_empty_or_too_short(message: str) -> tuple[bool, str|None]:
        if not message or len(message.strip()) == 0:
            return True, "I didn't receive any message. Could you please try again?"
        
        content = re.sub(r'[^\w\s]', '', message.strip())
        
        if len(content) <= EdgeCaseHandler.MIN_MESSAGE_LENGTH:
            if re.match(r'^[.,!?;:\-]+$', message.strip()):
                return True, random.choice([
                    "I didn't quite catch that. Could you please elaborate?",
                    "Kya kh rahe ho? Mujhe kuch samajh nahi aya.",
                    "Kya?? Could you please repeat?",
                    "What are you telling? I don't understand. Please explain more!"
                ])
            return True, "Hello! How can I help you today?"
        
        if len(message.strip()) < 20:
            urgency_keywords = ['urgent', 'now', 'immediately']
            authority_keywords = ['bank', 'police', 'rbi', 'government']
            financial_keywords = ['otp', 'pay', 'account', 'upi']
            
            msg_lower = message.lower()
            has_urgency = any(k in msg_lower for k in urgency_keywords)
            has_authority = any(k in msg_lower for k in authority_keywords)
            has_financial = any(k in msg_lower for k in financial_keywords)
            
            if (has_urgency and has_authority) or (has_urgency and has_financial):
                logger.info(f"Short malicious message detected: '{message}'")
                return False, None
        
        return False, None
    
    @staticmethod
    def is_greeting(message: str) -> tuple[bool, str|None]:
        if re.match(EdgeCaseHandler.GREETING_PATTERNS, message.lower().strip()):
            return True, random.choice([
                "Hello! How may I assist you?",
                "Namaste! Mein kya kar sakta hun?",
                "Kya chahiye tujhe?",
                "Hello? What do you need?"
            ])
        return False, None
    
    @staticmethod
    def detect_and_decode_cipher(message: str) -> str|None:
        if re.match(EdgeCaseHandler.CIPHER_PATTERNS['numeric'], message):
            numbers = re.findall(r'\d+', message)
            
            if len(numbers) < 5:
                return None
            
            try:
                decoded_chars = []
                for n in numbers:
                    num = int(n)
                    if 1 <= num <= 26:
                        decoded_chars.append(chr(64 + num))
                    elif num == 0:
                        decoded_chars.append(' ')
                    else:
                        decoded_chars.append('?')
                
                decoded = ''.join(decoded_chars)
                
                scam_keywords = ['urgent', 'bank', 'account', 'otp', 'password', 
                               'won', 'prize', 'verify', 'blocked', 'refund']
                
                if any(kw in decoded.lower() for kw in scam_keywords):
                    logger.warning(f"CIPHER DETECTED! Original: {message[:50]}... Decoded: {decoded}")
                    return decoded
                    
            except Exception as e:
                logger.debug(f"Cipher decode failed: {e}")
                
        return None
    
    @staticmethod
    def truncate_long_message(message: str) -> tuple[str, bool]:
        if len(message) <= EdgeCaseHandler.MAX_MESSAGE_LENGTH:
            return message, False
        
        logger.warning(f"Long message detected: {len(message)} chars")
        
        critical_keywords = ['otp', 'password', 'account', 'urgent', 'blocked', 
                           'verify', 'click', 'link', 'prize', 'won', 'bank',
                           'upi', 'refund', 'cashback', 'pay', 'transfer']
        
        sentences = re.split(r'[.!?]+', message)
        critical_sentences = []
        normal_sentences = []
        
        for sentence in sentences:
            if any(kw in sentence.lower() for kw in critical_keywords):
                critical_sentences.append(sentence.strip())
            else:
                normal_sentences.append(sentence.strip())
        
        result_parts = []
        current_length = 0
        
        for sent in critical_sentences[:8]:
            if current_length + len(sent) < EdgeCaseHandler.MAX_MESSAGE_LENGTH - 100:
                result_parts.append(sent)
                current_length += len(sent)
        
        remaining = EdgeCaseHandler.MAX_MESSAGE_LENGTH - current_length - 20
        if remaining > 200:
            beginning = message[:remaining//2]
            end = message[-remaining//4:]
            result_parts.append(beginning)
            result_parts.append(" [...content truncated...] ")
            result_parts.append(end)
        
        truncated = '. '.join(result_parts)
        return truncated[:EdgeCaseHandler.MAX_MESSAGE_LENGTH], True
