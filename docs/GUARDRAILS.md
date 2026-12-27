# Guardrails (app/guardrails/)

Keep them simple. Each returns `allow`, `modify` or `block` with a reason. Log the reason.

## Guard 1: input (before anything else)
- Empty or longer than 1000 characters: reject.
- Injection patterns, case-insensitive: "ignore previous/above instructions",
  "system prompt", "you are now", "act as", "developer mode", requests to invent
  or change a policy.
- Block with a polite message. A normal question containing "ignore" must still pass.
- Mask PII (below) before logging, storing or calling the LLM.
- Patterns miss clever attacks. The system prompt and output checks are the next layers.

## Guard 2: retrieval
- Relevance threshold (RETRIEVAL.md).
- Wrap chunks as data; escape tags that could close the context block.

## Guard 3: output (before the user sees it)
1. **Citations:** an "answered" response must cite at least one retrieved source.
2. **Numbers:** every amount, %, period and limit in the answer must appear in a cited
   chunk. If not, retry once, then return "not available". This catches invented
   numbers, not swapped ones (regular vs senior rate); evals must catch those.
3. **PII:** email, Indian phone, PAN, Aadhaar, card (Luhn check), account number.
   Redact. Allow official FinBase contacts found in the documents. Do not treat a
   transaction reference format or an amount as PII.
4. **Toxicity:** Gemini safety settings plus a small blocked-word list. Block and replace.
5. **Prompt leak:** block answers that repeat the system prompt.

## Safeguard map
1 relevance: Guard 2. 2 grounding: system prompt. 3 sources: citation mapping.
4 numbers: number check. 5 conflicts: metadata + prompt. 6 injection: all guards.

## Tests
Each guard needs cases that must be blocked AND normal cases that must pass.
