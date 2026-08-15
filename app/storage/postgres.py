"""PostgreSQL-backed incident store.

Uses psycopg2 with a thread-safe connection pool.
The full IncidentState is stored as JSONB in a single column — flexible
enough to evolve without schema migrations during development phases.

LangChain AnyMessage objects are serialised with messages_to_dict /
messages_from_dict before being written so they survive round-trips.

Tables are created automatically on first connection.
"""
import json
import logging
from contextlib import contextmanager
from typing import Optional

logger = logging.getLogger(__name__)

_DDL = """
CREATE TABLE IF NOT EXISTS incidents (
    incident_id  TEXT        PRIMARY KEY,
    service      TEXT        NOT NULL,
    severity     TEXT        NOT NULL,
    status       TEXT        NOT NULL,
    state        JSONB       NOT NULL,
    created_at   TIMESTAMPTZ DEFAULT NOW(),
    updated_at   TIMESTAMPTZ DEFAULT NOW(),
    resolved_at  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_incidents_service ON incidents (service);
CREATE INDEX IF NOT EXISTS idx_incidents_status  ON incidents (status);
"""


def _serialize_state(state: dict) -> str:
    """Convert IncidentState to a JSON string safe for PostgreSQL JSONB."""
    data = dict(state)
    msgs = data.get("messages")
    if msgs:
        try:
            from langchain_core.messages import messages_to_dict
            data["messages"] = messages_to_dict(msgs)
        except Exception:
            data["messages"] = []
    return json.dumps(data, default=str)


def _deserialize_state(raw: dict) -> dict:
    """Restore IncidentState from the JSONB dict returned by psycopg2."""
    msgs = raw.get("messages")
    if msgs:
        try:
            from langchain_core.messages import messages_from_dict
            raw["messages"] = messages_from_dict(msgs)
        except Exception:
            raw["messages"] = []
    return raw


class PostgresIncidentStore:
    """Full-ACID incident store backed by PostgreSQL."""

    def __init__(self, database_url: str) -> None:
        from psycopg2.pool import ThreadedConnectionPool

        self._pool = ThreadedConnectionPool(minconn=1, maxconn=10, dsn=database_url)
        self._ensure_schema()
        logger.info("PostgresIncidentStore connected")

    @contextmanager
    def _cursor(self):
        """Yield (conn, cursor), commit on success, rollback on error."""
        conn = self._pool.getconn()
        try:
            with conn.cursor() as cur:
                yield conn, cur
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            self._pool.putconn(conn)

    def _ensure_schema(self) -> None:
        with self._cursor() as (_, cur):
            cur.execute(_DDL)

    # ── Public interface (mirrors InMemoryStore) ────────────────────────────

    def create(self, state: dict) -> None:
        with self._cursor() as (_, cur):
            cur.execute(
                """
                INSERT INTO incidents (incident_id, service, severity, status, state)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (incident_id) DO NOTHING
                """,
                (
                    state["incident_id"], state["service"],
                    state["severity"], state["status"],
                    _serialize_state(state),
                ),
            )

    def get(self, incident_id: str) -> Optional[dict]:
        with self._cursor() as (_, cur):
            cur.execute("SELECT state FROM incidents WHERE incident_id = %s", (incident_id,))
            row = cur.fetchone()
        return _deserialize_state(row[0]) if row else None

    def update(self, incident_id: str, patch: dict) -> Optional[dict]:
        current = self.get(incident_id)
        if current is None:
            return None
        current.update(patch)
        with self._cursor() as (_, cur):
            cur.execute(
                """
                UPDATE incidents
                SET state = %s, status = %s, updated_at = NOW(), resolved_at = %s
                WHERE incident_id = %s
                """,
                (
                    _serialize_state(current),
                    current.get("status", ""),
                    current.get("resolved_at"),
                    incident_id,
                ),
            )
        return current

    def list_all(self) -> list[dict]:
        with self._cursor() as (_, cur):
            cur.execute("SELECT state FROM incidents ORDER BY created_at DESC")
            rows = cur.fetchall()
        return [_deserialize_state(r[0]) for r in rows]

    def exists(self, incident_id: str) -> bool:
        with self._cursor() as (_, cur):
            cur.execute("SELECT 1 FROM incidents WHERE incident_id = %s", (incident_id,))
            return cur.fetchone() is not None

    def close(self) -> None:
        self._pool.closeall()
