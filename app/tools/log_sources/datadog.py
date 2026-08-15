"""Datadog Logs source.

Real API docs: https://docs.datadoghq.com/api/latest/logs/#search-logs

Required env vars:
  LOG_SOURCE=datadog
  DATADOG_API_KEY=your-api-key
  DATADOG_APP_KEY=your-app-key
  DATADOG_SITE=datadoghq.com          (or datadoghq.eu, us3.datadoghq.com, etc.)
"""
import json
import logging
import os
import urllib.request
from typing import Optional

from app.config.settings import get_settings
from app.tools.log_sources.base import BaseLogSource

logger = logging.getLogger(__name__)


class DatadogLogSource(BaseLogSource):
    source_name = "datadog"

    def is_available(self) -> bool:
        return bool(get_settings().datadog_api_key)

    def search(
        self,
        service: str,
        start_time: str,
        end_time: str,
        query: Optional[str] = None,
        level: Optional[str] = None,
        limit: int = 50,
    ) -> list[dict]:
        settings = get_settings()
        site = settings.datadog_site or "datadoghq.com"

        # Build Datadog log query
        ddog_query = f"service:{service}"
        if level:
            ddog_query += f" status:{level.lower()}"
        if query:
            ddog_query += f" {query}"

        payload = json.dumps({
            "filter": {
                "query": ddog_query,
                "from": start_time,
                "to": end_time,
                "indexes": ["main"],
            },
            "sort": "timestamp",
            "page": {"limit": limit},
        }).encode()

        req = urllib.request.Request(
            f"https://api.{site}/api/v2/logs/events/search",
            data=payload,
            headers={
                "DD-API-KEY": settings.datadog_api_key,
                "DD-APPLICATION-KEY": settings.datadog_app_key,
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read())
        except Exception as exc:
            logger.warning("Datadog search failed: %s", exc)
            return []

        results = []
        for event in data.get("data", []):
            attrs = event.get("attributes", {})
            results.append(self._normalise({
                "timestamp": attrs.get("timestamp", ""),
                "service": service,
                "level": attrs.get("status", "INFO").upper(),
                "message": attrs.get("message", ""),
                "host": attrs.get("host", ""),
            }))

        return results
