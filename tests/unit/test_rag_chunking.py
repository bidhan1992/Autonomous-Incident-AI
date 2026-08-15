"""Unit tests for the RAG chunking module — deterministic, no LLM or Qdrant."""
import pytest

from app.rag.chunking import Chunk, chunk_incident, chunk_runbook


class TestChunkRunbook:
    def test_splits_on_section_headings(self):
        content = "# My Runbook\n\nIntro text.\n\n## Symptoms\n\nHigh errors.\n\n## Remediation\n\nRollback."
        chunks = chunk_runbook("my-runbook", "My Runbook", content)
        assert len(chunks) >= 2  # at least Symptoms + Remediation sections

    def test_each_chunk_has_correct_source_id(self):
        content = "# Runbook\n\n## Section A\n\nText A.\n\n## Section B\n\nText B."
        chunks = chunk_runbook("test-rb", "Runbook", content)
        assert all(c.source_id == "test-rb" for c in chunks)

    def test_each_chunk_has_correct_source_type(self):
        chunks = chunk_runbook("rb", "Title", "# Title\n\n## S\n\nContent.")
        assert all(c.source_type == "runbook" for c in chunks)

    def test_chunk_ids_are_unique(self):
        content = "# T\n\n## A\n\nText.\n\n## B\n\nText.\n\n## C\n\nText."
        chunks = chunk_runbook("rb", "T", content)
        ids = [c.chunk_id for c in chunks]
        assert len(ids) == len(set(ids))

    def test_section_title_extracted_from_heading(self):
        content = "# Runbook\n\n## DB Connection Pool Exhaustion\n\nDetails here."
        chunks = chunk_runbook("rb", "Runbook", content)
        section_chunk = next((c for c in chunks if "DB Connection Pool" in c.title), None)
        assert section_chunk is not None

    def test_text_truncated_to_max_length(self):
        long_text = "x" * 3000
        content = f"# T\n\n## S\n\n{long_text}"
        chunks = chunk_runbook("rb", "T", content)
        assert all(len(c.text) <= 1500 for c in chunks)

    def test_fallback_chunk_when_no_headings(self):
        content = "Just plain text with no headings at all."
        chunks = chunk_runbook("rb", "Title", content)
        assert len(chunks) == 1
        assert chunks[0].chunk_id == "rb-0"

    def test_real_runbook_file_produces_multiple_chunks(self, set_data_path):
        """Smoke test against actual runbook on disk."""
        from pathlib import Path
        from app.config.settings import get_settings
        rb_file = Path(get_settings().data_path) / "runbooks" / "db-connection-pool-exhaustion.md"
        if not rb_file.exists():
            pytest.skip("Runbook file not found")
        content = rb_file.read_text()
        chunks = chunk_runbook("db-connection-pool-exhaustion", "DB Pool", content)
        assert len(chunks) >= 3  # Overview, Symptoms, Diagnosis, Remediation, …


class TestChunkIncident:
    def test_returns_single_chunk(self):
        incident = {
            "incident_id": "INC-TEST-001",
            "service": "course-catalog",
            "description": "5xx errors",
            "root_cause": "Pool exhausted",
            "resolution": "Rollback",
            "tags": ["database", "pool"],
            "lessons_learned": "Add alerts",
        }
        chunks = chunk_incident(incident)
        assert len(chunks) == 1

    def test_chunk_contains_all_key_fields(self):
        incident = {
            "incident_id": "INC-TEST-002",
            "service": "auth",
            "description": "Auth down",
            "root_cause": "Redis OOM",
            "resolution": "Purge cache",
            "tags": ["redis", "cache"],
            "lessons_learned": "Monitor evictions",
        }
        chunk = chunk_incident(incident)[0]
        assert "Auth down" in chunk.text
        assert "Redis OOM" in chunk.text
        assert "Purge cache" in chunk.text
        assert "redis" in chunk.text

    def test_source_type_is_historical_incident(self):
        incident = {
            "incident_id": "INC-TEST-003",
            "service": "svc",
            "description": "d",
            "root_cause": "r",
            "resolution": "s",
            "tags": [],
            "lessons_learned": "",
        }
        chunk = chunk_incident(incident)[0]
        assert chunk.source_type == "historical_incident"

    def test_service_field_propagated(self):
        incident = {
            "incident_id": "INC-TEST-004",
            "service": "enrollment",
            "description": "d",
            "root_cause": "r",
            "resolution": "s",
            "tags": [],
            "lessons_learned": "",
        }
        chunk = chunk_incident(incident)[0]
        assert chunk.service == "enrollment"

    def test_metadata_excludes_follow_up_actions(self):
        incident = {
            "incident_id": "INC-TEST-005",
            "service": "svc",
            "description": "d",
            "root_cause": "r",
            "resolution": "s",
            "tags": [],
            "lessons_learned": "",
            "follow_up_actions": ["do this", "do that"],
        }
        chunk = chunk_incident(incident)[0]
        assert "follow_up_actions" not in chunk.metadata
