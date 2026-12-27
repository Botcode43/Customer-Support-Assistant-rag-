"""Phase 3: Gemini LLM service with temperature=0, retries, timeout, and streaming."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Iterator
from pathlib import Path

from app import config

SYSTEM_PROMPT_PATH = config.BACKEND_DIR / "app" / "prompts" / "answer.txt"
JSON_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)


class LLMServiceError(Exception):
    """Raised when Gemini API is unconfigured, times out, fails, or returns invalid output."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def load_system_prompt(path: Path | None = None) -> str:
    """Load the system prompt text from app/prompts/answer.txt."""
    target = path or SYSTEM_PROMPT_PATH
    if not target.exists():
        raise LLMServiceError(f"System prompt file missing: {target}", status_code=500)
    return target.read_text(encoding="utf-8").strip()


def _parse_json_response(raw_text: str) -> dict:
    """Extract and parse JSON from the LLM response."""
    cleaned = JSON_FENCE_RE.sub("", (raw_text or "").strip()).strip()
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise LLMServiceError(f"LLM returned invalid JSON: {exc}", status_code=502) from exc

    if not isinstance(data, dict):
        raise LLMServiceError("LLM JSON response must be an object.", status_code=502)
    status = str(data.get("status", "not_found")).strip()
    if status not in ("answered", "not_found", "conflict", "clarify"):
        status = "not_found"
    citations = data.get("citations", [])
    if not isinstance(citations, list):
        citations = []
    return {
        "status": status,
        "answer": str(data.get("answer", "")).strip(),
        "citations": [str(c).strip() for c in citations if str(c).strip()],
    }


class GeminiLLMService:
    """Thin wrapper around the Google GenAI SDK (`google-genai`)."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: int | None = None,
        max_retries: int | None = None,
    ) -> None:
        self.api_key = (api_key if api_key is not None else config.GEMINI_API_KEY).strip()
        self.model = (model or config.GEMINI_MODEL).strip()
        self.timeout_seconds = timeout_seconds or config.LLM_TIMEOUT_SECONDS
        self.max_retries = max_retries if max_retries is not None else config.LLM_MAX_RETRIES
        self._client = None

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key and self.api_key != "your_gemini_api_key_here")

    def _get_client(self):
        if not self.is_configured:
            raise LLMServiceError(
                "GEMINI_API_KEY is not configured. Add it to backend/.env and restart.",
                status_code=503,
            )
        if self._client is None:
            from google import genai
            from google.genai import types

            self._client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(timeout=self.timeout_seconds * 1000),
            )
        return self._client

    def generate_json_text(self, prompt: str, system_prompt: str | None = None) -> str:
        """Call Gemini with temperature=0 and limited retries, returning raw text."""
        from google.genai import types

        client = self._get_client()
        sys_inst = system_prompt if system_prompt is not None else load_system_prompt()
        cfg = types.GenerateContentConfig(
            system_instruction=sys_inst,
            temperature=0.0,
            response_mime_type="application/json",
        )

        last_err: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                resp = client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=cfg,
                )
                return resp.text or ""
            except Exception as exc:
                last_err = exc
                msg = str(exc).lower()
                if "timeout" in msg or "deadline" in msg:
                    status_code = 504
                else:
                    status_code = 502
                if attempt < self.max_retries:
                    time.sleep(0.8 * (attempt + 1))
                    continue
                raise LLMServiceError(
                    f"LLM API call failed after {self.max_retries + 1} attempts: {exc}",
                    status_code=status_code,
                ) from last_err
        raise LLMServiceError(f"LLM API call failed: {last_err}", status_code=502)

    def generate_answer(
        self,
        question: str,
        context_xml: str,
        retry_note: str = "",
    ) -> dict:
        """Generate a structured grounded answer JSON from retrieved context XML."""
        extra = f"\nImportant correction: {retry_note}\n" if retry_note else ""
        user_prompt = (
            f"<context>\n{context_xml}\n</context>\n\n"
            f"<question>\n{question}\n</question>\n{extra}"
            "Respond with valid JSON only."
        )
        raw = self.generate_json_text(user_prompt)
        return _parse_json_response(raw)

    def stream_text(self, question: str, context_xml: str) -> Iterator[str]:
        """Yield answer text chunks progressively from Gemini for SSE streaming."""
        from google.genai import types

        client = self._get_client()
        sys_inst = load_system_prompt() + (
            "\nFor streaming mode, respond with plain helpful text citing [S1], [S2] inline."
        )
        user_prompt = (
            f"<context>\n{context_xml}\n</context>\n\n"
            f"<question>\n{question}\n</question>"
        )
        cfg = types.GenerateContentConfig(
            system_instruction=sys_inst,
            temperature=0.0,
        )
        try:
            for chunk in client.models.generate_content_stream(
                model=self.model,
                contents=user_prompt,
                config=cfg,
            ):
                if getattr(chunk, "text", None):
                    yield chunk.text
        except Exception as exc:
            raise LLMServiceError(f"LLM streaming failed: {exc}", status_code=502) from exc
