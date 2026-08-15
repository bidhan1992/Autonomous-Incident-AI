"""Splunk log source.

Real API docs: https://docs.splunk.com/Documentation/Splunk/latest/RESTREF/RESTsearch

Required env vars:
  LOG_SOURCE=splunk
  SPLUNK_HOST=splunk.internal.example.com
  SPLUNK_PORT=8089
  SPLUNK_TOKEN=your-api-token            (Splunk auth token — NOT HEC token)
"""
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

from app.config.settings import get_settings
from app.tools.log_sources.base import BaseLogSource

logger = logging.getLogger(__name__)


class SplunkLogSource(BaseLogSource):
    source_name = "splunk"

    def is_available(self) -> bool:
        s = get_settings()
        return bool(s.splunk_host and s.splunk_token)

    def _base_url(self) -> str:
        s = get_settings()
        return f"https://{s.splunk_host}:{s.splunk_port}/services/search/jobs"

    def _headers(self) -> dict:
        return {
            "Authorization": f"Splunk {get_settings().splunk_token}",
            "Content-Type": "application/x-www-form-urlencoded",
        }

    def search(
        self,
        service: str,
        start_time: str,
        end_time: str,
        query: Optional[str] = None,
        level: Optional[str] = None,
        limit: int = 50,
    ) -> list[dict]:
        spl = f'search index={service} earliest="{start_time}" latest="{end_time}"'
        if level:
            spl += f' level={level}'
        if query:
            spl += f' "{query}"'
        spl += f" | head {limit}"

        # Create search job
        payload = urllib.parse.urlencode({"search": spl, "output_mode": "json"}).encode()
        req = urllib.request.Request(
            self._base_url(),
            data=payload,
            headers=self._headers(),
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                sid = json.loads(resp.read())["sid"]
        except Exception as exc:
            logger.warning("Splunk job creation failed: %s", exc)
            return []

        # Poll for results (simplified — real impl uses status check)
        results_url = f"{self._base_url()}/{sid}/results?output_mode=json&count={limit}"
        for _ in range(10):
            time.sleep(0.5)
            try:
                req = urllib.request.Request(results_url, headers=self._headers())
                with urllib.request.urlopen(req, timeout=15) as resp:
                    data = json.loads(resp.read())
                    if "results" in data:
                        break
            except urllib.error.HTTPError as e:
                if e.code == 204:  # still running
                    continue
                logger.warning("Splunk results fetch failed: %s", e)
                return []

        results = []
        for row in data.get("results", []):
            results.append(self._normalise({
                "timestamp": row.get("_time", ""),
                "service": service,
                "level": row.get("level", "INFO"),
                "message": row.get("_raw", row.get("message", "")),
                "host": row.get("host", ""),
            }))

        return results
