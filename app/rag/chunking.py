"""Document chunking for runbooks (Markdown) and historical incidents (JSON)."""
import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Chunk:
    """A single indexable unit of text with provenance metadata."""

    chunk_id: str
    source_id: str
    source_type: str          # "runbook" | "historical_incident"
    text: str
    title: str = ""
    service: str = ""
    chunk_index: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


_MAX_CHUNK_CHARS = 1500


def chunk_runbook(runbook_id: str, title: str, content: str, service: str = "") -> list[Chunk]:
    """Split a runbook into per-section chunks (split on ## headings).

    Falls back to a single chunk when no sections are present.
    """
    # Split on any ## or deeper heading that appears at the start of a line
    parts = re.split(r"\n(?=##+ )", content)
    chunks: list[Chunk] = []

    for i, part in enumerate(parts):
        text = part.strip()
        if not text:
            continue

        # Extract the section title from the heading line
        section_title = title
        for line in text.splitlines():
            stripped = line.lstrip("#").strip()
            if line.startswith("#") and stripped:
                section_title = stripped
                break

        chunks.append(
            Chunk(
                chunk_id=f"{runbook_id}-{i}",
                source_id=runbook_id,
                source_type="runbook",
                text=text[:_MAX_CHUNK_CHARS],
                title=section_title,
                service=service,
                chunk_index=i,
                metadata={"runbook_id": runbook_id, "full_title": title},
            )
        )

    # Fallback when content has no headings
    if not chunks:
        chunks.append(
            Chunk(
                chunk_id=f"{runbook_id}-0",
                source_id=runbook_id,
                source_type="runbook",
                text=content[:_MAX_CHUNK_CHARS],
                title=title,
                service=service,
                chunk_index=0,
                metadata={"runbook_id": runbook_id, "full_title": title},
            )
        )

    return chunks


def chunk_incident(incident: dict) -> list[Chunk]:
    """Create a single searchable chunk from a historical incident record.

    All text fields are concatenated so both vector and BM25 search
    operate over the full incident narrative.
    """
    inc_id = incident["incident_id"]
    text = (
        f"Incident: {incident.get('description', '')}\n"
        f"Root Cause: {incident.get('root_cause', '')}\n"
        f"Resolution: {incident.get('resolution', '')}\n"
        f"Tags: {', '.join(incident.get('tags', []))}\n"
        f"Lessons Learned: {incident.get('lessons_learned', '')}"
    )
    title = f"{inc_id}: {incident.get('description', '')[:80]}"
    # Exclude verbose list fields from metadata payload stored in Qdrant
    metadata = {k: v for k, v in incident.items() if k not in ("follow_up_actions",)}

    return [
        Chunk(
            chunk_id=f"{inc_id}-0",
            source_id=inc_id,
            source_type="historical_incident",
            text=text[:_MAX_CHUNK_CHARS],
            title=title,
            service=incident.get("service", ""),
            chunk_index=0,
            metadata=metadata,
        )
    ]
