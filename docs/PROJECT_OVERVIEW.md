# Project Overview

## Goal
Answer customer questions from 6 FinBase policy PDFs. Answers must be grounded,
cite their source, and say clearly when the information is not available.

## Knowledge base
| File | category | Subject | Example question |
|---|---|---|---|
| sample_1.pdf | fixed_deposits | Fixed Deposits & Wealth | FD rate for senior citizens? |
| sample_2.pdf | payments_upi | Payments, UPI, Refunds | When is a failed UPI payment reversed? |
| sample_3.pdf | credit_cards | Credit Cards | Annual fees and cashback? |
| sample_4.pdf | savings_accounts | Savings & Banking Ops | Savings interest rate? |
| sample_5.pdf | personal_loans | Personal Loans | Foreclosure charges? |
| sample_6.pdf | kyc_compliance | KYC, Compliance, Security | Accepted KYC documents? |

Each PDF has: header block (document code, effective date), table of contents,
about 23 sections, tables, and a FAQ directory of about 100 items.

## Phases
1. Ingestion (current)
2. Retrieval (vector, then hybrid BM25 + reranking)
3. Answer generation with citations and "not found" handling
4. Evaluation
5. React UI
6. Deployment, README, video

## Assignment scoring
RAG quality 25, Retrieval and evaluation 20, AI/ML understanding 15,
System design 15, Code quality 10, Documentation 10, UI 5.

## Submission
GitHub repo, public app URL, API docs, video of 5 minutes or less.
