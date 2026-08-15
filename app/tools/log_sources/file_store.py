"""Local JSONL file log source — the fallback when no external source is configured."""
import json
from pathlib import Path
from typing import Optional

from app.config.settings import get_settings
from app.tools.log_sources.base import BaseLogSource, parse_dt


class FileLogSource(BaseLogSource):
    source_name = "file"

    def is_available(self) -> bool:
        return True  # always available

    def search(
        self,
        service: str,
        start_time: str,
        end_time: str,
        query: Optional[str] = None,
        level: Optional[str] = None,
        limit: int = 50,
    ) -> list[dict]:
        log_dir = Path(get_settings().data_path) / "logs" / service
        entries: list[dict] = []
        if not log_dir.exists():
            return entries

        for fpath in sorted(log_dir.glob("*.jsonl")):
            with fpath.open() as fh:
                for raw in fh:
                    raw = raw.strip()
                    if raw:
                        try:
                            entries.append(json.loads(raw))
                        except json.JSONDecodeError:
                            continue

        start_dt = parse_dt(start_time)
        end_dt = parse_dt(end_time)

        results = []
        for e in entries:
            ts = parse_dt(e.get("timestamp", "1970-01-01T00:00:00Z"))
            if ts < start_dt or ts > end_dt:
                continue
            if level and e.get("level") != level.upper():
                continue
            if query and query.lower() not in e.get("message", "").lower():
                continue
            results.append(self._normalise(e))

        return results[:limit]
