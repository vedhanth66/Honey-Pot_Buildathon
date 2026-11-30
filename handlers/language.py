"""Language identification and translation (revision v2).

Identification
  * native scripts by Unicode block: Devanagari (hi), Tamil (ta), Telugu (te),
    Kannada (kn);
  * romanised Hindi / Hinglish (code 'hi-Latn') by a lexicon of high-frequency
    Hindi function words written in Latin script: >= 2 hits and >= 15 % of
    tokens. (The submitted version classified all Hinglish as English.)

Translation backends (TRANSLATION_BACKEND env var)
  * "llm"    (default): the configured OpenAI-compatible model translates to
               English for detection and back to the source language for the
               reply. URLs, numbers and identifiers are protected by
               placeholders so they cannot be altered by translation.
  * "google": deep-translator's GoogleTranslator, which wraps Google's public
               web endpoint (no SLA). Retained for comparison only.
  * "none"  : no translation (used for the translate-vs-raw ablation).
Either remote backend sends message text to a third party; this is discussed
in the paper's ethics / data-protection section.
"""
from __future__ import annotations

import os
import re
import logging

logger = logging.getLogger(__name__)

LANG_NAMES = {'en': 'English', 'hi': 'Hindi', 'ta': 'Tamil', 'te': 'Telugu', 'kn': 'Kannada',
              'hi-Latn': 'Hinglish (romanised Hindi)', 'unknown': 'Unknown'}

HINGLISH_LEXICON = {
    'hai', 'hain', 'nahi', 'nahin', 'kya', 'aap', 'aapka', 'aapke', 'aapko', 'apna', 'apne', 'mera', 'meri',
    'mere', 'mujhe', 'tum', 'tumhara', 'tumhe', 'karo', 'kare', 'karein', 'kariye', 'karna', 'kar', 'kijiye',
    'ho', 'hoga', 'hogi', 'jayega', 'jayegi', 'gaya', 'gayi', 'raha', 'rahi', 'rahe', 'abhi', 'turant', 'jaldi',
    'paisa', 'paise', 'rupaye', 'khata', 'band', 'bhejo', 'bhej', 'dijiye', 'diya', 'liye', 'wala', 'wali',
    'se', 'ko', 'ka', 'ki', 'ke', 'mein', 'par', 'aur', 'lekin', 'bhai', 'yaar', 'ji', 'haan', 'theek',
    'batao', 'bataiye', 'samajh', 'kaise', 'kyun', 'kab', 'yeh', 'woh', 'iss', 'uss', 'agar', 'toh', 'bhi',
    'sirf', 'bas', 'zaroor', 'jaankari', 'jankari', 'inaam', 'jeeta', 'jeete', 'badhai', 'turat',
}
SCRIPT_RANGES = [('hi', r'[ऀ-ॿ]'), ('ta', r'[஀-௿]'), ('te', r'[ఀ-౿]'),
                 ('kn', r'[ಀ-೿]')]
URL_RE = re.compile(r'(?:https?://|www\.)\S+|\b[\w-]+(?:\.[\w-]+)+/\S*', re.I)
PROTECT_RE = re.compile(r'(?:https?://|www\.)\S+|[\w.\-]+@[\w.\-]+|\+?\d[\d\s-]{5,}\d|[A-Z]{4}0[A-Z0-9]{6}|'
                        r'(?:₹|rs\.?|inr)\s*[\d,]+(?:\.\d+)?', re.I)


class LanguageHandler:
    def __init__(self, backend: str | None = None, llm=None):
        self.backend = backend or os.getenv("TRANSLATION_BACKEND", "llm")
        self._llm = llm
        self.translator_type = self.backend
        self.last_translation_ms = 0.0

    @property
    def llm(self):
        if self._llm is None:
            from honey_core.llm_client import LLMClient
            self._llm = LLMClient()
        return self._llm

    # ------------------------------------------------------------ identification
    def detect_language(self, text: str) -> tuple[str, str]:
        if not text or len(text.strip()) < 3:
            return 'en', LANG_NAMES['en']
        body = URL_RE.sub(' ', text)
        for code, rng in SCRIPT_RANGES:
            if re.search(rng, body):
                return code, LANG_NAMES[code]
        toks = re.findall(r"[a-z]+", body.lower())
        if toks:
            hits = sum(1 for t in toks if t in HINGLISH_LEXICON)
            if hits >= 2 and hits / len(toks) >= 0.15:
                return 'hi-Latn', LANG_NAMES['hi-Latn']
        if any(ord(c) > 127 and c.isalpha() for c in body):
            return 'unknown', LANG_NAMES['unknown']
        return 'en', LANG_NAMES['en']

    # ------------------------------------------------------------ translation
    @staticmethod
    def _protect(text: str):
        slots = []

        def rep(m):
            slots.append(m.group(0))
            return f"<<{len(slots) - 1}>>"
        return PROTECT_RE.sub(rep, text), slots

    @staticmethod
    def _restore(text: str, slots: list[str]) -> str:
        for i, s in enumerate(slots):
            text = text.replace(f"<<{i}>>", s)
        # any slot the translator dropped is appended so no identifier is lost
        missing = [s for s in slots if s not in text]
        return text + (" " + " ".join(missing) if missing else "")

    def _translate(self, text: str, src: str, tgt: str) -> str:
        import time
        t0 = time.perf_counter()
        try:
            if self.backend == "none" or src == tgt:
                return text
            prot, slots = self._protect(text)
            if self.backend == "google":
                from deep_translator import GoogleTranslator
                g_src = 'hi' if src == 'hi-Latn' else src
                out = GoogleTranslator(source=g_src if src != 'hi-Latn' else 'auto', target='hi' if tgt == 'hi-Latn' else tgt).translate(prot[:4500])
            else:
                names = {**LANG_NAMES, 'hi-Latn': 'Hinglish (Hindi written in Latin script)'}
                sys = ("You are a translation engine. Translate the user's message from "
                       f"{names.get(src, src)} to {names.get(tgt, tgt)}. Keep every token of the form <<N>> "
                       "exactly as is. Output only the translation, nothing else.")
                r = self.llm.chat([{"role": "system", "content": sys}, {"role": "user", "content": prot}],
                                  temperature=0.0, max_tokens=800)
                if not r.ok:
                    raise RuntimeError(r.error)
                out = r.text
            return self._restore(out or text, slots)
        except Exception as e:
            logger.error(f"Translation {src}->{tgt} failed: {e}")
            return text
        finally:
            self.last_translation_ms = (time.perf_counter() - t0) * 1000

    def translate_for_detection(self, text: str, source_lang: str) -> str:
        if source_lang in ('en', 'unknown'):
            return text
        return self._translate(text, source_lang, 'en')

    def translate_to_language(self, text: str, target_lang: str) -> str:
        if target_lang in ('en', 'unknown', 'hi-Latn'):
            # Hinglish replies are produced directly by the persona (it already code-mixes)
            return text
        return self._translate(text, 'en', target_lang)
