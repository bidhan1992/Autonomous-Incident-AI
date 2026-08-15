"""PagerDuty connector — fetches resolved incidents with post-mortem notes.

Real API docs: https://developer.pagerduty.com/api-reference/

Required env vars (for real API):
  PAGERDUTY_API_KEY   — REST API key (read-only scope sufficient)
  PAGERDUTY_SERVICE_IDS — comma-separated service IDs to filter (optional)

If PAGERDUTY_API_KEY is not set, simulated data is used automatically.
"""
import json
import logging
import os
from pathlib import Path
from typing import Optional

from scripts.connectors import BaseConnector

logger = logging.getLogger(__name__)

_PD_API_BASE = "https://api.pagerduty.com"


class PagerDutyConnector(BaseConnector):
    source_system = "pagerduty"

    def fetch(self) -> list[dict]:
        api_key = os.getenv("PAGERDUTY_API_KEY", "")
        if api_key:
            return self._fetch_from_api(api_key)
        logger.info("PAGERDUTY_API_KEY not set — using simulated PagerDuty data")
        return self._fetch_simulated()

    def _fetch_from_api(self, api_key: str) -> list[dict]:
        """Real PagerDuty API call — GET /incidents?statuses[]=resolved."""
        import urllib.request

        url = f"{_PD_API_BASE}/incidents?statuses[]=resolved&limit=25&include[]=body"
        service_ids = os.getenv("PAGERDUTY_SERVICE_IDS", "")
        if service_ids:
            for sid in service_ids.split(","):
                url += f"&service_ids[]={sid.strip()}"

        req = urllib.request.Request(url, headers={
            "Authorization": f"Token token={api_key}",
            "Accept": "application/vnd.pagerduty+json;version=2",
        })
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read())["incidents"]

    def _fetch_simulated(self) -> list[dict]:
        """Simulated PagerDuty API responses matching real schema."""
        return [
            {
                "id": "PT001",
                "incident_number": 5821,
                "title": "Notification service SQS backlog exhausted — delivery failures",
                "status": "resolved",
                "urgency": "high",
                "created_at": "2024-10-08T11:15:00Z",
                "resolved_at": "2024-10-08T12:40:00Z",
                "service": {"id": "SVC003", "name": "notification", "summary": "notification"},
                "priority": {"name": "P1"},
                "body": {
                    "details": (
                        "Root cause: SQS consumer thread pool exhausted due to unhandled "
                        "MessageGroupId collision — all 50 consumer threads blocked on a "
                        "single FIFO queue message that kept failing and re-appearing. "
                        "Resolution: Increased consumer thread pool from 50 to 200, added "
                        "dead-letter queue with max receive count = 3. Backlog cleared in "
                        "85 minutes. Lessons learned: FIFO queues require DLQ configuration "
                        "to prevent single failing messages from blocking all consumers."
                    )
                },
                "teams": [{"name": "Platform Engineering"}],
                "assignments": [{"assignee": {"name": "bob.chen"}}],
            },
            {
                "id": "PT002",
                "incident_number": 5944,
                "title": "Authentication service elevated latency cascading to course-catalog",
                "status": "resolved",
                "urgency": "high",
                "created_at": "2024-11-22T08:30:00Z",
                "resolved_at": "2024-11-22T09:15:00Z",
                "service": {"id": "SVC001", "name": "authentication", "summary": "authentication"},
                "priority": {"name": "P1"},
                "body": {
                    "details": (
                        "Root cause: JWT validation introduced a synchronous RSA key refresh "
                        "every 60 seconds that held a global lock, causing p99 latency to spike "
                        "to 4.2s. Downstream services (course-catalog, enrollment) timed out "
                        "waiting for auth validation. Resolution: Changed RSA key refresh to "
                        "async background thread, no lock held during validation. Latency "
                        "normalised within 2 minutes of deployment."
                    )
                },
                "teams": [{"name": "Security Platform"}],
                "assignments": [{"assignee": {"name": "alice.wong"}}],
            },
        ]

    def transform_to_incident(self, raw: dict) -> Optional[dict]:
        """Map PagerDuty incident JSON to internal incident schema."""
        inc_id = f"PD-{raw['incident_number']}"
        body_details = raw.get("body", {}).get("details", "")
        service_name = raw.get("service", {}).get("name", "unknown")
        priority = raw.get("priority", {}).get("name", "P2")
        urgency = raw.get("urgency", "high")

        # Extract root cause and resolution from body details if structured
        root_cause = body_details.split("Resolution:")[0].replace("Root cause:", "").strip() if "Root cause:" in body_details else body_details[:300]
        resolution = body_details.split("Resolution:")[1].split("Lessons")[0].strip() if "Resolution:" in body_details else ""
        lessons = body_details.split("Lessons learned:")[1].strip() if "Lessons learned:" in body_details else ""

        return {
            "incident_id": inc_id,
            "source_system": self.source_system,
            "source_url": f"https://app.pagerduty.com/incidents/{raw['id']}",
            "service": service_name,
            "severity": priority,
            "description": raw["title"],
            "root_cause": root_cause,
            "resolution": resolution,
            "resolution_type": "deployment",
            "occurred_at": raw["created_at"],
            "resolved_at": raw.get("resolved_at"),
            "duration_minutes": None,
            "tags": [service_name, urgency, "pagerduty"],
            "lessons_learned": lessons,
            "assigned_to": raw.get("assignments", [{}])[0].get("assignee", {}).get("name", ""),
        }
