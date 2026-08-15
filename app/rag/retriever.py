"""Hybrid retriever — OpenSearch (vector k-NN + BM25) with rank-bm25 fallback.

When RAG_ENABLED=true: OpenSearch handles BOTH vector search and BM25 search.
  Results are merged via Reciprocal Rank Fusion (RRF).

When RAG_ENABLED=false (default): rank-bm25 in-memory search is used.
  No OpenSearch required. Suitable for local development and tests.

To activate OpenSearch:
  1. docker compose up opensearch -d
  2. python scripts/index_documents.py
  3. Set RAG_ENABLED=true in .env
"""
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from rank_bm25 import BM25Okapi

from app.config.settings import get_settings

logger = logging.getLogger(__name__)


@dataclass
class RetrievalResult:
    """A single ranked retrieval result from the hybrid pipeline."""

    chunk_id: str
    source_id: str
    source_type: str          # "runbook" | "historical_incident"
    text: str
    title: str
    service: str
    vector_score: float = 0.0
    bm25_score: float = 0.0
    combined_score: float = 0.0
    metadata: dict = field(default_factory=dict)


class HybridRetriever:
    """Runs BM25 and (optionally) vector search, then fuses results with RRF."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._bm25_corpus: list = []
        self._bm25_index: Optional[BM25Okapi] = None
        self._vector_store = None

    # ── Public API ─────────────────────────────────────────────────────────────

    def retrieve(
        self,
        query: str,
        source_type: Optional[str] = None,
        service: Optional[str] = None,
        top_k: int = 5,
    ) -> list[RetrievalResult]:
        """Run hybrid retrieval and return top-k results."""
        if self._settings.rag_enabled:
            # OpenSearch path: both vector and BM25 via OpenSearch, fused with RRF
            try:
                self._ensure_vector_store()
                filter_dict = {}
                if source_type:
                    filter_dict["source_type"] = source_type
                if service:
                    filter_dict["service"] = service

                vector_results = self._vector_search(query, source_type, service, top_k * 2)
                bm25_results = self._opensearch_bm25_search(
                    query, filter_dict or None, top_k * 2
                )
                return _reciprocal_rank_fusion(vector_results, bm25_results)[:top_k]
            except Exception as exc:
                logger.warning("OpenSearch unavailable, falling back to rank-bm25: %s", exc)

        # Fallback: rank-bm25 in-memory (no OpenSearch required)
        self._ensure_bm25_loaded(source_type)
        return self._bm25_search(query, source_type, service, top_k)

    # ── BM25 ────────────────────────────────────────────────────────────────────

    def _ensure_bm25_loaded(self, source_type: Optional[str]) -> None:
        if self._bm25_index is not None:
            return
        self._bm25_corpus = _load_all_chunks(Path(self._settings.data_path), source_type)
        tokenized = [c.text.lower().split() for c in self._bm25_corpus]
        self._bm25_index = BM25Okapi(tokenized) if tokenized else None

    def _bm25_search(
        self,
        query: str,
        source_type: Optional[str],
        service: Optional[str],
        limit: int,
    ) -> list[RetrievalResult]:
        if not self._bm25_index or not self._bm25_corpus:
            return []

        scores = self._bm25_index.get_scores(query.lower().split())
        results: list[RetrievalResult] = []

        for i, score in enumerate(scores):
            if score <= 0:
                continue
            chunk = self._bm25_corpus[i]
            if source_type and chunk.source_type != source_type:
                continue
            if service and chunk.service and chunk.service != service:
                continue
            results.append(
                RetrievalResult(
                    chunk_id=chunk.chunk_id,
                    source_id=chunk.source_id,
                    source_type=chunk.source_type,
                    text=chunk.text,
                    title=chunk.title,
                    service=chunk.service,
                    bm25_score=float(score),
                    metadata=chunk.metadata or {},
                )
            )

        results.sort(key=lambda r: r.bm25_score, reverse=True)
        return results[:limit]

    # ── Vector search ─────────────────────────────────────────────────────────

    def _ensure_vector_store(self) -> None:
        if self._vector_store is None:
            from app.storage.vector_store import get_vector_store
            self._vector_store = get_vector_store()

    def _vector_search(
        self,
        query: str,
        source_type: Optional[str],
        service: Optional[str],
        limit: int,
    ) -> list[RetrievalResult]:
        from app.rag.embeddings import embed_query

        query_vector = embed_query(query)
        filter_dict: dict = {}
        if source_type:
            filter_dict["source_type"] = source_type
        if service:
            filter_dict["service"] = service

        raw = self._vector_store.vector_search(
            query_vector=query_vector,
            filter_dict=filter_dict or None,
            limit=limit,
        )
        results: list[RetrievalResult] = []
        for r in raw:
            p = r["payload"]
            results.append(
                RetrievalResult(
                    chunk_id=p.get("chunk_id", ""),
                    source_id=p.get("source_id", ""),
                    source_type=p.get("source_type", ""),
                    text=p.get("text", ""),
                    title=p.get("title", ""),
                    service=p.get("service", ""),
                    vector_score=r["score"],
                    metadata=p.get("metadata") or {},
                )
            )
        return results

    def _opensearch_bm25_search(
        self,
        query: str,
        filter_dict: Optional[dict],
        limit: int,
    ) -> list[RetrievalResult]:
        """BM25 search via OpenSearch — used when rag_enabled=True."""
        raw = self._vector_store.bm25_search(
            query_text=query,
            filter_dict=filter_dict,
            limit=limit,
        )
        results: list[RetrievalResult] = []
        for r in raw:
            p = r["payload"]
            results.append(
                RetrievalResult(
                    chunk_id=p.get("chunk_id", ""),
                    source_id=p.get("source_id", ""),
                    source_type=p.get("source_type", ""),
                    text=p.get("text", ""),
                    title=p.get("title", ""),
                    service=p.get("service", ""),
                    bm25_score=r["score"],
                    metadata=p.get("metadata") or {},
                )
            )
        return results


# ── Module-level helpers ───────────────────────────────────────────────────────

def _load_all_chunks(data_path: Path, source_type: Optional[str] = None) -> list:
    """Load and chunk all runbooks and/or incidents from disk."""
    from app.rag.chunking import chunk_incident, chunk_runbook

    chunks = []

    if source_type in (None, "runbook"):
        runbook_dir = data_path / "runbooks"
        if runbook_dir.exists():
            for fpath in sorted(runbook_dir.glob("*.md")):
                content = fpath.read_text()
                title = fpath.stem.replace("-", " ").title()
                for line in content.splitlines():
                    if line.startswith("# "):
                        title = line[2:].strip()
                        break
                chunks.extend(chunk_runbook(fpath.stem, title, content))

    if source_type in (None, "historical_incident"):
        inc_dir = data_path / "incidents"
        if inc_dir.exists():
            for fpath in sorted(inc_dir.glob("*.json")):
                try:
                    incident = json.loads(fpath.read_text())
                    chunks.extend(chunk_incident(incident))
                except (json.JSONDecodeError, KeyError):
                    continue

    return chunks


def _reciprocal_rank_fusion(
    vector_results: list[RetrievalResult],
    bm25_results: list[RetrievalResult],
    k: int = 60,
) -> list[RetrievalResult]:
    """Merge two ranked lists with Reciprocal Rank Fusion (RRF).

    RRF score = Σ 1 / (k + rank)  for each list the document appears in.
    k=60 is the standard parameter from the original RRF paper.
    """
    rrf_scores: dict[str, float] = {}
    result_map: dict[str, RetrievalResult] = {}

    for rank, r in enumerate(vector_results):
        rrf_scores[r.chunk_id] = rrf_scores.get(r.chunk_id, 0.0) + 1.0 / (k + rank + 1)
        result_map[r.chunk_id] = r

    for rank, r in enumerate(bm25_results):
        rrf_scores[r.chunk_id] = rrf_scores.get(r.chunk_id, 0.0) + 1.0 / (k + rank + 1)
        if r.chunk_id not in result_map:
            result_map[r.chunk_id] = r
        else:
            # Merge BM25 score into the existing vector result
            result_map[r.chunk_id].bm25_score = r.bm25_score

    for chunk_id, result in result_map.items():
        result.combined_score = rrf_scores[chunk_id]

    return sorted(result_map.values(), key=lambda r: r.combined_score, reverse=True)


# ── Singleton ──────────────────────────────────────────────────────────────────

_retriever: Optional[HybridRetriever] = None


def get_retriever() -> HybridRetriever:
    """Return a lazily-initialised module-level retriever instance."""
    global _retriever
    if _retriever is None:
        _retriever = HybridRetriever()
    return _retriever


def reset_retriever() -> None:
    """Force a fresh retriever on the next call — used in tests."""
    global _retriever
    _retriever = None
