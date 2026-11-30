"""Minimal OpenAI-compatible chat client used by the persona agent, the
evaluation harness (scammer agents, LLM judges, zero-shot baselines) and the
LLM translation backend.

Configuration comes from environment variables (see .env.example):
    LLM_BASE_URL   e.g. http://localhost:20128/v1
    LLM_API_KEY    bearer token for the endpoint
    LLM_MODEL_NAME default model id

Every call returns an LLMResult carrying the text, latency and token usage so
that the evaluation logs can record exactly what was sent and received.
"""
from __future__ import annotations

import os
import time
import asyncio
import logging
from dataclasses import dataclass, field

import httpx

logger = logging.getLogger(__name__)


@dataclass
class LLMResult:
    text: str
    model: str
    latency_ms: float
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    finish_reason: str | None = None
    error: str | None = None
    raw_model: str | None = None
    attempts: int = 1
    extra: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.error is None and bool(self.text and self.text.strip())


def _cfg():
    try:
        import dotenv
        dotenv.load_dotenv()
    except Exception:
        pass
    base = os.getenv("LLM_BASE_URL", "http://localhost:20128/v1").rstrip("/")
    key = os.getenv("LLM_API_KEY", "")
    model = os.getenv("LLM_MODEL_NAME", "kr/qwen3-coder-next")
    return base, key, model


class LLMClient:
    def __init__(self, model: str | None = None, timeout: float = 90.0, max_retries: int = 3):
        self.base_url, self.api_key, default_model = _cfg()
        self.model = model or default_model
        self.timeout = timeout
        self.max_retries = max_retries

    def _payload(self, messages, temperature, max_tokens, seed, model):
        p = {
            "model": model or self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if seed is not None:
            p["seed"] = seed
        return p

    def _headers(self):
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    @staticmethod
    def _parse(data: dict, model: str, t0: float, attempts: int) -> LLMResult:
        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        text = msg.get("content") or ""
        # some providers return reasoning separately; we only keep the final content
        usage = data.get("usage") or {}
        return LLMResult(
            text=text.strip(),
            model=model,
            raw_model=data.get("model"),
            latency_ms=(time.perf_counter() - t0) * 1000,
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            finish_reason=choice.get("finish_reason"),
            attempts=attempts,
        )

    def chat(self, messages, temperature: float = 0.7, max_tokens: int = 512,
             seed: int | None = None, model: str | None = None) -> LLMResult:
        model = model or self.model
        payload = self._payload(messages, temperature, max_tokens, seed, model)
        t0 = time.perf_counter()
        last_err = None
        for attempt in range(1, self.max_retries + 1):
            try:
                with httpx.Client(timeout=self.timeout) as c:
                    r = c.post(f"{self.base_url}/chat/completions", json=payload, headers=self._headers())
                if r.status_code == 200:
                    return self._parse(r.json(), model, t0, attempt)
                last_err = f"HTTP {r.status_code}: {r.text[:300]}"
                if r.status_code == 429:
                    time.sleep(min(15 * attempt, 60))
                    continue
            except Exception as e:  # network / timeout
                last_err = f"{type(e).__name__}: {e}"
            time.sleep(min(2 ** attempt, 10))
        return LLMResult(text="", model=model, latency_ms=(time.perf_counter() - t0) * 1000,
                         error=last_err, attempts=self.max_retries)

    async def achat(self, messages, temperature: float = 0.7, max_tokens: int = 512,
                    seed: int | None = None, model: str | None = None) -> LLMResult:
        model = model or self.model
        payload = self._payload(messages, temperature, max_tokens, seed, model)
        t0 = time.perf_counter()
        last_err = None
        for attempt in range(1, self.max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as c:
                    r = await c.post(f"{self.base_url}/chat/completions", json=payload, headers=self._headers())
                if r.status_code == 200:
                    return self._parse(r.json(), model, t0, attempt)
                last_err = f"HTTP {r.status_code}: {r.text[:300]}"
                if r.status_code == 429:
                    await asyncio.sleep(min(15 * attempt, 60))
                    continue
            except Exception as e:
                last_err = f"{type(e).__name__}: {e}"
            await asyncio.sleep(min(2 ** attempt, 10))
        return LLMResult(text="", model=model, latency_ms=(time.perf_counter() - t0) * 1000,
                         error=last_err, attempts=self.max_retries)
