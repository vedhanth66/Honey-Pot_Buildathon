
import re

import logging
logger = logging.getLogger()

from .url_analyser import URLSecurityAnalyzer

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
