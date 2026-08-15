"""Index runbooks and historical incidents into OpenSearch.

Replaces the Qdrant indexer from Phase 2. OpenSearch stores both the dense
vector field and the text fields, so a single index supports both k-NN
vector search and BM25 full-text search.
"""
import hashlib
import json
import logging
from pathlib import Path

from app.config.settings import get_settings
from app.rag.chunking import Chunk, chunk_incident, chunk_runbook
from app.rag.embeddings import embed_texts
from app.storage.vector_store import get_vector_store

logger = logging.getLogger(__name__)


def _stable_point_id(chunk_id: str) -> int:
    """Derive a stable uint64 Qdrant point ID from a chunk ID string."""
    return int(hashlib.sha256(chunk_id.encode()).hexdigest()[:16], 16)


def _load_runbook_chunks(data_path: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    runbook_dir = data_path / "runbooks"
    if not runbook_dir.exists():
        return chunks
    for fpath in sorted(runbook_dir.glob("*.md")):
        content = fpath.read_text()
        title = fpath.stem.replace("-", " ").title()
        for line in content.splitlines():
            if line.startswith("# "):
                title = line[2:].strip()
                break
        chunks.extend(chunk_runbook(fpath.stem, title, content))
    return chunks


def _load_incident_chunks(data_path: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    inc_dir = data_path / "incidents"
    if not inc_dir.exists():
        return chunks
    for fpath in sorted(inc_dir.glob("*.json")):
        try:
            incident = json.loads(fpath.read_text())
            chunks.extend(chunk_incident(incident))
        except (json.JSONDecodeError, KeyError) as exc:
            logger.warning("Skipping %s: %s", fpath.name, exc)
    return chunks


def index_all(batch_size: int = 32) -> dict:
    """Embed and upsert all documents into Qdrant. Returns a stats dict."""
    settings = get_settings()
    data_path = Path(settings.data_path)

    store = get_vector_store()
    store.ensure_index()

    runbook_chunks = _load_runbook_chunks(data_path)
    incident_chunks = _load_incident_chunks(data_path)
    all_chunks = runbook_chunks + incident_chunks

    if not all_chunks:
        logger.warning("No chunks found to index")
        return {"total_chunks": 0, "runbook_chunks": 0, "incident_chunks": 0}

    logger.info(
        "Indexing %d chunks (%d runbook, %d incident) in batches of %d",
        len(all_chunks), len(runbook_chunks), len(incident_chunks), batch_size,
    )

    indexed = 0
    for i in range(0, len(all_chunks), batch_size):
        batch = all_chunks[i : i + batch_size]
        texts = [c.text for c in batch]

        logger.info("Embedding batch %d/%d …", i // batch_size + 1, -(-len(all_chunks) // batch_size))
        vectors = embed_texts(texts)

        points = [
            {
                "id": _stable_point_id(c.chunk_id),
                "vector": v,
                "payload": {
                    "chunk_id": c.chunk_id,
                    "source_id": c.source_id,
                    "source_type": c.source_type,
                    "text": c.text,
                    "title": c.title,
                    "service": c.service,
                    "metadata": c.metadata,
                },
            }
            for c, v in zip(batch, vectors)
        ]
        store.upsert(points)
        indexed += len(batch)
        logger.info("Upserted %d / %d points", indexed, len(all_chunks))

    total_in_store = store.count()
    logger.info("Done. Qdrant collection '%s' now has %d points.", settings.qdrant_collection, total_in_store)

    return {
        "total_chunks": indexed,
        "runbook_chunks": len(runbook_chunks),
        "incident_chunks": len(incident_chunks),
        "qdrant_total_points": total_in_store,
    }
