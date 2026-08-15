"""Abstract base for all deployment source implementations."""
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Optional


def parse_dt(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class BaseDeploymentSource(ABC):
    """Every deployment source exposes this interface."""

    source_name: str  # set by each subclass

    @abstractmethod
    def list_deployments(
        self, service: str, start_time: str, end_time: str
    ) -> list[dict]:
        """Return deployment summaries in the time window, newest first."""
        ...

    @abstractmethod
    def get_deployment(self, deployment_id: str) -> Optional[dict]:
        """Return full deployment details or None if not found."""
        ...

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if this source is configured and reachable."""
        ...

    def _tag(self, record: dict) -> dict:
        record.setdefault("source", self.source_name)
        return record
