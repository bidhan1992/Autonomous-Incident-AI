"""Knowledge tools — hybrid retrieval (Qdrant vector + BM25) with reranking.

When RAG_ENABLED=false (default) the tools fall back to BM25 only,
so the system remains fully functional without Qdrant running.
"""
import json
from pathlib import Path
from typing import Optional

from langchain_core.tools import tool

from app.config.settings import get_settings
from app.rag.reranker import rerank
from app.rag.retriever import get_retriever


def _data_path() -> Path:
    return Path(get_settings().data_path)


# ── Runbook search ──────────────────────────────────────────────────────────────

@tool
def search_runbooks(query: str, limit: int = 3) -> str:
    """Search internal runbooks for troubleshooting guidance using hybrid retrieval.

    Args:
        query: Natural language description of the problem,
               e.g. 'database connection pool exhausted timeout'.
        limit: Maximum number of runbooks to return (default 3).

    Returns:
        JSON array of runbook results sorted by relevance. Each item has:
        runbook_id, title, content (full text), relevance_score,
        retrieval_method ('hybrid' or 'bm25').
    """
    retriever = get_retriever()
    raw = retriever.retrieve(query, source_type="runbook", top_k=limit * 3)
    ranked = rerank(raw, query)

    seen: set[str] = set()
    output = []
    for r in ranked:
        if r.source_id in seen or len(output) >= limit:
            continue
        seen.add(r.source_id)
        # Return full runbook content so the LLM has complete context
        runbook_file = _data_path() / "runbooks" / f"{r.source_id}.md"
        content = runbook_file.read_text() if runbook_file.exists() else r.text
        output.append(
            {
                "runbook_id": r.source_id,
                "title": r.title,
                "content": content,
                "relevance_score": round(r.combined_score or r.bm25_score, 4),
                "retrieval_method": "hybrid" if r.vector_score > 0 else "bm25",
            }
        )

    return json.dumps(output, default=str)


# ── Historical incident search ──────────────────────────────────────────────────

@tool
def search_previous_incidents(
    query: str,
    service: Optional[str] = None,
    limit: int = 3,
) -> str:
    """Search historical incidents for patterns similar to the current incident.

    Args:
        query: Natural language description of the symptoms or suspected cause,
               e.g. 'connection pool exhaustion database timeout 5xx'.
        service: Optional service name to filter results.
        limit: Maximum number of incidents to return (default 3).

    Returns:
        JSON array of past incidents sorted by relevance. Each item includes
        the full incident record plus relevance_score and retrieval_method.
    """
    retriever = get_retriever()
    raw = retriever.retrieve(
        query, source_type="historical_incident", service=service, top_k=limit * 3
    )
    ranked = rerank(raw, query)

    seen: set[str] = set()
    output = []
    for r in ranked:
        if r.source_id in seen or len(output) >= limit:
            continue
        seen.add(r.source_id)
        # Return full incident JSON for richer LLM context
        inc_file = _data_path() / "incidents" / f"{r.source_id}.json"
        if inc_file.exists():
            try:
                inc_data = json.loads(inc_file.read_text())
                inc_data["relevance_score"] = round(r.combined_score or r.bm25_score, 4)
                inc_data["retrieval_method"] = "hybrid" if r.vector_score > 0 else "bm25"
                output.append(inc_data)
                continue
            except json.JSONDecodeError:
                pass
        output.append(
            {
                "incident_id": r.source_id,
                "content": r.text,
                "relevance_score": round(r.combined_score or r.bm25_score, 4),
                "retrieval_method": "hybrid" if r.vector_score > 0 else "bm25",
            }
        )

    return json.dumps(output, default=str)


# ── Service dependency graph ────────────────────────────────────────────────────

@tool
def get_service_dependencies(service: str) -> str:
    """Return the upstream and downstream dependencies of a service.

    Args:
        service: Service name, e.g. 'enrollment'.

    Returns:
        JSON object with: service, upstream (services this one calls),
        downstream (services that call this one), databases, caches, slo.
        Returns an error object if the service definition is not found.
    """
    svc_file = _data_path() / "services" / f"{service}.json"
    if not svc_file.exists():
        return json.dumps({"error": f"Service definition for '{service}' not found"})
    data = json.loads(svc_file.read_text())
    return json.dumps(
        {
            "service": service,
            "upstream": data.get("upstream_dependencies", []),
            "downstream": data.get("downstream_consumers", []),
            "databases": data.get("databases", []),
            "caches": data.get("caches", []),
            "slo": data.get("slo", {}),
        },
        default=str,
    )
