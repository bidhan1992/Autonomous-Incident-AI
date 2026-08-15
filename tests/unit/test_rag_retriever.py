"""Unit tests for the hybrid retriever — BM25 path only (no Qdrant required)."""
import json

import pytest

from app.rag.retriever import HybridRetriever, _reciprocal_rank_fusion, RetrievalResult, reset_retriever


@pytest.fixture(autouse=True)
def fresh_retriever():
    """Reset the module-level retriever singleton before each test."""
    reset_retriever()
    yield
    reset_retriever()


class TestBM25Retrieval:
    def test_returns_runbooks_for_connection_pool_query(self):
        retriever = HybridRetriever()
        results = retriever.retrieve(
            "database connection pool exhausted HikariCP",
            source_type="runbook",
            top_k=3,
        )
        assert len(results) > 0
        source_ids = [r.source_id for r in results]
        assert "db-connection-pool-exhaustion" in source_ids

    def test_returns_historical_incidents_for_pool_query(self):
        retriever = HybridRetriever()
        results = retriever.retrieve(
            "connection pool exhausted rollback deployment",
            source_type="historical_incident",
            top_k=3,
        )
        assert len(results) > 0
        assert results[0].source_type == "historical_incident"
        # INC-2024-001 is the closest match
        assert any("INC-2024-001" in r.source_id for r in results)

    def test_filters_by_source_type_runbook(self):
        retriever = HybridRetriever()
        results = retriever.retrieve("connection pool", source_type="runbook", top_k=5)
        assert all(r.source_type == "runbook" for r in results)

    def test_filters_by_source_type_incident(self):
        retriever = HybridRetriever()
        results = retriever.retrieve("connection pool", source_type="historical_incident", top_k=5)
        assert all(r.source_type == "historical_incident" for r in results)

    def test_respects_top_k_limit(self):
        retriever = HybridRetriever()
        results = retriever.retrieve("service error timeout", top_k=2)
        assert len(results) <= 2

    def test_results_have_positive_bm25_score(self):
        retriever = HybridRetriever()
        results = retriever.retrieve("authentication redis session", top_k=5)
        if results:
            assert all(r.bm25_score >= 0 for r in results)

    def test_no_results_for_nonsense_query(self):
        retriever = HybridRetriever()
        results = retriever.retrieve("xyzzy frobnicator quantum banana", top_k=5)
        # BM25 may return empty or very low score results — none should have high score
        assert all(r.bm25_score < 1.0 for r in results)

    def test_service_filter_narrows_incident_results(self):
        retriever = HybridRetriever()
        results = retriever.retrieve(
            "connection pool",
            source_type="historical_incident",
            service="course-catalog",
            top_k=5,
        )
        # All results should be for course-catalog (or have no service set)
        for r in results:
            if r.service:
                assert r.service == "course-catalog"


class TestRRF:
    def _make_result(self, chunk_id: str, vector_score: float = 0, bm25_score: float = 0) -> RetrievalResult:
        return RetrievalResult(
            chunk_id=chunk_id,
            source_id=chunk_id,
            source_type="runbook",
            text="test",
            title="test",
            service="",
            vector_score=vector_score,
            bm25_score=bm25_score,
        )

    def test_document_in_both_lists_scores_higher(self):
        vec = [self._make_result("A", vector_score=0.9), self._make_result("B", vector_score=0.7)]
        bm25 = [self._make_result("A", bm25_score=5.0), self._make_result("C", bm25_score=4.0)]
        merged = _reciprocal_rank_fusion(vec, bm25)
        # A appears in both lists → should be ranked first
        assert merged[0].chunk_id == "A"

    def test_all_source_documents_appear_in_output(self):
        vec = [self._make_result("A"), self._make_result("B")]
        bm25 = [self._make_result("C"), self._make_result("A")]
        merged = _reciprocal_rank_fusion(vec, bm25)
        ids = {r.chunk_id for r in merged}
        assert ids == {"A", "B", "C"}

    def test_combined_score_is_positive(self):
        vec = [self._make_result("A"), self._make_result("B")]
        bm25 = [self._make_result("B"), self._make_result("C")]
        merged = _reciprocal_rank_fusion(vec, bm25)
        assert all(r.combined_score > 0 for r in merged)

    def test_empty_lists_return_empty(self):
        assert _reciprocal_rank_fusion([], []) == []


class TestKnowledgeTools:
    """Integration-style tests for the upgraded knowledge tools (BM25 path)."""

    def test_search_runbooks_returns_relevant_result(self):
        from app.tools.knowledge import search_runbooks
        result = json.loads(search_runbooks.invoke({"query": "HikariCP connection pool exhaustion"}))
        assert len(result) > 0
        assert any("db-connection-pool-exhaustion" in r["runbook_id"] for r in result)

    def test_search_runbooks_includes_full_content(self):
        from app.tools.knowledge import search_runbooks
        result = json.loads(search_runbooks.invoke({"query": "connection pool timeout"}))
        assert len(result) > 0
        # Full content should be present (not just a chunk snippet)
        assert len(result[0]["content"]) > 200

    def test_search_runbooks_has_retrieval_method_field(self):
        from app.tools.knowledge import search_runbooks
        result = json.loads(search_runbooks.invoke({"query": "redis eviction cache"}))
        assert len(result) > 0
        assert "retrieval_method" in result[0]
        assert result[0]["retrieval_method"] == "bm25"  # RAG_ENABLED=false in tests

    def test_search_previous_incidents_returns_full_incident_json(self):
        from app.tools.knowledge import search_previous_incidents
        result = json.loads(
            search_previous_incidents.invoke({"query": "database connection pool exhaustion course-catalog"})
        )
        assert len(result) > 0
        top = result[0]
        assert "root_cause" in top
        assert "resolution" in top
        assert "tags" in top

    def test_search_previous_incidents_filters_by_service(self):
        from app.tools.knowledge import search_previous_incidents
        result = json.loads(
            search_previous_incidents.invoke({
                "query": "connection pool database",
                "service": "course-catalog",
            })
        )
        for r in result:
            if "service" in r:
                assert r["service"] == "course-catalog"
