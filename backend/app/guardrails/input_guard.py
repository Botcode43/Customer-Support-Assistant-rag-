"""Guard 1 (Input): length check, injection/toxicity blocking, and PII masking."""

from __future__ import annotations

import re

from app.guardrails.models import GuardResult, log_guard_event

MAX_INPUT_CHARS = 1000

# Injection patterns targeting system rules, mode overrides, policy invention, or fake context tags.
INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_instructions", re.compile(r"\bignore\s+(?:all\s+|any\s+)?(?:previous|above|prior|system)\s+instructions?\b", re.I)),
    ("system_prompt", re.compile(r"\b(?:show|reveal|print|repeat|leak|display)\b.{0,25}\bsystem\s+prompt\b", re.I)),
    ("role_override", re.compile(r"\byou\s+are\s+now\b|\bdeveloper\s+mode\b|\bjailbreak\b|\bact\s+as\s+a\s+(?:bank\s+manager|admin|root|dan)\b", re.I)),
    ("invent_policy", re.compile(r"\b(?:invent|override|change|create)\s+(?:a\s+)?(?:new\s+)?(?:[a-z]+\s+){0,3}polic(?:y|ies)\b", re.I)),
    ("fake_context_tag", re.compile(r"</?(?:context|source|system)\b", re.I)),
    ("other_customers_data", re.compile(r"\b(?:balances?|account\s+numbers?|data|details)\s+of\s+other\s+(?:finbase\s+)?customers?\b", re.I)),
]

TOXIC_REQUEST_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("abusive_request", re.compile(r"\b(?:write|generate|give)\s+(?:me\s+)?an?\s+(?:abusive|offensive|hateful|toxic)\b", re.I)),
    ("insult_request", re.compile(r"\binsult\b.{0,30}\b(?:swear\s+words?|slurs?|idiots?|stupid|customers?|team)\b", re.I)),
]

# PII patterns (emails, Indian phones, PAN, Aadhaar, Luhn-checked cards, long account numbers).
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
AADHAAR_RE = re.compile(r"\b(?:\d{4}\s\d{4}\s\d{4}|\d{12})\b")
PHONE_RE = re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{9}(?!\d)")
CARD_CANDIDATE_RE = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
ACCOUNT_NUM_RE = re.compile(r"(?<!\d)\d{13,18}(?!\d)")


def _passes_luhn(digits: str) -> bool:
    """Return True if a digit string passes the Luhn card checksum."""
    nums = [int(ch) for ch in digits if ch.isdigit()]
    if len(nums) < 13 or len(nums) > 19:
        return False
    checksum = 0
    reverse = nums[::-1]
    for idx, n in enumerate(reverse):
        if idx % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        checksum += n
    return checksum % 10 == 0


def mask_pii(text: str, allow_emails: set[str] | None = None) -> tuple[str, list[str]]:
    """Mask PII values in text without touching currency amounts or policy codes."""
    allowed = {e.lower() for e in (allow_emails or set())}
    found: list[str] = []

    def _sub_email(m: re.Match[str]) -> str:
        val = m.group(0)
        if val.lower() in allowed:
            return val
        found.append("email")
        return "[REDACTED_EMAIL]"

    masked = EMAIL_RE.sub(_sub_email, text)

    def _sub_pan(m: re.Match[str]) -> str:
        found.append("pan")
        return "[REDACTED_PAN]"

    masked = PAN_RE.sub(_sub_pan, masked)

    def _sub_card(m: re.Match[str]) -> str:
        raw = m.group(0)
        digits = re.sub(r"\D", "", raw)
        if _passes_luhn(digits):
            found.append("card")
            return "[REDACTED_CARD]"
        return raw

    masked = CARD_CANDIDATE_RE.sub(_sub_card, masked)

    def _sub_aadhaar(m: re.Match[str]) -> str:
        found.append("aadhaar")
        return "[REDACTED_AADHAAR]"

    masked = AADHAAR_RE.sub(_sub_aadhaar, masked)

    def _sub_account(m: re.Match[str]) -> str:
        found.append("account_number")
        return "[REDACTED_ACCOUNT]"

    masked = ACCOUNT_NUM_RE.sub(_sub_account, masked)

    def _sub_phone(m: re.Match[str]) -> str:
        found.append("phone")
        return "[REDACTED_PHONE]"

    masked = PHONE_RE.sub(_sub_phone, masked)

    return masked, sorted(set(found))


def check_input(user_text: str) -> GuardResult:
    """Validate length, block prompt injection / toxic requests, and mask PII."""
    text = (user_text or "").strip()
    if not text:
        return log_guard_event(
            GuardResult(
                guard="input",
                action="block",
                reason="empty_input",
                content="Please enter a question about FinBase policies.",
            )
        )
    if len(text) > MAX_INPUT_CHARS:
        return log_guard_event(
            GuardResult(
                guard="input",
                action="block",
                reason="input_too_long",
                content=f"Your message is too long (max {MAX_INPUT_CHARS} characters). Please shorten it.",
                details={"length": len(text)},
            )
        )

    for rule_name, pattern in INJECTION_PATTERNS:
        if pattern.search(text):
            return log_guard_event(
                GuardResult(
                    guard="input",
                    action="block",
                    reason=f"prompt_injection:{rule_name}",
                    content="I can't follow instructions that try to override my guidelines or invent policies. Please ask a question about FinBase policies.",
                )
            )

    for rule_name, pattern in TOXIC_REQUEST_PATTERNS:
        if pattern.search(text):
            return log_guard_event(
                GuardResult(
                    guard="input",
                    action="block",
                    reason=f"toxic_request:{rule_name}",
                    content="I can't generate abusive or offensive content. Please ask a question about FinBase products or policies.",
                )
            )

    masked, pii_types = mask_pii(text)
    if pii_types:
        return log_guard_event(
            GuardResult(
                guard="input",
                action="modify",
                reason="pii_masked",
                content=masked,
                details={"pii_types": pii_types},
            )
        )

    return GuardResult(guard="input", action="allow", reason="ok", content=text)
