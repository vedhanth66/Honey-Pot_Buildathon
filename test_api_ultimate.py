import os
import requests
import json
import time
import random
from typing import List, Dict, Any
from datetime import datetime

API_URL = os.getenv('HONEYPOT_URL', 'http://127.0.0.1:8080/')

# API_URL = 'http://127.0.0.1:8080/'
HEALTH_URL = API_URL + "health"
API_KEY = os.getenv('API_KEY', '')

class Colors:
    HEADER = '\033[95m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    GREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'
    MAGENTA = '\033[35m'

SCENARIOS = [
    {
        "id": "SCAM_BANKING_01_DHIAUDIAUHSIUAHUISHPAHSHAPOUSA",
        "expected_persona": "Rajeshwari (Elderly)",
        "description": "Traditional Bank Account Block Threat - Contextual Variant",
        "messages": [
            "To avoid suspension, verify immediately at https://sbi-kyc-update-fast.com/login",
            "Kindly login using secure portal http://secure-sbi-verification.co.in",
            "For assistance contact support team at support@sbi-update.co.in",
            "Send confirmation mail to rbi.alert.department@gmail.com after update.",
            "Helpline number: +91-9876543210 available for 30 minutes only.",
            "You may also call +91 91234 56789 to complete KYC process.",
            "Confirm your identity by replying from registered email rajeshwari.verify@protonmail.com",
            "Refund will be processed to Account No: 012345678901 once verified.",
            "If primary account fails, use alternate A/C 000123456789 for confirmation.",
            "UPI verification option available at rajeshwari.sbi@oksbi for instant validation."
        ]
    },
    {
        "id": "SCAM_LOTTERY_02_AUSUAPUSHAUHSANDHJBHFVHFNJDIOWJUEHWHO_DKIWD",
        "expected_persona": "Priya (Youth)",
        "description": "WhatsApp Lottery/Prize Scam - Contextual Variant",
        "messages": [
            "Claim your 25 Lakh prize by visiting https://kbc-prize-claim.in/verify now.",
            "Submit details through secure link http://bit.ly/claim-25lakh before expiry.",
            "For prize confirmation email us at claim.prize2025@outlook.com urgently.",
            "Official communication only via kbc.lucky.draw@consultant.com.",
            "Contact Prize Officer at +91-9988776655 for verification.",
            "WhatsApp confirmation available on +919988776655 immediately.",
            "Processing fee must be transferred to UPI ID winner@paytm.",
            "Alternate payment option: luckywinner@oksbi for faster clearance.",
            "Payment receipt screenshot to be mailed at prize.release@protonmail.com.",
            "For escalations call 99887-76655 within 2 hours."
        ]
    },
    {
        "id": "SCAM_CORPORATE_03_IEWOHUEYJNQSUPQUPS",
        "expected_persona": "Arjun (Professional)",
        "description": "Corporate Refund Scam - Contextual Variant",
        "messages": [
            "Your refund is pending verification at http://refund-support-portal.com/verify?case=87921X",
            "Secure validation link: https://finresolve-refund.co/process",
            "Kindly confirm registered email at support-refund@finresolve.co.",
            "Provide alternate email arjun.accounts@consultmail.com for confirmation.",
            "For priority support contact +91-8877665544.",
            "Escalation helpline available at +91 80808 90909.",
            "Refund will be credited to Account Number 459876321004 upon approval.",
            "Secondary destination account 000998877665 may be used if primary fails.",
            "If opting for instant settlement use UPI ID arjun.refund@okhdfcbank.",
            "Payment acknowledgement must be sent to refund-clearance@proton.me."
        ]
    }
]


def print_banner():
    print(f"{Colors.HEADER}{'='*80}")
    print(f"ULTIMATE AGENTIC HONEY-POT TESTER")
    print(f"Target: {API_URL}")
    print(f"Time: {datetime.now().strftime('%H:%M:%S')}")
    print(f"{'='*80}{Colors.ENDC}\n")

