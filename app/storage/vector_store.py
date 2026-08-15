"""OpenSearch vector store — handles both k-NN vector search and BM25 text search.

Replaces the Qdrant wrapper from Phase 2. OpenSearch is a single backend
for both retrieval modes, eliminating the need for a separate keyword index.

Local dev : docker compose up opensearch -d  (security disabled for simplicity)
Production: AWS OpenSearch Service with SigV4 auth (set OPENSEARCH_AWS_REGION)
"""
import logging
from functools import lru_cache
from typing import Optional

from app.config.settings import get_settings

logger = logging.getLogger(__name__)

# Index mapping — knn_vector field for dense search, text fields for BM25
_INDEX_BODY = {
    "settings": {
        "index": {
            "knn": True,
            "knn.algo_param.ef_search": 100,
        }
    },
    "mappings": {
        "properties": {
            "vector": {
                "type": "knn_vector",
                "dimension": None,  # filled in at index creation
                "method": {
                    "name": "hnsw",
                    "space_type": "cosinesimil",
                    "engine": "lucene",
                    "parameters": {"ef_construction": 128, "m": 16},
                },
            },
            "text": {"type": "text", "analyzer": "english"},
            "title": {"type": "text", "analyzer": "english"},
            "chunk_id": {"type": "keyword"},
            "source_id": {"type": "keyword"},
            "source_type": {"type": "keyword"},
            "service": {"type": "keyword"},
        }
    },
}


def _build_client(s):
    """Build an OpenSearch client supporting both basic-auth and AWS SigV4."""
    from opensearchpy import OpenSearch, RequestsHttpConnection

    if s.opensearch_aws_region:
        # AWS OpenSearch Service — use SigV4 signing
        import boto3
        from opensearchpy import AWSV4SignerAuth

        credentials = boto3.Session().get_credentials()
        auth = AWSV4SignerAuth(credentials, s.opensearch_aws_region, "es")
        return OpenSearch(
            hosts=[{"host": s.opensearch_host, "port": s.opensearch_port}],
            http_auth=auth,
            use_ssl=True,
            verify_certs=True,
            connection_class=RequestsHttpConnection,
            timeout=30,
        )

    # Self-hosted or Docker — basic auth
    auth = (s.opensearch_username, s.opensearch_password) if s.opensearch_username else None
    return OpenSearch(
        hosts=[{"host": s.opensearch_host, "port": s.opensearch_port}],
        http_auth=auth,
        use_ssl=s.opensearch_use_ssl,
        verify_certs=s.opensearch_verify_certs,
        ssl_show_warn=False,
        timeout=30,
    )


class OpenSearchStore:
    """Thin OpenSearch wrapper exposing vector search, BM25 search, and upsert."""

    def __init__(self, host: str, port: int, username: str, password: str,
                 use_ssl: bool, verify_certs: bool, aws_region: str,
                 index: str, dimension: int) -> None:
        s = get_settings()
        self._client = _build_client(s)
        self._index = index
        self._dimension = dimension

    # ── Index management ──────────────────────────────────────────────────────

    def ensure_index(self) -> None:
        """Create the k-NN index if it does not already exist."""
        if self._client.indices.exists(index=self._index):
            return
        body = dict(_INDEX_BODY)
        body["mappings"]["properties"]["vector"] = {
            **body["mappings"]["properties"]["vector"],
            "dimension": self._dimension,
        }
        self._client.indices.create(index=self._index, body=body)
        logger.info("Created OpenSearch index '%s' (dim=%d)", self._index, self._dimension)

    def delete_index(self) -> None:
        if self._client.indices.exists(index=self._index):
            self._client.indices.delete(index=self._index)
            logger.info("Deleted OpenSearch index '%s'", self._index)

    # ── Indexing ──────────────────────────────────────────────────────────────

    def upsert(self, points: list[dict]) -> None:
        """Bulk-index a batch of {id, vector, payload} dicts."""
        actions = []
        for p in points:
            actions.append({"index": {"_index": self._index, "_id": str(p["id"])}})
            doc = {**p["payload"], "vector": p["vector"]}
            actions.append(doc)
        if actions:
            response = self._client.bulk(body=actions)
            if response.get("errors"):
                logger.warning("Bulk index had errors: %s", response)

    # ── Vector search (k-NN) ─────────────────────────────────────────────────

    def vector_search(
        self,
        query_vector: list[float],
        filter_dict: Optional[dict] = None,
        limit: int = 10,
    ) -> list[dict]:
        """Run cosine-similarity k-NN search, with optional term filters."""
        filter_clauses = (
            [{"term": {k: v}} for k, v in filter_dict.items()] if filter_dict else []
        )
        query: dict = {
            "bool": {
                "must": [{"knn": {"vector": {"vector": query_vector, "k": limit * 3}}}],
                "filter": filter_clauses,
            }
        }
        resp = self._client.search(index=self._index, body={"size": limit, "query": query})
        return [
            {
                "id": h["_id"],
                "score": h["_score"],
                "payload": {k: v for k, v in h["_source"].items() if k != "vector"},
            }
            for h in resp["hits"]["hits"]
        ]

    # ── BM25 text search ──────────────────────────────────────────────────────

    def bm25_search(
        self,
        query_text: str,
        filter_dict: Optional[dict] = None,
        limit: int = 10,
    ) -> list[dict]:
        """Run BM25 full-text search over 'text' and 'title' fields."""
        filter_clauses = (
            [{"term": {k: v}} for k, v in filter_dict.items()] if filter_dict else []
        )
        query = {
            "bool": {
                "must": [
                    {"multi_match": {
                        "query": query_text,
                        "fields": ["title^2", "text"],
                        "type": "best_fields",
                    }}
                ],
                "filter": filter_clauses,
            }
        }
        resp = self._client.search(index=self._index, body={"size": limit, "query": query})
        return [
            {
                "id": h["_id"],
                "score": h["_score"],
                "payload": {k: v for k, v in h["_source"].items() if k != "vector"},
            }
            for h in resp["hits"]["hits"]
        ]

    def count(self) -> int:
        return self._client.count(index=self._index)["count"]


# Keep VectorStore as an alias so existing imports don't break
VectorStore = OpenSearchStore


@lru_cache(maxsize=1)
def get_vector_store() -> OpenSearchStore:
    s = get_settings()
    return OpenSearchStore(
        host=s.opensearch_host,
        port=s.opensearch_port,
        username=s.opensearch_username,
        password=s.opensearch_password,
        use_ssl=s.opensearch_use_ssl,
        verify_certs=s.opensearch_verify_certs,
        aws_region=s.opensearch_aws_region,
        index=s.opensearch_index,
        dimension=s.embedding_dimension,
    )
