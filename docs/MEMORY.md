# Conversation Memory (services/memory.py)

1. Give every chat session a `conversation_id` (UUID).
2. Store user questions and assistant answers (SQLite; keep the last 5 turns).
3. On a new question, load that conversation's history only.
4. Resolve references: "What about senior citizens?"
5. Rewrite into a standalone question:
   "What is the FD interest rate for senior citizens?"
6. Always do a fresh retrieval.
7. Answer from the new chunks. Old answers help understand the question;
   they are never evidence.

- New topic: do not carry old context into it.
- Unclear reference: ask one short clarifying question.
- Store text after PII masking.
