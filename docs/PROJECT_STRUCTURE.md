# Project Structure

```
customer-support-assistant-rag/
├── AGENTS.md                  # agent rules
├── README.md                  # setup and architecture
├── .gitignore
├── docs/
│   ├── PROJECT_OVERVIEW.md
│   ├── PROJECT_STRUCTURE.md
│   ├── INGESTION_PIPELINE.md
│   ├── ARCHITECTURE.md        # data flow and architecture (agent creates)
│   └── PROGRESS.md            # work done, decisions and why
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py            # FastAPI app (phase 3)
│   │   ├── config.py          # paths, model name, chunk sizes
│   │   ├── routes/
│   │   │   └── chat.py        # phase 3
│   │   ├── schemas/
│   │   │   ├── chat_schema.py # phase 3
│   │   │   └── document.py    # Block, Section, Chunk models
│   │   ├── services/
│   │   │   ├── document_loader.py  # PDF -> parsed JSON
│   │   │   ├── preprocessing.py    # parsed -> clean sections and FAQs
│   │   │   ├── chunking.py         # sections -> chunks
│   │   │   ├── embeddings.py       # chunks -> vectors
│   │   │   ├── indexer.py          # write to ChromaDB
│   │   │   ├── retriever.py        # phase 2
│   │   │   └── llm_service.py      # phase 3
│   │   └── evaluation/
│   │       ├── test_questions.json
│   │       └── evaluate.py
│   ├── scripts/
│   │   ├── ingest.py          # runs the whole pipeline
│   │   └── inspect_chunks.py  # view chunks, test a query
│   ├── tests/
│   │   ├── test_loader.py
│   │   ├── test_preprocessing.py
│   │   └── test_chunking.py
│   ├── data/
│   │   ├── raw/               # original PDFs, never edited
│   │   ├── parsed/            # sample_N.json, raw extraction
│   │   ├── processed/         # sample_N.json, cleaned and structured
│   │   ├── chunks/            # chunks.jsonl, what gets embedded
│   │   └── reports/           # ingestion_report.json
│   ├── vector_store/          # ChromaDB files
│   ├── requirements.txt
│   └── .env.example
└── frontend/                  # phase 5
    └── src/components/
```

## Git
Commit: code, docs, `data/raw/`.
Ignore: `.env`, `.venv/`, `__pycache__/`, `node_modules/`, `vector_store/`,
`data/parsed/`, `data/processed/`, `data/chunks/`, `data/reports/`.

Ignored folders are rebuilt with `python -m scripts.ingest --reset`
(also run this in the deployment build step).