"""Agentic Honey-Pot System (AHS) -- research prototype API.

All processing logic lives in honey_core.pipeline.HoneypotPipeline so that
the evaluation harness (eval/) exercises exactly the same code path.

Security notes
  * API key compared in constant time (hmac.compare_digest);
  * the final-report callback is disabled unless CALLBACK_URL is set;
  * session state is held in process memory: a restart loses state and
    horizontal scaling would need sticky sessions plus a shared store
    (e.g. Redis). This is a documented limitation of the prototype.
"""
import asyncio
import hmac
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime

import httpx
from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import JSONResponse

import lib
from handlers import RateLimiter
from honey_core.pipeline import HoneypotPipeline
from honey_core.llm_client import LLMClient
from schemes import IncomingRequest, Message

logger = logging.getLogger(__name__)

API_KEY, LLM_MODEL, LLM_MODEL_SMALL, PORT, HOST, MAX_TURNS = lib.setup()
CALLBACK_URL = os.getenv("CALLBACK_URL", "").strip()

pipeline = HoneypotPipeline(max_turns=MAX_TURNS)
rate_limiter = RateLimiter(max_requests=50, window_seconds=60)
summary_llm = LLMClient(model=LLM_MODEL_SMALL)


def check_key(x_api_key: str):
    if not hmac.compare_digest((x_api_key or "").encode(), API_KEY.encode()):
        raise HTTPException(status_code=401, detail="Invalid API key")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"AHS research prototype starting (model={LLM_MODEL}, detector={pipeline.detector.mode})")

    async def cleanup_task():
        while True:
            await asyncio.sleep(300)
            rate_limiter.cleanup_old_sessions()
            now = datetime.now()
            for sid in [s for s, st in pipeline.sessions.items() if (now - st.created_at).total_seconds() > 1800]:
                pipeline.sessions.pop(sid, None)

    task = asyncio.create_task(cleanup_task())
    yield
    task.cancel()


app = FastAPI(title="Agentic Honey-Pot System (research prototype)", version="2.0.0", lifespan=lifespan)


async def send_final_callback(session_id: str, history: list[Message], state) -> bool:
    if not CALLBACK_URL:
        return False
    scammer_text = "\n-----\n".join(m.text for m in history if m.sender == "scammer")
    notes = f"Detection confidence {state.max_confidence:.2f}."
    r = await summary_llm.achat([{"role": "user", "content":
        "Summarise in at most 5 lines the counter-party's intent in this conversation and list any phone numbers, "
        "UPI IDs, links, bank accounts, e-mail addresses and amounts they provided:\n" + scammer_text}],
        temperature=0.2, max_tokens=256)
    if r.ok:
        notes = r.text
    intel = state.extracted_intel
    payload = {
        "sessionId": session_id,
        "scamDetected": bool(state.scam_flagged),
        "totalMessagesExchanged": len(history),
        "engagementDurationSeconds": int((datetime.now() - state.conversation_start_time).total_seconds()),
        "extractedIntelligence": {k: intel.get(k, []) for k in
                                  ["phoneNumbers", "bankAccounts", "ifscCodes", "upiIds", "phishingLinks",
                                   "emailAddresses", "suspiciousKeywords"]},
        "agentNotes": notes,
        "status": "completed",
    }
    for attempt in range(3):
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.post(CALLBACK_URL, json=payload, timeout=15.0)
            if resp.status_code == 200:
                state.callback_sent = True
                return True
        except Exception as e:
            logger.error(f"Callback error (attempt {attempt + 1}): {e}")
        await asyncio.sleep(2 ** attempt)
    return False


@app.post("/api/honeypot")
async def honeypot_endpoint(request: IncomingRequest, x_api_key: str = Header(..., alias="x-api-key")):
    """Process one incoming message and return the honeypot's reply."""
    check_key(x_api_key)
    ok, err = rate_limiter.check_rate_limit(request.sessionId)
    if not ok:
        raise HTTPException(status_code=429, detail=err)
    history = list(request.conversationHistory)
    rec = await pipeline.process(request.sessionId, request.message.text, history)
    state = pipeline.sessions.get(request.sessionId)
    if rec.get("ended") and state is not None:
        history += [Message(sender="scammer", text=request.message.text, timestamp=int(time.time())),
                    Message(sender="user", text=rec["reply"], timestamp=int(time.time()))]
        await send_final_callback(request.sessionId, history, state)
    return JSONResponse(content={"status": "success", "reply": rec["reply"], "scam_detected": rec["scam_detected"]})


@app.post("/api/finalize")
async def finalize_endpoint(request: IncomingRequest, x_api_key: str = Header(..., alias="x-api-key")):
    check_key(x_api_key)
    state = pipeline.sessions.get(request.sessionId)
    if state is None:
        raise HTTPException(status_code=404, detail="Session not found")
    sent = await send_final_callback(request.sessionId, request.conversationHistory, state)
    return {"status": "success", "callback_sent": sent}


@app.get("/health")
async def health_check():
    return {"status": "healthy", "timestamp": datetime.now().isoformat(), "llm_model": LLM_MODEL,
            "detector_mode": pipeline.detector.mode, "active_sessions": len(pipeline.sessions)}


@app.get("/admin/report/{session_id}")
async def scam_report(session_id: str, x_api_key: str = Header(..., alias="x-api-key")):
    check_key(x_api_key)
    s = pipeline.sessions.get(session_id)
    if not s:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"sessionId": session_id, "scamFlagged": s.scam_flagged, "scamType": s.scam_category.value,
            "persona": s.persona.name, "maxConfidence": s.max_confidence, "turns": s.turn_count,
            "language": s.language_name, "extractedIntelligence": s.extracted_intel}


@app.get("/admin/metrics")
async def get_metrics(x_api_key: str = Header(..., alias="x-api-key")):
    check_key(x_api_key)
    ss = list(pipeline.sessions.values())
    return {"total_sessions": len(ss), "flagged": sum(s.scam_flagged for s in ss),
            "avg_turns": round(sum(s.turn_count for s in ss) / len(ss), 2) if ss else 0,
            "intel_counts": {k: sum(len(s.extracted_intel.get(k, [])) for s in ss)
                             for k in ["phoneNumbers", "bankAccounts", "ifscCodes", "upiIds", "phishingLinks",
                                       "emailAddresses"]}}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=HOST, port=PORT)
