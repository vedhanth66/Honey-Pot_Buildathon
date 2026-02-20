import re

from urllib.parse import urlparse

from typing import Any

import logging
logger = logging.getLogger()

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
    
    def analyze_url_security(self, url: str) -> dict[str, Any]:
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

