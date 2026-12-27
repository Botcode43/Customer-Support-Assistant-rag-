"""Chat API routes: POST /api/chat and POST /api/chat/stream (SSE)."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.guardrails import check_input, check_output, check_retrieval, format_context_blocks
from app.schemas.chat_schema import ChatRequest, ChatResponse, SourceItem, TablePayload
from app.services.llm_service import GeminiLLMService, LLMServiceError
from app.services.memory import ConversationMemory
from app.services.query_rewriter import rewrite_query
from app.services.retriever import HybridRetriever, RetrievalError

logger = logging.getLogger("finbase.api.chat")
router = APIRouter(prefix="/api", tags=["chat"])

# Lazily initialized singletons so server startup is fast and testable.
_retriever: HybridRetriever | None = None
_memory: ConversationMemory | None = None
_llm: GeminiLLMService | None = None


def get_retriever() -> HybridRetriever:
    global _retriever
    if _retriever is None:
        _retriever = HybridRetriever(use_reranker=False)
    return _retriever


def get_memory() -> ConversationMemory:
    global _memory
    if _memory is None:
        _memory = ConversationMemory()
    return _memory


def get_llm() -> GeminiLLMService:
    global _llm
    if _llm is None:
        _llm = GeminiLLMService()
    return _llm


def _build_sources_and_tables(
    cited_ids: list[str],
    source_map: dict[str, dict],
) -> tuple[list[SourceItem], list[TablePayload]]:
    """Build backend-verified source citations and merged raw table_json payloads."""
    sources: list[SourceItem] = []
    tables: list[TablePayload] = []
    table_groups: dict[tuple[str, str, tuple[str, ...]], list[tuple[str, str, list[list[str]]]]] = {}
    seen: set[str] = set()

    for sid in cited_ids:
        if sid in seen or sid not in source_map:
            continue
        seen.add(sid)
        hit = source_map[sid]
        meta = hit["metadata"]
        src_file = str(meta.get("source", ""))
        src_sec = str(meta.get("section", ""))
        sources.append(
            SourceItem(
                id=sid,
                file=src_file,
                section=src_sec,
                page=int(meta.get("page", 0) or 0),
                policy_codes=str(meta.get("policy_codes", "")),
                confidence=hit.get("confidence", "none"),
                score=float(hit.get("vector_score", 0.0)),
            )
        )
        raw_tbl = meta.get("table_json", "")
        if raw_tbl:
            try:
                parsed = json.loads(raw_tbl)
                cols = tuple(parsed.get("columns", []))
                rows = parsed.get("rows", [])
                if cols and rows:
                    key = (src_file, src_sec, cols)
                    chunk_id = str(hit.get("chunk_id", ""))
                    table_groups.setdefault(key, []).append((chunk_id, sid, rows))
            except Exception:
                pass

    # Merge split parts of the same table in chunk_id order (e.g. tbl_1_p1 before tbl_1_p2).
    for (_file, _sec, cols), parts in table_groups.items():
        parts.sort(key=lambda item: item[0])
        merged_rows: list[list[str]] = []
        seen_rows: set[tuple[str, ...]] = set()
        for _cid, _sid, rows in parts:
            for row in rows:
                rkey = tuple(row)
                if rkey not in seen_rows:
                    seen_rows.add(rkey)
                    merged_rows.append(row)
        tables.append(
            TablePayload(
                source_id=parts[0][1],
                columns=list(cols),
                rows=merged_rows,
            )
        )
    return sources, tables


def run_chat_pipeline(
    message: str,
    conversation_id: str | None = None,
    retriever: HybridRetriever | None = None,
    memory: ConversationMemory | None = None,
    llm: GeminiLLMService | None = None,
) -> ChatResponse:
    """Execute the full RAG pipeline with all 3 guards and clean error handling."""
    mem = memory or get_memory()
    cid = mem.ensure_conversation_id(conversation_id)

    # Guard 1: Input check (length, injection, toxicity, PII masking)
    g1 = check_input(message)
    if g1.action == "block":
        return ChatResponse(
            conversation_id=cid,
            status="blocked",
            answer=g1.content,
            confidence="none",
            top_score=0.0,
        )
    safe_message = g1.content

    # Memory lookup + optional query rewrite/decompose
    try:
        history = mem.get_history(cid)
    except Exception as exc:
        logger.warning("Memory read failed: %s", exc)
        history = []

    ret = retriever or get_retriever()
    llm_svc = llm or get_llm()
    rewrite_info = rewrite_query(
        safe_message,
        history=history,
        llm_json_fn=llm_svc.generate_json_text if llm_svc.is_configured else None,
    )

    # Hybrid retrieval (supports multi-part sub-queries)
    try:
        queries = rewrite_info["queries"]
        if len(queries) > 1:
            hits = ret.search_multi(queries, mode="hybrid", use_category_filter=True)
        else:
            hits = ret.search(
                queries[0],
                mode="hybrid",
                use_category_filter=True,
                category_override=rewrite_info.get("category"),
            )
    except RetrievalError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    # Guard 2: Retrieval check + safe XML data wrapping
    g2 = check_retrieval(hits)
    if g2.action == "block":
        return ChatResponse(
            conversation_id=cid,
            status="not_found",
            answer=g2.content,
            confidence="none",
            top_score=0.0,
        )

    context_xml, source_map = format_context_blocks(hits)
    # Use the highest vector similarity across all returned hits so a BM25-only #1 hit
    # never masks a strong semantic match as 0% / medium.
    best_vec_hit = max(hits, key=lambda h: float(h.get("vector_score", 0.0)))
    top_score = float(best_vec_hit.get("vector_score", 0.0))
    top_confidence = best_vec_hit.get("confidence", "none")

    # LLM Generation (with 1 retry if Guard 3 flags ungrounded numbers)
    try:
        llm_out = llm_svc.generate_answer(safe_message, context_xml)
    except LLMServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    g3 = check_output(
        answer=llm_out["answer"],
        status=llm_out["status"],
        citations=llm_out["citations"],
        source_map=source_map,
    )
    if g3.action == "block" and g3.reason == "ungrounded_numbers":
        # Retry once with explicit correction instruction.
        missing = ", ".join(g3.details.get("missing_numbers", []))
        try:
            llm_out = llm_svc.generate_answer(
                safe_message,
                context_xml,
                retry_note=f"Do not include numbers not present in <context>: {missing}.",
            )
        except LLMServiceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
        g3 = check_output(
            answer=llm_out["answer"],
            status=llm_out["status"],
            citations=llm_out["citations"],
            source_map=source_map,
        )

    final_status = "not_found" if g3.action == "block" else llm_out["status"]
    final_answer = g3.content
    valid_cids = g3.details.get("valid_citations", []) if g3.action != "block" else []
    sources, tables = _build_sources_and_tables(valid_cids, source_map)

    try:
        mem.add_turn(cid, safe_message, final_answer)
    except Exception as exc:
        logger.warning("Memory write failed: %s", exc)

    return ChatResponse(
        conversation_id=cid,
        status=final_status,
        answer=final_answer,
        confidence=top_confidence,
        top_score=top_score,
        tables=tables,
        sources=sources,
    )


@router.post("/chat", response_model=ChatResponse)
def chat_endpoint(payload: ChatRequest) -> ChatResponse:
    """Answer a customer support question with grounded citations and tables."""
    if not payload.message.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty.")
    return run_chat_pipeline(
        message=payload.message,
        conversation_id=payload.conversation_id,
    )


@router.post("/chat/stream")
def chat_stream_endpoint(payload: ChatRequest) -> StreamingResponse:
    """Stream a grounded answer progressively using Server-Sent Events (SSE)."""
    if not payload.message.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    def _event_gen() -> Iterator[str]:
        mem = get_memory()
        cid = mem.ensure_conversation_id(payload.conversation_id)

        g1 = check_input(payload.message)
        if g1.action == "block":
            yield f"data: {json.dumps({'type': 'done', 'conversation_id': cid, 'status': 'blocked', 'answer': g1.content, 'confidence': 'none'})}\n\n"
            return

        try:
            ret = get_retriever()
            hits = ret.search(g1.content, mode="hybrid", use_category_filter=True)
        except RetrievalError as exc:
            yield f"data: {json.dumps({'type': 'error', 'detail': str(exc)})}\n\n"
            return

        g2 = check_retrieval(hits)
        if g2.action == "block":
            yield f"data: {json.dumps({'type': 'done', 'conversation_id': cid, 'status': 'not_found', 'answer': g2.content, 'confidence': 'none'})}\n\n"
            return

        context_xml, source_map = format_context_blocks(hits)
        llm_svc = get_llm()
        full_text: list[str] = []
        try:
            for chunk in llm_svc.stream_text(g1.content, context_xml):
                full_text.append(chunk)
                yield f"data: {json.dumps({'type': 'token', 'text': chunk})}\n\n"
        except LLMServiceError as exc:
            yield f"data: {json.dumps({'type': 'error', 'detail': str(exc)})}\n\n"
            return

        combined = "".join(full_text)
        sources, tables = _build_sources_and_tables(list(source_map.keys())[:3], source_map)
        try:
            mem.add_turn(cid, g1.content, combined)
        except Exception:
            pass
        yield f"data: {json.dumps({'type': 'done', 'conversation_id': cid, 'status': 'answered', 'confidence': hits[0].get('confidence', 'none'), 'top_score': float(hits[0].get('vector_score', 0.0)), 'sources': [s.model_dump() for s in sources], 'tables': [t.model_dump() for t in tables]})}\n\n"

    return StreamingResponse(_event_gen(), media_type="text/event-stream")
