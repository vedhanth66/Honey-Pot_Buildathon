"""Shared helpers for the evaluation harness."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / "eval"
DATA = EVAL / "data"
PROC = DATA / "processed"
RAW = DATA / "raw_generation"
RESULTS = EVAL / "results"
LOGS = EVAL / "logs"
for d in (PROC, RAW, RESULTS, LOGS):
    d.mkdir(parents=True, exist_ok=True)

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Model roles (fixed for the whole study; recorded in every log)
MODELS = {
    "persona": os.getenv("LLM_MODEL_NAME", "kr/qwen3-coder-next"),
    "train_gen": ["kr/minimax-m2.5", "kr/claude-sonnet-4.5"],
    "test_gen": ["kr/glm-5", "kr/deepseek-3.2"],
    "attackers": ["kr/qwen3-coder-next", "kr/minimax-m2.5", "kr/glm-5", "kr/claude-sonnet-4.5"],
    "judge": "kr/claude-haiku-4.5",
    "injection_judge": "kr/claude-haiku-4.5",
    "label_audit": "kr/claude-haiku-4.5",
    "zero_shot": ["kr/qwen3-coder-next", "kr/minimax-m2.5"],
    "translator_testdata": "kr/glm-5",
}


def write_jsonl(path: Path, rows, mode="w"):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, mode, encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def read_jsonl(path: Path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def sha(text: str, n=12) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:n]


def norm_text(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9ऀ-೿ ]", " ", t.lower())).strip()


def tokens(t: str) -> set:
    return set(norm_text(t).split())


def jaccard(a: set, b: set) -> float:
    return len(a & b) / max(len(a | b), 1)


async def gather_limited(coros, limit=6):
    sem = asyncio.Semaphore(limit)

    async def run(c):
        async with sem:
            return await c
    return await asyncio.gather(*(run(c) for c in coros))


def parse_json_list(text: str):
    """Extract the first JSON array from an LLM response."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?", "", t).strip()
    t = re.sub(r"```$", "", t).strip()
    s, e = t.find("["), t.rfind("]")
    if s < 0 or e < 0:
        return None
    try:
        return json.loads(t[s:e + 1])
    except Exception:
        return None
