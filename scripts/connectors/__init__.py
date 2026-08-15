"""Abstract base for all knowledge source connectors.

Each connector:
  1. Fetches raw records from a source (real API or simulated fallback)
  2. Transforms records to the internal incident/runbook schema
  3. Writes to data/incidents/ or data/runbooks/

The pipeline from chunking onward is unchanged regardless of connector.
"""
import json
import logging
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


class BaseConnector(ABC):
    source_system: str   # set by each subclass, e.g. "pagerduty"

    def __init__(self, data_path: Path) -> None:
        self._data_path = data_path
        self._incidents_dir = data_path / "incidents"
        self._runbooks_dir = data_path / "runbooks"
        self._incidents_dir.mkdir(parents=True, exist_ok=True)
        self._runbooks_dir.mkdir(parents=True, exist_ok=True)

    @abstractmethod
    def fetch(self) -> list[dict]:
        """Return raw records from the source.

        Implementation must check for API credentials in env vars and
        call the real API if available; fall back to simulated data otherwise.
        """
        ...

    def transform_to_incident(self, raw: dict) -> Optional[dict]:
        """Override to map a raw API record to the internal incident schema."""
        return None

    def transform_to_runbook(self, raw: dict) -> Optional[tuple[str, str]]:
        """Override to map a raw API record to (filename, markdown_content)."""
        return None

    def sync(self) -> dict:
        """Fetch all records, transform, and write to disk."""
        records = self.fetch()
        incidents_written = runbooks_written = skipped = 0

        for raw in records:
            try:
                incident = self.transform_to_incident(raw)
                if incident:
                    dest = self._incidents_dir / f"{incident['incident_id']}.json"
                    dest.write_text(json.dumps(incident, indent=2))
                    incidents_written += 1
                    logger.info("Wrote incident %s from %s", incident["incident_id"], self.source_system)

                runbook = self.transform_to_runbook(raw)
                if runbook:
                    filename, content = runbook
                    dest = self._runbooks_dir / filename
                    dest.write_text(content)
                    runbooks_written += 1
                    logger.info("Wrote runbook %s from %s", filename, self.source_system)

                if not incident and not runbook:
                    skipped += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to process record from %s: %s", self.source_system, exc)
                skipped += 1

        return {
            "source": self.source_system,
            "records_fetched": len(records),
            "incidents_written": incidents_written,
            "runbooks_written": runbooks_written,
            "skipped": skipped,
        }
