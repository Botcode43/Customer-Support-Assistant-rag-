"""FastAPI application entry point for FinBase RAG Customer Support Assistant."""

from __future__ import annotations

import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import config
from app.routes.chat import router as chat_router
from app.services.indexer import get_collection

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("finbase.app")

app = FastAPI(
    title="FinBase Customer Support RAG API",
    version="1.0.0",
    description="Grounded FinTech policy support assistant with hybrid search, guardrails, citations, and streaming.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat_router)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={"error": "invalid_request", "detail": "Invalid request payload.", "issues": exc.errors()},
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": "api_error", "detail": str(exc.detail)},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error: %s", exc)
    return JSONResponse(
        status_code=500,
        content={"error": "internal_error", "detail": "An unexpected server error occurred."},
    )


@app.get("/health")
def health_check() -> dict:
    """Return service readiness, vector store chunk count, and LLM config status."""
    try:
        chunk_count = get_collection().count()
        vs_status = "ok"
    except Exception as exc:
        chunk_count = 0
        vs_status = f"error: {exc}"
    return {
        "status": "ok" if vs_status == "ok" and chunk_count > 0 else "degraded",
        "vector_store": vs_status,
        "indexed_chunks": chunk_count,
        "collection": config.CHROMA_COLLECTION,
        "llm_configured": bool(
            config.GEMINI_API_KEY and config.GEMINI_API_KEY != "your_gemini_api_key_here"
        ),
        "model": config.GEMINI_MODEL,
    }


@app.post("/api/admin/ingest")
def admin_ingest(reset: bool = False) -> dict:
    """Trigger incremental SHA-256 ingestion (skips unchanged PDFs by default)."""
    try:
        from scripts.ingest import run_pipeline

        report = run_pipeline(reset=reset, skip_render=True)
        return {
            "status": "ok",
            "total_chunks": report["total_chunks_chromadb"],
            "actions": report["action_counts"],
        }
    except Exception as exc:
        logger.exception("Ingestion failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Ingestion failed: {exc}") from exc
