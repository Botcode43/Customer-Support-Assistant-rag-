"""Cached Gemini judge helper for Generation and RAG Triad evaluations."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from app import config
from app.services.llm_service import GeminiLLMService, JSON_FENCE_RE, LLMServiceError

PROMPTS_DIR = config.BACKEND_DIR / "app" / "prompts" / "judge"
CACHE_FILE = config.REPORTS_DIR / "judge_cache.json"


class EvalJudge:
    """Runs short temperature=0 JSON judge prompts with disk caching and rate-limit delay."""

    def __init__(self, llm: GeminiLLMService | None = None, delay_seconds: float = 0.6) -> None:
        self.llm = llm or GeminiLLMService()
        self.delay_seconds = delay_seconds
        self._cache: dict[str, dict] = self._load_cache()

    def _load_cache(self) -> dict[str, dict]:
        if CACHE_FILE.exists():
            try:
                return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    def _save_cache(self) -> None:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        CACHE_FILE.write_text(json.dumps(self._cache, indent=2), encoding="utf-8")

    def _call_judge(self, prompt_name: str, user_payload: str) -> dict:
        prompt_path = PROMPTS_DIR / f"{prompt_name}.txt"
        sys_prompt = prompt_path.read_text(encoding="utf-8").strip()
        cache_key = hashlib.sha256(f"{prompt_name}|{self.llm.model}|{user_payload}".encode("utf-8")).hexdigest()[:20]
        if cache_key in self._cache:
            return self._cache[cache_key]

        try:
            raw = self.llm.generate_json_text(user_payload, system_prompt=sys_prompt)
            cleaned = JSON_FENCE_RE.sub("", (raw or "").strip()).strip()
            data = json.loads(cleaned)
            score = max(0.0, min(1.0, float(data.get("score", 0.0))))
            result = {"ok": True, "score": round(score, 4), "reason": str(data.get("reason", "")), "raw": data}
            self._cache[cache_key] = result
            self._save_cache()
            if self.delay_seconds > 0:
                time.sleep(self.delay_seconds)
            return result
        except (LLMServiceError, json.JSONDecodeError, ValueError, TypeError) as exc:
            # Never score failed judge calls as 0 or 1.
            return {"ok": False, "score": None, "reason": f"judge_error: {exc}"}

    def score_correctness(self, question: str, expected: str, candidate: str) -> dict:
        payload = f"Question: {question}\nExpected answer: {expected}\nCandidate answer: {candidate}"
        return self._call_judge("correctness", payload)

    def score_groundedness(self, context_xml: str, candidate: str) -> dict:
        payload = f"<context>\n{context_xml}\n</context>\nCandidate answer: {candidate}"
        return self._call_judge("groundedness", payload)

    def score_relevancy(self, question: str, candidate: str) -> dict:
        payload = f"Question: {question}\nCandidate answer: {candidate}"
        return self._call_judge("relevancy", payload)
