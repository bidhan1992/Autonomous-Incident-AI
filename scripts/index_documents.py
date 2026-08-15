"""
index_documents.py — embed all runbooks and historical incidents into Qdrant.

Usage:
    # Start Qdrant first:
    docker compose up qdrant -d

    # Then run this script:
    python scripts/index_documents.py

After this completes, set RAG_ENABLED=true in your .env and restart the server.
"""
import logging
import sys
from pathlib import Path

# Make sure project root is on the path when called as a script
sys.path.insert(0, str(Path(__file__).parent.parent))

logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")

from app.config.settings import get_settings
from app.rag.indexer import index_all


def main() -> int:
    settings = get_settings()
    print(f"\nOpenSearch host  : {settings.opensearch_host}:{settings.opensearch_port}")
    print(f"Index            : {settings.opensearch_index}")
    print(f"Embedding model  : {settings.embedding_model}")
    print(f"Data path        : {settings.data_path}\n")

    try:
        stats = index_all()
        print("\nIndexing complete:")
        print(f"  Runbook chunks  : {stats['runbook_chunks']}")
        print(f"  Incident chunks : {stats['incident_chunks']}")
        print(f"  Total indexed   : {stats['total_chunks']}")
        print(f"  Qdrant points   : {stats['qdrant_total_points']}")
        print("\nNext step: set RAG_ENABLED=true in your .env and restart the server.")
        return 0
    except Exception as exc:
        logging.exception("Indexing failed: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
