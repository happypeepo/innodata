"""Gemini API (google-genai): ER 2 and the Gemini generalist.

Keys: GEMINI_API_KEY_1..N if set (calls rotate across them, to spread free-tier rate limits), else
GEMINI_API_KEY. A key that is refused (403) or out of daily quota is dropped for the rest of the run.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path

from .base import Adapter, Reply


class Gemini(Adapter):
    def __init__(self, model_id: str, thinking_budget: int | None = None, client=None):
        self.model_id, self.thinking_budget = model_id, thinking_budget
        from google.genai import types  # imported here so mock runs and tests need no SDK

        self._types = types
        if client is None:
            from google import genai

            keys = [os.environ[k] for k in sorted(os.environ) if k.startswith("GEMINI_API_KEY_") and os.environ[k]]
            v1beta = {"api_version": "v1beta"}  # preview models (ER 2, Flash preview) 404 on v1, the default in google-genai 3.x
            self.clients = [genai.Client(api_key=k, http_options=v1beta) for k in keys] or [genai.Client(http_options=v1beta)]
        else:
            self.clients = [client]
        self._i, self._lock = 0, threading.Lock()

    def _next(self):
        with self._lock:
            self._i = (self._i + 1) % len(self.clients)
            return self.clients[self._i]

    def _drop(self, client):
        with self._lock:
            if len(self.clients) > 1 and client in self.clients:
                self.clients.remove(client)
                return True
        return False

    def _generate(self, **kw):
        while True:
            client = self._next()
            try:
                return client.models.generate_content(**kw)
            except Exception as e:  # 429s are retried by the harness, which lands on the next key
                code, msg = getattr(e, "code", None), str(e)
                dead = code == 403 or (code == 429 and "PerDay" in msg)
                if not (dead and self._drop(client)):
                    raise

    def ask(self, system, parts, *, task, condition, run):
        t = self._types
        contents = [t.Part.from_bytes(data=Path(v).read_bytes(), mime_type="image/png") if k == "image" else v
                    for k, v in parts]
        config = t.GenerateContentConfig(system_instruction=system)
        if self.thinking_budget is not None:
            config.thinking_config = t.ThinkingConfig(thinking_budget=self.thinking_budget)
        resp = self._generate(model=self.model_id, contents=contents, config=config)
        u = resp.usage_metadata
        # thinking tokens are billed as output (handoff: ER 2 output price includes thinking)
        out = (getattr(u, "candidates_token_count", 0) or 0) + (getattr(u, "thoughts_token_count", 0) or 0)
        return Reply(text=resp.text or "", tokens_in=getattr(u, "prompt_token_count", 0) or 0, tokens_out=out)
