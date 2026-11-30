"""Append-only on-disk cache for LLM calls made by the harness (zero-shot
baselines, translations, judges). Makes every run resumable and auditable."""
from __future__ import annotations

import json
import threading

from eval.common import LOGS, sha


class LLMCache:
    def __init__(self, name: str):
        self.path = LOGS / f"cache_{name}.jsonl"
        self.lock = threading.Lock()
        self.d = {}
        if self.path.exists():
            for line in open(self.path, encoding="utf-8"):
                try:
                    r = json.loads(line)
                    self.d[r["k"]] = r
                except Exception:
                    pass

    @staticmethod
    def key(*parts) -> str:
        return sha("␟".join(map(str, parts)), 20)

    def get(self, k):
        return self.d.get(k)

    def put(self, k, rec: dict):
        rec = dict(rec, k=k)
        with self.lock:
            self.d[k] = rec
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
