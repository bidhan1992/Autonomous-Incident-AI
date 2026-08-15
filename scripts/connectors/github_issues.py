"""GitHub Issues connector — fetches closed incident-labelled issues.

Real API docs: https://docs.github.com/en/rest/issues/issues

Required env vars (for real API):
  GITHUB_TOKEN   — Personal access token or GitHub App token (read:issues scope)
  GITHUB_ORG     — GitHub organisation name
  GITHUB_REPOS   — comma-separated repo names to scan (e.g. "course-catalog,enrollment")
  GITHUB_LABEL   — label used to mark incident issues (default: "incident")

If GITHUB_TOKEN is not set, simulated data is used automatically.
"""
import json
import logging
import os
import urllib.request
from pathlib import Path
from typing import Optional

from scripts.connectors import BaseConnector

logger = logging.getLogger(__name__)

_GH_API_BASE = "https://api.github.com"


class GitHubIssuesConnector(BaseConnector):
    source_system = "github_issues"

    def fetch(self) -> list[dict]:
        token = os.getenv("GITHUB_TOKEN", "")
        if token:
            return self._fetch_from_api(token)
        logger.info("GITHUB_TOKEN not set — using simulated GitHub Issues data")
        return self._fetch_simulated()

    def _fetch_from_api(self, token: str) -> list[dict]:
        """Real GitHub API — GET /repos/{org}/{repo}/issues?state=closed&labels=incident."""
        org = os.getenv("GITHUB_ORG", "")
        repos = os.getenv("GITHUB_REPOS", "").split(",")
        label = os.getenv("GITHUB_LABEL", "incident")

        issues = []
        for repo in repos:
            repo = repo.strip()
            if not repo:
                continue
            url = f"{_GH_API_BASE}/repos/{org}/{repo}/issues?state=closed&labels={label}&per_page=25"
            req = urllib.request.Request(url, headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            })
            with urllib.request.urlopen(req, timeout=15) as resp:
                for issue in json.loads(resp.read()):
                    issue["_repo"] = repo
                    issues.append(issue)
        return issues

    def _fetch_simulated(self) -> list[dict]:
        """Simulated GitHub Issues API responses matching real schema."""
        return [
            {
                "number": 312,
                "title": "[INCIDENT] Enrollment service memory leak — OOM kills every 6 hours",
                "body": (
                    "## Summary\n"
                    "Enrollment service pods OOM-killed every ~6 hours, causing brief outages.\n\n"
                    "## Root Cause\n"
                    "PDF export library (iText 7.1.14) holds file handles open after completion "
                    "when called concurrently. Under load (>50 concurrent PDF requests), heap "
                    "grows at ~80MB/hour. JVM never reclaims handles due to incorrect finalisation.\n\n"
                    "## Resolution\n"
                    "Upgraded iText to 7.2.3 which fixes the file handle leak. Added heap "
                    "monitoring alert at 80% usage. Pod memory limit increased to 2GB as interim.\n\n"
                    "## Lessons Learned\n"
                    "PDF libraries should be load-tested concurrently, not just sequentially. "
                    "Heap growth over time is a strong indicator of a file handle or object leak."
                ),
                "state": "closed",
                "created_at": "2024-09-03T07:45:00Z",
                "closed_at": "2024-09-03T14:20:00Z",
                "labels": [{"name": "incident"}, {"name": "P2"}, {"name": "memory"}],
                "user": {"login": "sara.lee"},
                "_repo": "enrollment",
            },
            {
                "number": 478,
                "title": "[INCIDENT] Student profile 500s — feature flag rollout set to 100% in prod",
                "body": (
                    "## Summary\n"
                    "Student profile service returning 500 for all profile update requests.\n\n"
                    "## Root Cause\n"
                    "Feature flag `enable_profile_v2_editor` was set to 100% rollout in "
                    "production by a misconfigured CI pipeline step. The v2 editor code path "
                    "has a null pointer exception when `address.region` is None (common for "
                    "international students).\n\n"
                    "## Resolution\n"
                    "Disabled feature flag via LaunchDarkly console. Errors stopped immediately. "
                    "Fixed null handling in v2 editor. Re-enabled at 5% canary.\n\n"
                    "## Lessons Learned\n"
                    "CI pipeline should validate feature flag rollout percentages. "
                    "Canary rollouts should never default to 100% in production."
                ),
                "state": "closed",
                "created_at": "2024-12-11T15:00:00Z",
                "closed_at": "2024-12-11T15:35:00Z",
                "labels": [{"name": "incident"}, {"name": "P1"}, {"name": "feature-flag"}],
                "user": {"login": "john.doe"},
                "_repo": "student-profile",
            },
        ]

    def transform_to_incident(self, raw: dict) -> Optional[dict]:
        """Map GitHub issue to internal incident schema."""
        inc_id = f"GH-{raw['number']}"
        repo = raw.get("_repo", "unknown")
        body = raw.get("body", "")

        def extract_section(text: str, heading: str) -> str:
            marker = f"## {heading}\n"
            if marker not in text:
                return ""
            start = text.index(marker) + len(marker)
            next_heading = text.find("\n## ", start)
            return text[start:next_heading].strip() if next_heading != -1 else text[start:].strip()

        severity = next(
            (l["name"] for l in raw.get("labels", []) if l["name"] in ("P1", "P2", "P3", "P4")),
            "P2",
        )
        tags = [l["name"] for l in raw.get("labels", []) if l["name"] not in ("incident",)]
        tags += [repo, "github_issues"]

        return {
            "incident_id": inc_id,
            "source_system": self.source_system,
            "source_url": f"https://github.com/example/{repo}/issues/{raw['number']}",
            "service": repo,
            "severity": severity,
            "description": raw["title"].replace("[INCIDENT] ", ""),
            "root_cause": extract_section(body, "Root Cause"),
            "resolution": extract_section(body, "Resolution"),
            "resolution_type": "deployment",
            "occurred_at": raw["created_at"],
            "resolved_at": raw.get("closed_at"),
            "tags": tags,
            "lessons_learned": extract_section(body, "Lessons Learned"),
            "reported_by": raw.get("user", {}).get("login", ""),
        }
