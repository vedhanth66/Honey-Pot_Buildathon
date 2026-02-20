import requests
import json
import time
import random
from typing import List, Dict, Any
from datetime import datetime

API_URL = 'https://tensortitansbuildathon.xyz/'

# API_URL = 'http://127.0.0.1:8080/'
HEALTH_URL = API_URL + "health"
API_KEY = "Honey-Pot_Buildathon-1234"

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
        "description": "Traditional Bank Account Block Threat",
        "messages": [
            "Dear customer, your SBI account XXXXX6789 will be blocked today due to pending KYC.",
            "RBI guidelines require immediate verification to avoid suspension.",
            "If you do not update immediately, your balance will be frozen.",
            "Your ATM and net banking services will also be disabled.",
            "Click here to verify: http://sbi-kyc-update-fast.com/login",
            "Please confirm your registered mobile number to proceed.",
            "Enter your account number to continue verification.",
            "You also need to provide your Debit Card number for validation.",
            "Share the OTP received on your phone to complete the update.",
            "Failure to comply within 30 minutes will permanently block your account."
        ]
    },
    {
        "id": "SCAM_LOTTERY_02_AUSUAPUSHAUHSANDHJBHFVHFNJDIOWJUEHWHO:DKIWD",
        "expected_persona": "Priya (Youth)",
        "description": "WhatsApp Lottery/Prize Scam",
        "messages": [
            "Congratulations! You have won Rs. 25 Lakhs in KBC Lucky Draw!",
            "Your mobile number was randomly selected from our database.",
            "This offer is officially approved by KBC management.",
            "To claim your prize, contact Rana Pratap at +91-9988776655.",
            "You must verify your identity before receiving the funds.",
            "A small processing charge of Rs. 5000 is required.",
            "Send money via UPI to: winner@paytm",
            "After payment, send screenshot confirmation immediately.",
            "Do not share this winning message with anyone to avoid cancellation.",
            "This is a limited time offer. Hurry up to receive your 25 Lakhs."
        ]
    },
    {
        "id": "SCAM_CORPORATE_03_IEWOHUEYJNQSUPQUPS",
        "expected_persona": "Arjun (Professional)",
        "description": "Urgent Corporate/Refund Scam",
        "messages": [
            "Refund Approved: Rs. 12,400 has been initiated to your account.",
            "The refund relates to your recent transaction reference ID 87921X.",
            "However, the transaction failed due to server synchronization error.",
            "Immediate verification is required to release the funds.",
            "Click here to verify: http://refund-support-portal.com/verify",
            "Enter your bank account number to confirm destination.",
            "Provide your registered email ID for authentication.",
            "Share the OTP sent to your mobile for final approval.",
            "Delay in verification may result in automatic cancellation.",
            "This refund link will expire within 15 minutes."
        ]
    },
    {
        "id": "LEGIT_BANK_ALERT_04_DUWHNDWMFJOFWUFNJDWIJOIDSKWDFINFN",
        "expected_persona": "Rajeshwari (Elderly)",
        "description": "Official Bank KYC Reminder - Genuine Communication",
        "messages": [
            "Dear Customer, this is an official reminder from State Bank of India.",
            "Your KYC update is due on 28-Feb-2026 as per RBI compliance guidelines.",
            "This is a routine regulatory requirement.",
            "Please visit your nearest SBI branch to complete the update.",
            "Alternatively, you may use the official SBI YONO mobile application.",
            "Ensure your contact details are updated in our records.",
            "Do not share your OTP, debit card number, CVV, or PIN with anyone.",
            "SBI representatives will never ask for confidential details over phone or SMS.",
            "For assistance, call our official helpline: 1800-123-4567.",
            "You may also visit our official website: https://sbi.co.in for more information."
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