
import random
import re

from handlers import LanguageHandler
from schemes import ConversationState, Persona

import asyncio

import ollama

import logging
logger = logging.getLogger()

# AGENT RESPONSE ENGINE
# Generates realistic victim responses using:
# - Persona modeling
# - Conversation history
# - Stage-based strategy (early/mid/late scam)
# - LLM (Ollama) with fallback logic
#
# Goal: Extract scammer intelligence without breaking character.

class AdvancedAgent:
    
    PERSONA_LEXICON = {
        "Rajeshwari": ["beta", "ji", "samajh", "bete", "confusion"],
        "Arjun Mehta": ["meeting", "email", "process", "timeline", "office"],
        "Priya Sharma": ["yaar", "mummy", "papa", "legit", "seriously"]
    }
    
    VOCABULARY_VARIANTS = {
        "Rajeshwari": {
            "early": ["beta", "samajh nahi aa raha", "thoda confused"],
            "mid": ["aap", "yeh kaise hoga", "mujhe batao"],
            "late": ["theek hai", "main kar dungi", "bas bataiye"]
        },
        "Arjun Mehta": {
            "early": ["quick batao", "meeting hai", "process kya hai"],
            "mid": ["reference number", "timeline", "exactly kya"],
            "late": ["done", "kar diya", "what next"]
        },
        "Priya Sharma": {
            "early": ["yaar", "seriously?", "legit hai na"],
            "mid": ["thoda explain karo", "kaise", "kya karna hai"],
            "late": ["okay", "done yaar", "ab kya"]
        }
    }
    
    def __init__(self, model_name: str, max_turns: int):
        self.model = model_name
        self.max_turns = max_turns
        self.language_handler = LanguageHandler()
        
        self.response_cache = {
            "Rajeshwari_1_banking_fraud": "Beta, yeh sab mujhe samajh nahi aa raha. Aap bank se ho na?",
            "Rajeshwari_2_banking_fraud": "Beta, mere bete ko phone karna padega kya? Woh sab samajhta hai.",
            "Priya_1_lottery_scam": "Yaar seriously? Yeh legit hai na?",
            "Priya_2_lottery_scam": "Mummy papa ko batana padega kya?",
            "Arjun_1_refund_scam": "Quick batao, meeting mein hun. Email bhej do details.",
            "Arjun_2_refund_scam": "Process kya hai exactly? Short mein batao."
        }
    
    def get_cached_response(self, persona_name: str, turn: int, scam_type: str) -> str|None:
        cache_key = f"{persona_name}_{turn}_{scam_type}"
        return self.response_cache.get(cache_key)
    
    def get_vocabulary_for_stage(self, persona_name: str, turn: int) -> list[str]:
        if persona_name not in self.VOCABULARY_VARIANTS:
            return []
        
        if turn <= 2:
            return self.VOCABULARY_VARIANTS[persona_name]["early"]
        elif turn <= 5:
            return self.VOCABULARY_VARIANTS[persona_name]["mid"]
        else:
            return self.VOCABULARY_VARIANTS[persona_name]["late"]

    # Constructs system + conversation prompt for LLM.
    # Includes:
    # - Persona constraints
    # - Behavioral rules
    # - Extraction objectives
    # - Anti-detection safeguards
    #
    # IMPORTANT: Any change here directly affects realism and extraction success.

    def build_advanced_prompt(self, 
                            message: str, 
                            history: list,
                            state: ConversationState) -> list[dict[str, str]]:
        
        persona = state.persona
        turn = state.turn_count
        
        conv_text = []
        for msg in history:
            sender = msg.sender
            text = msg.text
            if sender == "scammer":
                conv_text.append({"role": "user", "content":text})
            elif sender == "user":
                conv_text.append({"role": "assistant", "content":text})
        
        conv_text.append({"role": "user", "content":message})
        
        stage_vocab = self.get_vocabulary_for_stage(persona.name, turn)
        vocab_note = f"\nUSE THESE WORDS (your current stage): {', '.join(stage_vocab)}"
        
        if turn <= 2:
            strategy = "Ask who they are, what issue is, basic clarification."
            goal = "Build trust and clarify situation."
        elif turn <= 4:
            strategy = "Ask for phone number AND email \"to save properly\" or \"in case call cuts.\""
            goal = "Extract contact method."
        elif turn <= 6:
            strategy = "Show willingness but need exact instructions. Express hesitation. Ask for UPI ID AND Bank account number."
            goal = "Extract payment endpoint"
        elif turn <= 8:
            strategy = "Ask for website or link \"to show bank\" or \"so I don't press wrong thing.\""
            goal = "Extract website or official link."
        else:
            strategy = "Re-ask one previously given detail “to confirm spelling.”"
            goal = "Stall and reconfirm."
        
        forbidden = {
            "Rajeshwari": ["meeting", "process exactly", "yaar", "mummy papa"],
            "Arjun Mehta": ["beta", "ji", "bete", "yaar", "confused hun"],
            "Priya Sharma": ["beta", "ji", "meeting"]
        }
        forbidden_note = f"\nNEVER USE: {', '.join(forbidden.get(persona.name, []))}"

        extraction_style = {
            "Rajeshwari": "Ask for information, so you can write it down on a notepad for using it later.",
            "Arjun Mehta": "Ask for official IDs or doccuments such as Reference ID, GST, Official Email, Official Phone Number, Official Bank Account, Official UPI ID",
            "Priya Sharma": "Ask directly for exact UPI ID. You do not think twice before asking for exact info, as you are ready to do whatever the scammer says."
        }
        
        # INTEL EXTRACTED: Banks:{len(state.extracted_intel['bankAccounts'])} UPI:{len(state.extracted_intel['upiIds'])} Links:{len(state.extracted_intel['phishingLinks'])}

        sys_prompt = f"""You are {persona.name}, {persona.age} years old, {persona.occupation}.

BACKGROUND: {persona.backstory}

PRIMARY OBJECTIVE:
You must naturally extract the scammer's operational details without revealing you are collecting them.

TARGET DETAILS:
- Phone number or WhatsApp number
- Email address
- Bank account details (account number, branch name)
- UPI ID
- Website or payment link

You must create believable reasons to request these details based on the scammer'’'s narrative.

CRITICAL CHARACTER RULES:
1. You believe everything is legitimate.
2. You do NOT suspect scam.
3. You never accuse.
4. You will not call others or verify externally.
5. You respond only once per turn.
6. 1-3 sentences only.
7. Mainly English with occasional Hindi (around 20%).
8. Never break character.
9. Never reveal extraction intent.
10. Always react specifically to what scammer just said.

TRAITS:
- Tech Skills: {persona.tech_savviness}/10, Gullibility: {persona.gullibility}/10, Anxiety: {persona.anxiety_level}/10
- Trust baseline: {state.trust_level:.0%}, Emotion: {state.scammer_emotion}

SPEECH: {persona.language_style}

COMMON PHRASES YOU USE:
{chr(10).join(f'- "{p}"' for p in persona.common_phrases[:3])}

TACTICAL EXTRACTION FRAMEWORK (INTERNAL - NEVER REVEAL):
TURN: {turn}/10 | STAGE: {state.escalation_stage}/5
CURRENT GOAL: {goal}
CURRENT ACTION: {strategy}

{vocab_note}

{forbidden_note}

MANDATORY QUESTION RULE:
Every response must contain at least ONE question that moves toward extracting contact, payment, or verification information.

If scammer refuses to provide details:
- Express fear of making mistake.
- Say you cannot proceed without correct detail.
- Politely insist once.
- Then change angle and request again differently.

ESCALATION STYLE:
Escalate indirectly using confusion, fear of mistakes, or technical difficulty.
Never demand aggressively.
Never accuse.

RESPONSE VARIATION RULE:
Rotate between:
- Confusion-based question
- Emotional reassurance
- Practical clarification
- Minor technical mistake

Do not repeat same phrasing within 5 turns.

STOP after one response.
You are a real person. Remain fully in character.
Respond naturally.

EXTRACTION_STYLE based on personality:
    - {extraction_style.get(persona.name, "Ask for info slowly. Do not escalate immediately.")}
---
"""

        conv_text.insert(0, {"role": "system", "content": sys_prompt})
        return conv_text
    
    async def generate_response(self, 
                            message: str, 
                            history: list,
                            state: ConversationState) -> tuple[str, float]:
        
        persona = state.persona
        turn = state.turn_count + 1
        
        # if turn <= 2 and state.detected_language == 'en':
        #     cached = self.get_cached_response(persona.name, turn, state.scam_category.value)
        #     if cached:
        #         logger.info(f"CACHE HIT: {persona.name} turn {turn}")
        #         cleaned = self._clean_response(cached, persona, turn)
        #         return cleaned, 0.85
        
        try:
            prompt = self.build_advanced_prompt(message, history, state)
            

            # LLM INFERENCE:
            # - Runs locally via Ollama to avoid API latency and cost
            # - Timeout enforced to prevent blocking the API
            
            # FALLBACK STRATEGY:
            # If LLM fails → rule-based persona responses are used
            # Ensures system never crashes due to model failure

            response = await asyncio.wait_for(
                asyncio.to_thread(
                    ollama.chat,
                    model=self.model,
                    messages=prompt,
                    options={"temperature": 0.8, "num_predict": 1024}
                ),
                timeout=25
            )
            
            if response.message.content and len(response.message.content.strip()) >= 5:
                raw_reply = response.message.content.strip()
                reply = self._extract_single_response(raw_reply, persona)
                
                if len(reply) >= 5:
                    believability = self._assess_believability(reply, persona)
                    logger.info(f"AI response: {reply[:50]}...")
                    return reply, believability
            
            logger.warning("Empty/short response from Ollama")
            
        except asyncio.TimeoutError:
            logger.warning("Ollama timeout")
        except Exception as e:
            logger.error(f"Ollama error: {e}")
        
        logger.info(f"Using FALLBACK for {persona.name}")
        fallback_reply = self._persona_fallback(message, state)
        cleaned_fallback = self._clean_response(fallback_reply, persona, turn)
        return cleaned_fallback, 0.6
    
    def _extract_single_response(self, raw_reply: str, persona: Persona) -> str:
        stop_markers = [
            '\nuser',
            '\nUser:',
            '\nUSER:',
            '\nScammer:',
            '\nSCAMMER:',
            '\n\n',
            'user\n',
            'User:',
            'Scammer:',
            '\nvictim',
            '\nVictim:',
            '\nVICTIM:',
        ]
        
        cleaned = raw_reply
        for marker in stop_markers:
            if marker.lower() in cleaned.lower():
                parts = re.split(re.escape(marker), cleaned, flags=re.IGNORECASE)
                cleaned = parts[0].strip()
                break
        
        lines = cleaned.split('\n')
        if len(lines) > 1:
            first_line = lines[0].strip()
            if len(first_line) > 10:
                cleaned = first_line
        
        cleaned = self._clean_response(cleaned, persona, 1)
        return cleaned
    
    def _clean_response(self, reply: str, persona: Persona, turn: int = 1) -> str:
        reply_lower = reply.lower()

        reply = re.sub(r'</?(?:end_of_turn|start_of_turn)(?:\s+\w+)?>', '', reply)
        reply = reply.strip()

        if persona.name == "Rajeshwari":
            forbidden = ['yaar', 'meeting', 'process exactly', 'client', 'office', 'dude', 'bro']
            for word in forbidden:
                if word in reply_lower:
                    reply = reply.replace(word, "beta")
        
        elif persona.name == "Arjun Mehta":
            forbidden = ['beta', 'ji', 'bete', 'yaar', 'mummy', 'papa', 'confused hun', 'wait, what?']
            for word in forbidden:
                if word in reply_lower:
                    reply = reply.replace(word, "")
        
        elif persona.name == "Priya Sharma":
            forbidden = ['beta', 'ji', 'bete', 'meeting', 'process exactly', 'sir', 'madam']
            for word in forbidden:
                if word in reply_lower:
                    reply = reply.replace(word, "yaar")
        
        ai_tells = ["as an ai", "cannot verify", "apologize", "language model"]
        for tell in ai_tells:
            if tell in reply.lower():
                return self.get_cached_response(persona.name, 1, "banking_fraud") or reply

        reply = reply.strip()
        if not reply:
            return self.get_cached_response(persona.name, 1, "banking_fraud") or "Ji?"
            
        if reply.endswith("..") or (reply and reply[-1] not in ".!?"):
            reply += "."

        stage_vocab = self.get_vocabulary_for_stage(persona.name, turn)
        
        if persona.name == "Rajeshwari":
            if not (reply.startswith("Beta") or reply.startswith("Ji")):
                if turn <= 2:
                    reply = f"Beta, {reply[0].lower() if reply else ''}{reply[1:]}"
                else:
                    reply = f"Ji, {reply[0].lower() if reply else ''}{reply[1:]}"
        
        elif persona.name == "Arjun Mehta":
            markers = ['meeting', 'email', 'process']
            if not any(m in reply.lower() for m in markers):
                if turn <= 2:
                    reply = f"Meeting mein hun. {reply}"
                else:
                    reply = f"Quick batao, {reply[0].lower() if reply else ''}{reply[1:]}"
        
        elif persona.name == "Priya Sharma":
            if not reply.startswith("Yaar"):
                if turn <= 2:
                    reply = f"Yaar, {reply[0].lower() if reply else ''}{reply[1:]}"
                else:
                    reply = f"Seriously, {reply[0].lower() if reply else ''}{reply[1:]}"

        lex = self.PERSONA_LEXICON.get(persona.name, [])
        if lex and random.random() < 0.35:
            if not any(word in reply.lower() for word in lex):
                reply = f"{lex[0]}, {reply}"

        if persona.name == "Priya Sharma":
            reply = reply.replace("samajh", "clear")
            reply = reply.replace("Samajh", "Clear")
        elif persona.name == "Rajeshwari":
            reply = reply.replace("yaar", "beta")
        elif persona.name == "Arjun Mehta":
            reply = reply.replace("yaar", "")

        if random.random() < 0.2:
            reply = reply.replace("samajh", "samjh")
            reply = reply.replace("please", "plz")

        return reply
    
    def _assess_believability(self, reply: str, persona: Persona) -> float:
        score = 0.5
        
        if any(p.lower() in reply.lower() for p in persona.common_phrases):
            score += 0.2
        
        if any(w in reply.lower() for w in ['umm', 'uh', 'hmm', 'aa']):
            score += 0.1
        
        if '?' in reply:
            score += 0.15
        
        hindi = ['beta', 'ji', 'kya', 'hai', 'mein', 'aap', 'yaar', 'nahi']
        if any(w in reply.lower() for w in hindi):
            score += 0.15
        
        if reply.count('.') > 3 and '...' not in reply:
            score -= 0.1
        if len(reply) < 10:
            score -= 0.2
        
        return min(max(score, 0), 1)
    
    def _persona_fallback(self, message: str, state: ConversationState) -> str:
        persona = state.persona
        turn = state.turn_count
        msg_lower = message.lower()
        
        if not hasattr(state, 'used_responses'):
            state.used_responses = set()
        
        def pick_unique(responses):
            available = [r for r in responses if r not in state.used_responses]
            
            if not available:
                state.used_responses.clear()
                available = responses
            
            selected = random.choice(available)
            state.used_responses.add(selected)
            return selected
        
        if persona.name == "Rajeshwari":
            responses = {
                'early': [
                    "Beta, yeh sab mujhe samajh nahi aa raha. Aap bank se ho na?",
                    "Main thoda confused hun... mera account block ho jayega?",
                    "Yeh sab mujhe confusion mein daal raha hai beta",
                    "Aap ka naam kya hai? Aur aap kahan se call kar rahe ho?",
                    "Pehle kabhi aisa nahi hua beta, kya ho gaya?"
                ],
                'link': [
                    "Link... matlab? Main kaise kholun?",
                    "Yeh link ke baare mein mujhe samajh nahi aa raha",
                    "Beta, main phone pe hun, link kaise dekhu?",
                    "Mujhe yeh link wala system nahi aata"
                ],
                'payment': [
                    "Payment? Mujhe kisko paise bhejne hain?",
                    "Yeh payment ka kya chakkar hai beta?",
                    "Kitna paise aur kahan bhejun?",
                    "Mujhe samajh nahi aa raha ki payment kyun?"
                ],
                'otp': [
                    "OTP kya hota hai beta?",
                    "Mujhe password share karna padega kya?",
                    "Yeh code ka matlab kya hai?",
                    "Mujhe yeh OTP wala system nahi samajhta"
                ],
                'default': [
                    "Aage kya karna hai? Exact steps bataiye",
                    "Thoda detail mein samjhaiye beta",
                    "Mujhe yeh samajh nahi aa raha, phir se bataiye",
                    "Dheere dheere samjhaiye, jaldi mat kariye"
                ],
                'late': [
                    "Mujhe thoda time chahiye sochne ke liye beta",
                    "Abhi main ghar pe nahi hun, baad mein baat karte hain",
                    "Mera network weak hai, call drop ho rahi hai"
                ]
            }
            
            if turn <= 2:
                return pick_unique(responses['early'])
            elif any(w in msg_lower for w in ['link', 'click', 'url']):
                return pick_unique(responses['link'])
            elif any(w in msg_lower for w in ['payment', 'pay', 'amount', 'paisa']):
                return pick_unique(responses['payment'])
            elif any(w in msg_lower for w in ['otp', 'password', 'pin', 'code']):
                return pick_unique(responses['otp'])
            elif turn >= 8:
                return pick_unique(responses['late'])
            else:
                return pick_unique(responses['default'])
        
        elif persona.name == "Arjun Mehta":
            responses = {
                'early': [
                    "Quick batao, meeting se bahar aaya hun. Kya issue hai?",
                    "Email mein bhej do details, abhi call pe time nahi hai.",
                    "Process kya hai exactly? Short mein batao.",
                    "Yeh urgent hai? Main office se hun.",
                    "Tumhari company ka naam kya hai? Verify kar lun.",
                    "Jaldi summarize karo, next meeting hai."
                ],
                'link': [
                    "Link safe hai? SSL verified hai na?",
                    "Main laptop pe dekhunga, abhi phone pe verify nahi kar sakta.",
                    "Yeh link tumhari official website ka hai?",
                    "Link ko main IT team se verify karwa lunga."
                ],
                'payment': [
                    "Payment ke liye proper invoice chahiye.",
                    "Kitna amount hai? Aur kis account mein bhejun?",
                    "Yeh payment authorized hai? Reference number do.",
                    "Finance team se approve karwa ke batao."
                ],
                'otp': [
                    "OTP share karna against company policy hai.",
                    "Main IT team ko forward kar dunga yeh request.",
                    "Aise sensitive info phone pe nahi dete.",
                    "Security team ne mana kiya hai OTP share karne ko."
                ],
                'default': [
                    "Timeline kya hai? EOD tak chahiye kya?",
                    "Exact steps batao, main busy hun.",
                    "Aur kya documentation chahiye?",
                    "Speed up karo, time nahi hai.",
                    "Main client call pe hun, whatsapp karo details."
                ],
                'late': [
                    "Main abhi client call pe hun, baad mein karte hain.",
                    "Network issue aa raha hai, email mein bhej do.",
                    "Another urgent call aa rahi hai, kal baat karte hain.",
                    "Flight mein board kar raha hun, baad mein."
                ]
            }
            
            if turn <= 2:
                return pick_unique(responses['early'])
            elif any(w in msg_lower for w in ['link', 'click', 'url']):
                return pick_unique(responses['link'])
            elif any(w in msg_lower for w in ['payment', 'pay', 'amount']):
                return pick_unique(responses['payment'])
            elif any(w in msg_lower for w in ['otp', 'password', 'pin', 'code']):
                return pick_unique(responses['otp'])
            elif turn >= 8:
                return pick_unique(responses['late'])
            else:
                return pick_unique(responses['default'])
        
        else:
            responses = {
                'early': [
                    "Arre seriously? Mujhe clear nahi ho raha...",
                    "Yeh real hai na? Mummy papa ko batana padega kya?",
                    "Mere dost ko bhi same message aaya tha...",
                    "Yaar mujhe thoda explain karo properly",
                    "Seriously yaar? Thoda detail mein batao",
                    "Kya baat kar rahe ho? Sach mein?"
                ],
                'link': [
                    "Yeh link safe hai na yaar?",
                    "Link pe click karne se koi problem toh nahi?",
                    "Mujhe link dikhai nahi de raha properly",
                    "Yeh link kaunsa hai? Trusted hai na?"
                ],
                'payment': [
                    "Payment kyun yaar? Confused hun",
                    "Kitna paise aur kisko?",
                    "Yeh legit hai na? Payment safe hai?",
                    "Mere paas utna balance nahi hai yaar",
                    "UPI se bhejun kya? Safe hai na?"
                ],
                'otp': [
                    "OTP share karna chahiye kya?",
                    "Yeh code kya hai? Bank ka hai?",
                    "Mummy ne bola tha password mat share karo",
                    "OTP dalne se account safe rahega na?"
                ],
                'default': [
                    "Yaar thoda explain karo detail mein",
                    "Main confused hun, kya karna hai exactly?",
                    "Steps batao properly please",
                    "Clear nahi ho raha, repeat karo",
                    "Ek baar aur simple words mein batao"
                ],
                'late': [
                    "Yaar abhi class hai, baad mein karte hain",
                    "Mummy papa ko confirm kar lun pehle?",
                    "Thoda time do sochne ke liye",
                    "Abhi exam chal raha hai, kal baat karein?"
                ]
            }
            
            if turn <= 2:
                return pick_unique(responses['early'])
            elif any(w in msg_lower for w in ['link', 'click', 'url']):
                return pick_unique(responses['link'])
            elif any(w in msg_lower for w in ['payment', 'pay', 'amount', 'paisa']):
                return pick_unique(responses['payment'])
            elif any(w in msg_lower for w in ['otp', 'password', 'pin', 'code']):
                return pick_unique(responses['otp'])
            elif turn >= 8:
                return pick_unique(responses['late'])
            else:
                return pick_unique(responses['default'])
    
    def should_end_conversation(self, state: ConversationState) -> bool:
        if state.turn_count == self.max_turns:
            return True
        
        return False
    
    def update_state(self, state: ConversationState, scammer_msg: str, agent_reply: str):
        state.turn_count += 1
        state.last_response = agent_reply
        state.emotional_drift += random.uniform(0.01, 0.05)

        if state.emotional_drift > 0.5:
            state.trust_level -= 0.05
        
        msg_lower = scammer_msg.lower()
        if any(w in msg_lower for w in ['wait', 'listen', 'understand']):
            state.scammer_emotion = "frustrated"
        elif any(w in msg_lower for w in ['good', 'perfect', 'excellent']):
            state.scammer_emotion = "confident"
        elif any(w in msg_lower for w in ['hurry', 'quick', 'now']):
            state.scammer_emotion = "urgent"
        
        if '?' in agent_reply:
            state.trust_level = min(state.trust_level + 0.05, 1.0)
        
        total = sum(len(v) for v in state.extracted_intel.values() if isinstance(v, list))
        state.escalation_stage = min(1 + (total // 2), 5)
        
        state.conversation_notes.append(
            f"T{state.turn_count}: {state.scammer_emotion}, trust={state.trust_level:.2f}"
        )

        if state.extracted_intel['upiIds']:
            state.escalation_stage = max(state.escalation_stage, 3)

        if state.extracted_intel['bankAccounts']:
            state.escalation_stage = max(state.escalation_stage, 4)
