"""Local JSON file deployment source — always-available fallback."""
import json
from pathlib import Path
from typing import Optional

from app.config.settings import get_settings
from app.tools.deployment_sources.base import BaseDeploymentSource, parse_dt


class FileDeploymentSource(BaseDeploymentSource):
    source_name = "file"

    def is_available(self) -> bool:
        return True

    def _dep_dir(self) -> Path:
        return Path(get_settings().data_path) / "deployments"

    def list_deployments(self, service: str, start_time: str, end_time: str) -> list[dict]:
        index_file = self._dep_dir() / "deployments_index.json"
        if not index_file.exists():
            return []
        index = json.loads(index_file.read_text())
        start_dt = parse_dt(start_time)
        end_dt = parse_dt(end_time)
        results = [
            self._tag(d)
            for d in index
            if d.get("service") == service
            and start_dt <= parse_dt(d["deployed_at"]) <= end_dt
        ]
        return sorted(results, key=lambda d: d["deployed_at"], reverse=True)

    def get_deployment(self, deployment_id: str) -> Optional[dict]:
        dep_file = self._dep_dir() / f"{deployment_id}.json"
        if not dep_file.exists():
            return None
        return self._tag(json.loads(dep_file.read_text()))
