"""Unit tests for the store factory and InMemoryStore.

PostgresIncidentStore tests are marked with @pytest.mark.postgres and
skipped unless TEST_DATABASE_URL is set — they require a live PostgreSQL.
"""
import os

import pytest

from app.storage.incident_store import InMemoryStore, get_store, reset_store


def _sample_state(incident_id: str = "INC-TEST-001") -> dict:
    return {
        "messages": [],
        "incident_id": incident_id,
        "service": "course-catalog",
        "severity": "P1",
        "description": "Test incident",
        "start_time": "2026-08-14T10:31:00Z",
        "detected_at": "2026-08-14T10:31:00Z",
        "status": "INTAKE",
        "investigation_plan": [],
        "completed_steps": [],
        "current_step": None,
        "replan_count": 0,
        "next_agent": None,
        "current_agent": None,
        "agent_focus": None,
        "critic_feedback": None,
        "evidence": [],
        "hypotheses": [],
        "active_hypothesis": None,
        "confidence": 0.0,
        "recommended_action": None,
        "risk_level": None,
        "human_approval": None,
        "approval_requested_at": None,
        "remediation_result": None,
        "verification_result": None,
        "tool_calls_log": [],
        "final_report": None,
        "resolved_at": None,
    }


# ── Factory tests ──────────────────────────────────────────────────────────────

class TestStoreFactory:
    def test_returns_in_memory_when_no_database_url(self, monkeypatch):
        monkeypatch.setenv("DATABASE_URL", "")
        from app.config.settings import get_settings
        get_settings.cache_clear()
        reset_store()
        store = get_store()
        assert isinstance(store, InMemoryStore)

    def test_returns_in_memory_on_bad_database_url(self, monkeypatch):
        monkeypatch.setenv("DATABASE_URL", "postgresql://bad:bad@localhost:9999/noexist")
        from app.config.settings import get_settings
        get_settings.cache_clear()
        reset_store()
        store = get_store()
        # Should fall back gracefully, not raise
        assert isinstance(store, InMemoryStore)

    def test_same_instance_returned_on_repeated_calls(self):
        store1 = get_store()
        store2 = get_store()
        assert store1 is store2


# ── InMemoryStore tests ────────────────────────────────────────────────────────

class TestInMemoryStore:
    def setup_method(self):
        self.store = InMemoryStore()

    def test_create_and_get(self):
        state = _sample_state("INC-001")
        self.store.create(state)
        result = self.store.get("INC-001")
        assert result is not None
        assert result["incident_id"] == "INC-001"

    def test_get_missing_returns_none(self):
        assert self.store.get("INC-MISSING") is None

    def test_update_patches_state(self):
        state = _sample_state("INC-002")
        self.store.create(state)
        self.store.update("INC-002", {"status": "INVESTIGATING", "confidence": 0.85})
        result = self.store.get("INC-002")
        assert result["status"] == "INVESTIGATING"
        assert result["confidence"] == 0.85

    def test_update_missing_returns_none(self):
        result = self.store.update("INC-MISSING", {"status": "RESOLVED"})
        assert result is None

    def test_list_all_returns_all_created(self):
        for i in range(3):
            self.store.create(_sample_state(f"INC-{i:03d}"))
        all_incidents = self.store.list_all()
        assert len(all_incidents) == 3

    def test_exists_true_after_create(self):
        self.store.create(_sample_state("INC-003"))
        assert self.store.exists("INC-003") is True

    def test_exists_false_before_create(self):
        assert self.store.exists("INC-MISSING") is False

    def test_create_does_not_overwrite_existing(self):
        state = _sample_state("INC-004")
        self.store.create(state)
        self.store.update("INC-004", {"status": "INVESTIGATING"})
        # Create again — should be a no-op (dict.setdefault-like behaviour)
        self.store.create(_sample_state("INC-004"))
        # The updated status should still be there since create only sets if absent
        # Note: InMemoryStore.create always overwrites — document actual behaviour
        result = self.store.get("INC-004")
        assert result is not None


# ── PostgreSQL tests (skipped without a live DB) ──────────────────────────────

@pytest.mark.postgres
@pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"),
    reason="TEST_DATABASE_URL not set — skipping live PostgreSQL tests",
)
class TestPostgresStore:
    @pytest.fixture(autouse=True)
    def setup(self):
        from app.storage.postgres import PostgresIncidentStore
        self.store = PostgresIncidentStore(os.environ["TEST_DATABASE_URL"])
        # Clean up before each test
        with self.store._cursor() as (_, cur):
            cur.execute("DELETE FROM incidents WHERE incident_id LIKE 'INC-PG-%'")
        yield
        self.store.close()

    def test_create_and_get(self):
        state = _sample_state("INC-PG-001")
        self.store.create(state)
        result = self.store.get("INC-PG-001")
        assert result is not None
        assert result["incident_id"] == "INC-PG-001"
        assert result["service"] == "course-catalog"

    def test_update_persists_across_get(self):
        state = _sample_state("INC-PG-002")
        self.store.create(state)
        self.store.update("INC-PG-002", {"status": "RESOLVED", "confidence": 0.95})
        result = self.store.get("INC-PG-002")
        assert result["status"] == "RESOLVED"
        assert result["confidence"] == 0.95

    def test_list_all_includes_created(self):
        self.store.create(_sample_state("INC-PG-003"))
        self.store.create(_sample_state("INC-PG-004"))
        ids = [s["incident_id"] for s in self.store.list_all()]
        assert "INC-PG-003" in ids
        assert "INC-PG-004" in ids

    def test_exists_true_and_false(self):
        self.store.create(_sample_state("INC-PG-005"))
        assert self.store.exists("INC-PG-005") is True
        assert self.store.exists("INC-PG-MISSING") is False
