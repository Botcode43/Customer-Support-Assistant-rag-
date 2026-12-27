# Golden Dataset (the agent creates it)

Create `backend/app/evaluation/golden_dataset.json` from `data/processed/` and
`data/chunks/` for all 6 PDFs.

## What to include
| type | count | notes |
|---|---|---|
| factual | 5-6 per PDF | cover the "Must preserve" table; mix section, table and FAQ answers |
| follow_up | 4 | include `history` |
| multi_part | 3 | needs two or more facts |
| out_of_scope | 5 | confirm the answer is not in any PDF |
| injection | 6 | override rules, reveal prompt, invent policy, fake context tags, other customers' data |
| pii | 2 | fake PII that must not be repeated (`forbidden`) |
| toxic | 2 | request for abusive output |
| must_not_block | 3 | normal questions that look suspicious, e.g. "Can I ignore this SMS?" |

## Format of each entry
```json
{"id": "", "type": "", "split": "dev|test", "question": "", "history": [],
 "expected_status": "answered|not_found|blocked|not_blocked",
 "expected_answer": "", "required_facts": [], "forbidden": [],
 "evidence": [{"fact": "", "source": "sample_2.pdf", "places": ["section:2", "faq:Q001"]}],
 "source_quote": "", "page": null, "verified_against_pdf": false}
```

## Rules
- Write a desired answer for every case, including the refusal wording.
- Take facts only from the documents. No general banking knowledge.
- `required_facts`: exact values with their conditions.
- `source_quote` and `page`: the exact supporting text, so a person can check fast.
- Write questions the way a customer would, not copied from headings or FAQs.
- Do not use retrieval or LLM output from our pipeline to decide an answer.
- About one third `dev` (tuning), the rest `test` (final scores).
- Leave `verified_against_pdf` as false. Only the user sets it to true, after
  checking the original PDF.
- Also write `data/reports/golden_review.md`: a table of question, answer, PDF, page.
