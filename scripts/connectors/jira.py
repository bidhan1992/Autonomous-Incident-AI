"""Jira connector — fetches resolved incident tickets.

Real API docs: https://developer.atlassian.com/cloud/jira/platform/rest/v3/

Required env vars (for real API):
  JIRA_BASE_URL   — e.g. https://yourcompany.atlassian.net
  JIRA_EMAIL      — Atlassian account email
  JIRA_API_TOKEN  — API token (not password)
  JIRA_PROJECT    — Jira project key, e.g. OPS or INC
  JIRA_LABEL      — label to filter by (default: incident)

If JIRA_API_TOKEN is not set, simulated data is used automatically.
"""
import base64
import json
import logging
import os
import urllib.request
from typing import Optional

from scripts.connectors import BaseConnector

logger = logging.getLogger(__name__)


class JiraConnector(BaseConnector):
    source_system = "jira"

    def fetch(self) -> list[dict]:
        token = os.getenv("JIRA_API_TOKEN", "")
        if token:
            return self._fetch_from_api(token)
        logger.info("JIRA_API_TOKEN not set — using simulated Jira data")
        return self._fetch_simulated()

    def _fetch_from_api(self, token: str) -> list[dict]:
        """Real Jira REST API v3 — POST /rest/api/3/search with JQL."""
        base_url = os.getenv("JIRA_BASE_URL", "").rstrip("/")
        email = os.getenv("JIRA_EMAIL", "")
        project = os.getenv("JIRA_PROJECT", "OPS")
        label = os.getenv("JIRA_LABEL", "incident")

        creds = base64.b64encode(f"{email}:{token}".encode()).decode()
        jql = f'project = "{project}" AND labels = "{label}" AND status = Done ORDER BY resolved DESC'
        payload = json.dumps({
            "jql": jql,
            "maxResults": 25,
            "fields": ["summary", "description", "issuetype", "priority",
                       "status", "created", "resolutiondate", "labels",
                       "assignee", "comment"],
        }).encode()

        req = urllib.request.Request(
            f"{base_url}/rest/api/3/search",
            data=payload,
            headers={
                "Authorization": f"Basic {creds}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read())["issues"]

    def _fetch_simulated(self) -> list[dict]:
        """Simulated Jira API responses matching real schema."""
        return [
            {
                "key": "OPS-891",
                "fields": {
                    "summary": "INCIDENT: Course catalog DB connection not released after ORM upgrade",
                    "description": {
                        "type": "doc",
                        "content": [{"type": "paragraph", "content": [{"type": "text", "text": (
                            "Root Cause: SQLAlchemy 2.0 upgrade changed default session scoping. "
                            "Sessions were no longer automatically closed after request in async "
                            "context, causing connection pool to slowly fill with unreleased "
                            "connections over 4 hours until exhaustion. "
                            "Resolution: Added explicit session.close() in FastAPI dependency "
                            "cleanup and configured pool_pre_ping=True to detect stale connections. "
                            "Also reduced pool_size from 20 to 15 and added pool_timeout=10s. "
                            "Lessons Learned: ORM major version upgrades must include session "
                            "lifecycle regression tests under sustained load."
                        )}]}]
                    },
                    "issuetype": {"name": "Incident"},
                    "priority": {"name": "P1"},
                    "status": {"name": "Done"},
                    "created": "2025-01-14T09:00:00.000+0000",
                    "resolutiondate": "2025-01-14T11:30:00.000+0000",
                    "labels": ["incident", "database", "orm", "connection-pool"],
                    "assignee": {"displayName": "jane.smith"},
                    "comment": {"comments": []},
                },
            },
            {
                "key": "OPS-1024",
                "fields": {
                    "summary": "INCIDENT: Course catalog Redis cache key collision causing stale course data",
                    "description": {
                        "type": "doc",
                        "content": [{"type": "paragraph", "content": [{"type": "text", "text": (
                            "Root Cause: Cache key generation function did not include tenant ID, "
                            "causing courses from tenant A to overwrite courses from tenant B "
                            "when both had courses with the same course_id (e.g. CS101). "
                            "Affected ~2% of multi-tenant API calls. "
                            "Resolution: Updated cache key to include tenant_id prefix: "
                            "f'course:{tenant_id}:{course_id}'. Flushed entire Redis cache. "
                            "Lessons Learned: Cache key design must be reviewed for all "
                            "multi-tenant resources. Add tenant isolation integration tests."
                        )}]}]
                    },
                    "issuetype": {"name": "Incident"},
                    "priority": {"name": "P2"},
                    "status": {"name": "Done"},
                    "created": "2025-02-20T14:00:00.000+0000",
                    "resolutiondate": "2025-02-20T15:45:00.000+0000",
                    "labels": ["incident", "cache", "redis", "multi-tenant", "course-catalog"],
                    "assignee": {"displayName": "bob.chen"},
                    "comment": {"comments": []},
                },
            },
        ]

    def transform_to_incident(self, raw: dict) -> Optional[dict]:
        """Map Jira issue to internal incident schema."""
        inc_id = f"JIRA-{raw['key']}"
        fields = raw["fields"]

        # Extract plain text from Jira Atlassian Document Format (ADF)
        def adf_to_text(adf) -> str:
            """Convert Jira Atlassian Document Format (ADF) or plain string to text."""
            if isinstance(adf, str):
                return adf
            texts = []
            for block in adf.get("content", []):
                for inline in block.get("content", []):
                    if inline.get("type") == "text":
                        texts.append(inline.get("text", ""))
            return " ".join(texts)

        full_text = adf_to_text(fields.get("description") or "")

        def extract(text: str, label: str) -> str:
            if label not in text:
                return ""
            start = text.index(label) + len(label)
            endings = ["Root Cause:", "Resolution:", "Lessons Learned:"]
            end = len(text)
            for e in endings:
                if e != label and e in text[start:]:
                    end = min(end, start + text[start:].index(e))
            return text[start:end].strip()

        priority = fields.get("priority", {}).get("name", "P2")
        labels = fields.get("labels", [])
        service = next((l for l in labels if l in (
            "course-catalog", "enrollment", "authentication", "notification", "student-profile"
        )), "unknown")

        return {
            "incident_id": inc_id,
            "source_system": self.source_system,
            "source_url": f"https://yourcompany.atlassian.net/browse/{raw['key']}",
            "service": service or "unknown",
            "severity": priority if priority.startswith("P") else "P2",
            "description": fields["summary"].replace("INCIDENT: ", ""),
            "root_cause": extract(full_text, "Root Cause:"),
            "resolution": extract(full_text, "Resolution:"),
            "resolution_type": "deployment",
            "occurred_at": fields["created"],
            "resolved_at": fields.get("resolutiondate"),
            "tags": labels + ["jira"],
            "lessons_learned": extract(full_text, "Lessons Learned:"),
            "assigned_to": (fields.get("assignee") or {}).get("displayName", ""),
        }