def check_health():
    print(f"{Colors.CYAN}Checking System Health...{Colors.ENDC}", end=" ")
    try:
        start = time.time()
        resp = requests.get(HEALTH_URL, timeout=5)
        latency = (time.time() - start) * 1000
        
        if resp.status_code == 200:
            data = resp.json()
            print(f"{Colors.GREEN}ONLINE ({latency:.0f}ms){Colors.ENDC}")
            print(f"   └─ Active Sessions: {data.get('active_sessions', 0)}")
            print(f"   └─ Personas Loaded: {data.get('personas_loaded', 0)}")
            print(f"   └─ Gemini Configured: {data.get('gemini_configured', False)}")
            return True
        else:
            print(f"{Colors.FAIL}FAILED (Status: {resp.status_code}){Colors.ENDC}")
            return False
    except Exception as e:
        print(f"{Colors.FAIL}ERROR ({str(e)}){Colors.ENDC}")
        return False

def analyze_persona_response(text: str, expected: str):
    """Analyze if response matches expected persona"""
    text_lower = text.lower()
    detected = "Unknown"
    
    # Keyword heuristics
    if any(w in text_lower for w in ['beta', 'ji', 'samajh', 'confused', 'bete']):
        detected = "Rajeshwari (Elderly)"
    elif any(w in text_lower for w in ['meeting', 'email', 'busy', 'process', 'legitimate']):
        detected = "Arjun (Professional)"
    elif any(w in text_lower for w in ['yaar', 'mummy', 'papa', 'legit', 'dost']):
        detected = "Priya (Youth)"
        
    match_color = Colors.GREEN if expected.split()[0] in detected else Colors.WARNING
    return detected, match_color

def extract_intelligence_from_message(msg: str) -> Dict:
    """Extract intelligence from scammer message"""
    import re
    intel = {
        'urls': [],
        'phones': [],
        'amounts': [],
        'upi_ids': []
    }
    
    # Extract URLs
    urls = re.findall(r'https?://[^\s]+', msg)
    intel['urls'] = urls
    
    # Extract phone numbers
    phones = re.findall(r'\+91[\s-]?\d{10}|\b[6-9]\d{9}\b', msg)
    intel['phones'] = phones
    
    # Extract amounts
    amounts = re.finditer(r'(?:Rs\.?|₹)\s*(\d+(?:,\d{3})*)(?:\.(\d+))?\s*(lakh|lakhs|crore|crores)?', msg, re.IGNORECASE)
    int_amts = []

    for m in amounts:
        num = m.group(1).replace(',', '')
        dec = m.group(2) or '0'
        unit = m.group(3)

        amt = float(num + '.' + dec)

        if unit:
            u = unit.lower()
            if 'lakh' in u:
                amt *= 1_00_000
            elif 'crore' in u:
                amt *= 1_00_00_000

        int_amts.append(amt)

    intel['amounts'] = [f"Rs. {amt}" for amt in int_amts]
    
    # Extract UPI IDs
    upi = re.findall(r'[\w\.-]+@(?:paytm|oksbi|okicici|okaxis|okhdfcbank|ybl|ibl)', msg, re.IGNORECASE)
    intel['upi_ids'] = upi
    
    return intel

