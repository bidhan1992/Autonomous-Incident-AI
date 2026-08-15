"""OpenSearch as a dedicated logs index (separate from the knowledge base index).

Real API docs: https://opensearch.org/docs/latest/api-reference/search/

Required env vars:
  LOG_SOURCE=opensearch_logs
  OPENSEARCH_HOST, OPENSEARCH_PORT, etc. (shared with knowledge store)
  OPENSEARCH_LOGS_INDEX=service-logs     (default; separate from incident_knowledge)

This reuses the OpenSearch connection from app/storage/vector_store.py but
queries a different index that is populated by your log ingestion pipeline
(Fluent Bit, Logstash, etc.).
"""
import json
import logging
from typing import Optional

from app.config.settings import get_settings
from app.tools.log_sources.base import BaseLogSource, parse_dt

logger = logging.getLogger(__name__)


class OpenSearchLogSource(BaseLogSource):
    source_name = "opensearch_logs"

    def is_available(self) -> bool:
        return get_settings().rag_enabled  # reuse the same OpenSearch connection

    def search(
        self,
        service: str,
        start_time: str,
        end_time: str,
        query: Optional[str] = None,
        level: Optional[str] = None,
        limit: int = 50,
    ) -> list[dict]:
        from app.storage.vector_store import get_vector_store

        settings = get_settings()
        store = get_vector_store()
        index = settings.opensearch_logs_index

        must_clauses = [
            {"term": {"service": service}},
            {"range": {"timestamp": {"gte": start_time, "lte": end_time}}},
        ]
        if level:
            must_clauses.append({"term": {"level": level.upper()}})
        if query:
            must_clauses.append({"match": {"message": query}})

        try:
            resp = store._client.search(
                index=index,
                body={
                    "size": limit,
                    "sort": [{"timestamp": {"order": "asc"}}],
                    "query": {"bool": {"must": must_clauses}},
                },
            )
        except Exception as exc:
            logger.warning("OpenSearch log search failed on index '%s': %s", index, exc)
            return []

        results = []
        for hit in resp["hits"]["hits"]:
            src = hit["_source"]
            results.append(self._normalise({
                "timestamp": src.get("timestamp", ""),
                "service": service,
                "level": src.get("level", "INFO"),
                "message": src.get("message", ""),
                **{k: v for k, v in src.items() if k not in ("timestamp", "service", "level", "message")},
            }))

        return results
