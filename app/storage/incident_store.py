"""Incident store — returns PostgreSQL store when DATABASE_URL is configured,
falls back to the in-memory store otherwise.

Both implementations expose the same interface:
  create / get / update / list_all / exists

This means no code outside this module needs to know which backend is active.
"""
import logging
import threading
from typing import Optional, Union

from app.graph.state import IncidentState
from app.models.incident import IncidentStatus

logger = logging.getLogger(__name__)


class InMemoryStore:
    """Thread-safe dict-backed store — used when no DATABASE_URL is configured."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._store: dict[str, IncidentState] = {}

    def create(self, state: IncidentState) -> None:
        with self._lock:
            self._store[state["incident_id"]] = state

    def get(self, incident_id: str) -> Optional[IncidentState]:
        with self._lock:
            return self._store.get(incident_id)

    def update(self, incident_id: str, patch: dict) -> Optional[IncidentState]:
        with self._lock:
            if incident_id not in self._store:
                return None
            self._store[incident_id].update(patch)  # type: ignore[typeddict-item]
            return self._store[incident_id]

    def list_all(self) -> list[IncidentState]:
        with self._lock:
            return list(self._store.values())

    def exists(self, incident_id: str) -> bool:
        with self._lock:
            return incident_id in self._store


# Keep the old name as an alias so existing imports don't break
IncidentStore = InMemoryStore

# Module-level singleton — replaced by get_store() on first call
_store: Optional[Union[InMemoryStore, "PostgresIncidentStore"]] = None  # noqa: F821


def get_store():
    """Return the active store.

    Priority:
      1. PostgreSQL  — when DATABASE_URL is set and connection succeeds
      2. InMemory    — fallback for local dev and tests
    """
    global _store
    if _store is not None:
        return _store

    from app.config.settings import get_settings
    settings = get_settings()

    if settings.database_url:
        try:
            from app.storage.postgres import PostgresIncidentStore
            _store = PostgresIncidentStore(settings.database_url)
            logger.info("Incident store: PostgreSQL (%s)", settings.database_url.split("@")[-1])
            return _store
        except Exception as exc:
            logger.warning(
                "PostgreSQL connection failed — falling back to in-memory store: %s", exc
            )

    _store = InMemoryStore()
    logger.info("Incident store: in-memory (ephemeral)")
    return _store


def reset_store() -> None:
    """Force a fresh store on the next call — used in tests."""
    global _store
    _store = None

