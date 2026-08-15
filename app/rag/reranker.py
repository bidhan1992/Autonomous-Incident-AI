"""Reranker — Phase 2 uses normalised score combination with RRF as primary signal.

The interface is stable so a cross-encoder or LLM-based reranker can
replace the implementation in Phase 6 without changing call sites.
"""
from app.rag.retriever import RetrievalResult


def rerank(
    results: list[RetrievalResult],
    query: str,
    vector_weight: float = 0.6,
    bm25_weight: float = 0.4,
) -> list[RetrievalResult]:
    """Rerank retrieval results.

    When hybrid search was used (combined_score > 0 from RRF), that score
    is used directly — it already captures both signals.

    When only BM25 was available, results are returned as-is (already sorted
    by BM25 score).  The weights are reserved for the cross-encoder upgrade.
    """
    if not results:
        return results

    # Hybrid path: RRF combined score is the ranking signal
    if any(r.combined_score > 0 for r in results):
        return sorted(results, key=lambda r: r.combined_score, reverse=True)

    # BM25-only path: normalise and return sorted by BM25 score
    max_bm25 = max((r.bm25_score for r in results), default=1.0) or 1.0
    for r in results:
        r.combined_score = r.bm25_score / max_bm25
    return sorted(results, key=lambda r: r.combined_score, reverse=True)
