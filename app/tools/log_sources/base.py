"""Abstract base for all log source implementations."""
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Optional


def parse_dt(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class BaseLogSource(ABC):
    """Every log source exposes this interface so tools.logs is source-agnostic."""

    source_name: str  # set by each subclass

    @abstractmethod
    def search(
        self,
        service: str,
        start_time: str,
        end_time: str,
        query: Optional[str] = None,
        level: Optional[str] = None,
        limit: int = 50,
    ) -> list[dict]:
        """Return log entries matching the criteria as plain dicts."""
        ...

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if the source is configured and reachable."""
        ...

    def _normalise(self, entry: dict) -> dict:
        """Ensure every entry carries a source tag."""
        entry.setdefault("source", self.source_name)
        return entry
