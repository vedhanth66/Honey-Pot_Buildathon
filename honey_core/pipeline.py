"""Honeypot message-processing pipeline (revision v2).

Shared by the FastAPI service (main.py) and the evaluation harness (eval/),
so that every reported number is produced by exactly the code that serves
requests. Stage order:

  1. edge cases: empty/short message, greeting, A1Z26 numeric cipher
  2. language identification (+ translation to English for detection)
  3. long-message truncation (detection copy only)
  4. scam detection on the detection copy
  5. routing: if the session has not been flagged and the message is not
     classified as a scam -> neutral, non-persona acknowledgement (no LLM);
     otherwise the session is flagged (sticky) and the persona engages
  6. intelligence extraction on the counter-party's raw text
  7. persona response generation (+ back-translation)
  8. state update; termination at MAX_TURNS

process() returns a dict carrying every intermediate value so the harness
can log a complete per-turn record.
"""
from __future__ import annotations

import random
import time
from datetime import datetime

from handlers import EdgeCaseHandler, LanguageHandler
from schemes import ConversationState, Message, PersonaSelector
from .adv_detector import AdvancedDetector
from .context_intelligence import ContextIntelligenceAnalyzer
from .intelligence_extractor import IntelligenceExtractor
from .advanced_agent import AdvancedAgent

NEUTRAL_REPLIES = [
    "Okay, thank you for the information.",
    "Noted, thanks.",
    "Thanks for letting me know.",
    "Alright, I will check it from my side.",
]


def merge_intel(store: dict, new: dict):
    for key, val in new.items():
        if key == 'urlRiskAnalysis':
            seen = {d.get('url') for d in store.setdefault(key, [])}
            for d in val:
                if d.get('url') not in seen:
                    store[key].append(d)
                    seen.add(d.get('url'))
        elif key == 'domainRiskScore':
            store[key] = max(store.get(key, 0), val)
        elif isinstance(val, list):
            cur = store.setdefault(key, [])
            for v in val:
                if v not in cur:
                    cur.append(v)


class HoneypotPipeline:
    def __init__(self, detector: AdvancedDetector | None = None, agent: AdvancedAgent | None = None,
                 language: LanguageHandler | None = None, max_turns: int = 10, neutral_routing: bool = True,
                 use_persona_llm: bool = True):
        self.context = ContextIntelligenceAnalyzer()
        self.detector = detector or AdvancedDetector(self.context)
        self.agent = agent or AdvancedAgent(max_turns=max_turns)
        self.language = language or LanguageHandler()
        self.extractor = IntelligenceExtractor()
        self.edge = EdgeCaseHandler()
        self.max_turns = max_turns
        self.neutral_routing = neutral_routing
        self.use_persona_llm = use_persona_llm
        self.sessions: dict[str, ConversationState] = {}

    async def process(self, session_id: str, text: str, history: list[Message]) -> dict:
        t0 = time.perf_counter()
        rec: dict = {"session_id": session_id, "input": text, "ts": datetime.now().isoformat()}

        empty, resp = self.edge.is_empty_or_too_short(text)
        if empty:
            rec.update(route="edge_empty", reply=resp, scam_detected=False, latency_ms=(time.perf_counter() - t0) * 1000)
            return rec
        greet, resp = self.edge.is_greeting(text)
        if greet and session_id not in self.sessions:
            rec.update(route="edge_greeting", reply=resp, scam_detected=False, latency_ms=(time.perf_counter() - t0) * 1000)
            return rec
        decoded = self.edge.detect_and_decode_cipher(text)
        if decoded:
            rec["cipher_decoded"] = decoded
            text = decoded

        lang, lang_name = self.language.detect_language(text)
        det_text = text
        rec["translation_ms"] = 0.0
        # v3 detects natively (multilingual encoder) -> no translation call needed for detection
        if lang not in ('en', 'unknown') and self.detector.mode != "v3":
            det_text = self.language.translate_for_detection(text, lang)
            rec["translation_ms"] = self.language.last_translation_ms
        det_text, truncated = self.edge.truncate_long_message(det_text)
        rec.update(language=lang, detection_text=det_text, truncated=truncated)

        t_det = time.perf_counter()
        det = self.detector.detect(det_text, history, session_id)
        rec["detection_ms"] = (time.perf_counter() - t_det) * 1000
        rec["detection"] = {"is_scam": det.is_scam, "confidence": det.confidence, "category": det.category.value,
                            "threat_level": det.threat_level, "indicators": det.indicators,
                            "guard_fired": det.advanced_scores.get('guard_fired')}

        state = self.sessions.get(session_id)
        if state is None:
            state = ConversationState(session_id=session_id, persona=PersonaSelector.select(det.category),
                                      scam_category=det.category, detected_language=lang, language_name=lang_name)
            self.sessions[session_id] = state
        state.max_confidence = max(state.max_confidence, det.confidence)
        state.detection_confidence = det.confidence
        state.threat_level = det.threat_level

        if det.is_scam and not state.scam_flagged:
            state.scam_flagged = True
            # (re)bind persona to the category observed when the scam is first flagged
            state.persona = PersonaSelector.select(det.category)
            state.scam_category = det.category

        # extraction always on raw counter-party text (and the English copy for non-English input)
        new_intel = self.extractor.extract(text)
        if det_text != text:
            merge_intel(new_intel, self.extractor.extract(det_text))
        merge_intel(state.extracted_intel, new_intel)
        rec["new_intel"] = {k: v for k, v in new_intel.items() if isinstance(v, list) and v and k != 'urlRiskAnalysis'}

        if self.neutral_routing and not state.scam_flagged:
            reply = random.choice(NEUTRAL_REPLIES)
            rec.update(route="neutral", reply=reply, scam_detected=False, persona=None,
                       latency_ms=(time.perf_counter() - t0) * 1000)
            return rec

        if self.use_persona_llm:
            reply, style = await self.agent.generate_response(text, history, state)
            meta = dict(self.agent.last_meta)
        else:  # rule-based responder baseline (the fallback cache only)
            reply = self.agent._persona_fallback(text, state)
            reply = self.agent._clean_response(reply, state.persona, state.turn_count + 1)
            style = self.agent.style_compliance_score(reply, state.persona)
            meta = {"used_fallback": True, "fallback_reason": "rule_baseline"}
        if lang not in ('en', 'unknown'):
            reply = self.language.translate_to_language(reply, lang)
        self.agent.update_state(state, det_text, reply)
        ended = state.turn_count >= self.max_turns
        rec.update(route="persona", reply=reply, scam_detected=True, persona=state.persona.name,
                   style_score=style, agent_meta=meta, turn=state.turn_count, ended=ended,
                   latency_ms=(time.perf_counter() - t0) * 1000)
        return rec