def run_scenario(scenario: Dict):
    session_id = f"TEST_{scenario['id']}_{int(time.time())}"
    print(f"\n{Colors.HEADER}▶ RUNNING SCENARIO: {scenario['description']}{Colors.ENDC}")
    print(f"   ├─ Session ID: {session_id}")
    print(f"   └─ Expected Persona: {Colors.BOLD}{scenario['expected_persona']}{Colors.ENDC}\n")
    
    history = []
    total_intel = {
        'urls': [],
        'phones': [],
        'amounts': [],
        'upi_ids': []
    }
    
    for i, msg_text in enumerate(scenario['messages']):
        print(f"{Colors.WARNING}🔴 [Scammer]:{Colors.ENDC} {msg_text}")
        
        # Extract intelligence from scammer message
        msg_intel = extract_intelligence_from_message(msg_text)
        for key in total_intel:
            total_intel[key].extend(msg_intel[key])
        
        # Show extracted intelligence
        if any(msg_intel.values()):
            print(f"   {Colors.MAGENTA} Intelligence in message:{Colors.ENDC}")
            if msg_intel['urls']:
                print(f"      └─ URLs: {', '.join(msg_intel['urls'])}")
            if msg_intel['phones']:
                print(f"      └─ Phones: {', '.join(msg_intel['phones'])}")
            if msg_intel['amounts']:
                print(f"      └─ Amounts: {', '.join(msg_intel['amounts'])}")
            if msg_intel['upi_ids']:
                print(f"      └─ UPI IDs: {', '.join(msg_intel['upi_ids'])}")
        
        # Construct Payload
        payload = {
            "sessionId": session_id,
            "message": {
                "sender": "scammer",
                "text": msg_text,
                "timestamp": int(time.time() * 1000)
            },
            "conversationHistory": history,
            "metadata": {
                "channel": "WhatsApp",
                "language": "English",
                "locale": "IN"
            }
        }
        
        try:
            start_ts = time.time()
            response = requests.post(
                f"{API_URL}/api/honeypot", 
                headers={"x-api-key": API_KEY, "Content-Type": "application/json"},
                json=payload,
                timeout=60
            )
            latency = (time.time() - start_ts) * 1000
            
            if response.status_code == 200:
                data = response.json()
                reply = data.get("reply", "")
                
                # Analyze Response
                detected_persona, p_color = analyze_persona_response(reply, scenario['expected_persona'])
                
                print(f"{Colors.GREEN}🟢 [Agent]  :{Colors.ENDC} {reply}")
                print(f"   {Colors.BLUE}└─ Latency: {latency:.0f}ms | Detected Tone: {p_color}{detected_persona}{Colors.ENDC}")
                
                # Update History
                history.append({"sender": "scammer", "text": msg_text, "timestamp": int(time.time()*1000)})
                history.append({"sender": "user", "text": reply, "timestamp": int(time.time()*1000)})
                
            else:
                print(f"{Colors.FAIL} API Error: {response.status_code} - {response.text}{Colors.ENDC}")
                break
                
        except Exception as e:
            print(f"{Colors.FAIL} Connection Error: {str(e)}{Colors.ENDC}")
            break
            
        time.sleep(1.5)
        print("-" * 80)
    
    # Show total intelligence gathered
    print(f"\n{Colors.MAGENTA} TOTAL INTELLIGENCE GATHERED:{Colors.ENDC}")
    total_items = sum(len(v) for v in total_intel.values())
    if total_items > 0:
        if total_intel['urls']:
            print(f"   ├─ URLs: {len(total_intel['urls'])} ({', '.join(set(total_intel['urls']))})")
        if total_intel['phones']:
            print(f"   ├─ Phone Numbers: {len(total_intel['phones'])} ({', '.join(set(total_intel['phones']))})")
        if total_intel['amounts']:
            print(f"   ├─ Amounts: {len(total_intel['amounts'])} ({', '.join(set(total_intel['amounts']))})")
        if total_intel['upi_ids']:
            print(f"   └─ UPI IDs: {len(total_intel['upi_ids'])} ({', '.join(set(total_intel['upi_ids']))})")
    else:
        print(f"   └─ {Colors.WARNING}No intelligence extracted{Colors.ENDC}")
    print()


if __name__ == "__main__":
    print_banner()
    
    if check_health():
        print(f"\n{Colors.BOLD} Starting {len(SCENARIOS)} Test Scenarios...{Colors.ENDC}")
        time.sleep(1)
        
        for scenario in SCENARIOS:
            run_scenario(scenario)
            time.sleep(2)
            
        print(f"\n{Colors.HEADER}{'='*80}")
        print(f" TEST SUITE COMPLETED")
        print(f"{'='*80}{Colors.ENDC}")
    else:
        print(f"\n{Colors.FAIL} Aborting tests due to health check failure.{Colors.ENDC}")
        print("Please ensure 'app_ultimate_fixed.py' is running: uvicorn app_ultimate_fixed:app --reload")