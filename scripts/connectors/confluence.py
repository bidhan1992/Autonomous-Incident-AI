"""Confluence connector — fetches runbook and post-mortem pages.

Real API docs: https://developer.atlassian.com/cloud/confluence/rest/v2/

Required env vars (for real API):
  CONFLUENCE_BASE_URL  — e.g. https://yourcompany.atlassian.net/wiki
  CONFLUENCE_EMAIL     — Atlassian account email
  CONFLUENCE_API_TOKEN — API token
  CONFLUENCE_SPACE     — Space key to fetch from, e.g. ENG or OPS
  CONFLUENCE_LABEL     — Label to filter pages (default: runbook)

If CONFLUENCE_API_TOKEN is not set, simulated data is used automatically.

Pages labelled "runbook" → written to data/runbooks/*.md
Pages labelled "post-mortem" → written to data/incidents/*.json
"""
import base64
import json
import logging
import os
import re
import urllib.request
from typing import Optional

from scripts.connectors import BaseConnector

logger = logging.getLogger(__name__)


def _html_to_markdown(html: str) -> str:
    """Minimal HTML → Markdown conversion (no external dependency)."""
    text = re.sub(r"<h1[^>]*>(.*?)</h1>", r"# \1", html, flags=re.DOTALL)
    text = re.sub(r"<h2[^>]*>(.*?)</h2>", r"## \1", text, flags=re.DOTALL)
    text = re.sub(r"<h3[^>]*>(.*?)</h3>", r"### \1", text, flags=re.DOTALL)
    text = re.sub(r"<strong[^>]*>(.*?)</strong>", r"**\1**", text, flags=re.DOTALL)
    text = re.sub(r"<li[^>]*>(.*?)</li>", r"- \1", text, flags=re.DOTALL)
    text = re.sub(r"<p[^>]*>(.*?)</p>", r"\1\n", text, flags=re.DOTALL)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


class ConfluenceConnector(BaseConnector):
    source_system = "confluence"

    def fetch(self) -> list[dict]:
        token = os.getenv("CONFLUENCE_API_TOKEN", "")
        if token:
            return self._fetch_from_api(token)
        logger.info("CONFLUENCE_API_TOKEN not set — using simulated Confluence data")
        return self._fetch_simulated()

    def _fetch_from_api(self, token: str) -> list[dict]:
        """Real Confluence REST API — GET /wiki/rest/api/content?spaceKey=...&label=..."""
        base_url = os.getenv("CONFLUENCE_BASE_URL", "").rstrip("/")
        email = os.getenv("CONFLUENCE_EMAIL", "")
        space = os.getenv("CONFLUENCE_SPACE", "ENG")
        label = os.getenv("CONFLUENCE_LABEL", "runbook")

        creds = base64.b64encode(f"{email}:{token}".encode()).decode()
        url = (
            f"{base_url}/rest/api/content"
            f"?spaceKey={space}&label={label}&expand=body.storage,metadata.labels&limit=25"
        )
        req = urllib.request.Request(url, headers={
            "Authorization": f"Basic {creds}",
            "Accept": "application/json",
        })
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read())["results"]

    def _fetch_simulated(self) -> list[dict]:
        """Simulated Confluence page API responses matching real schema."""
        return [
            {
                "id": "CON-001",
                "title": "SQS Backlog Exhaustion Runbook",
                "type": "page",
                "metadata": {
                    "labels": {"results": [{"name": "runbook"}, {"name": "sqs"}, {"name": "notification"}]}
                },
                "body": {
                    "storage": {
                        "value": (
                            "<h1>SQS Backlog Exhaustion Runbook</h1>"
                            "<h2>Overview</h2>"
                            "<p>This runbook covers incidents where an SQS queue backlog grows "
                            "unboundedly, causing message delivery failures and downstream service degradation.</p>"
                            "<h2>Symptoms</h2>"
                            "<ul>"
                            "<li>SQS ApproximateNumberOfMessagesVisible metric spiking</li>"
                            "<li>Notification service delivery failures increasing</li>"
                            "<li>Consumer service logs showing 'No messages processed in last N minutes'</li>"
                            "<li>Dead-letter queue receiving messages</li>"
                            "</ul>"
                            "<h2>Common Root Causes</h2>"
                            "<p><strong>1. Consumer thread pool exhausted</strong></p>"
                            "<p>All consumer threads blocked on a failing message. "
                            "Check for MessageGroupId collision in FIFO queues.</p>"
                            "<p><strong>2. Missing Dead-Letter Queue (DLQ)</strong></p>"
                            "<p>Failing messages re-appear indefinitely with no max receive count.</p>"
                            "<p><strong>3. Consumer service down</strong></p>"
                            "<p>No active consumers pulling from the queue.</p>"
                            "<p><strong>4. Message visibility timeout too short</strong></p>"
                            "<p>Messages become visible again before processing completes, "
                            "causing duplicate processing and apparent backlog growth.</p>"
                            "<h2>Diagnosis Steps</h2>"
                            "<p>1. Check SQS CloudWatch metrics: ApproximateNumberOfMessagesVisible, "
                            "NumberOfMessagesDeleted, NumberOfMessagesFailed.</p>"
                            "<p>2. Check consumer service logs for error patterns.</p>"
                            "<p>3. Check DLQ depth — high DLQ depth confirms persistent message failures.</p>"
                            "<p>4. Check consumer thread pool utilisation.</p>"
                            "<h2>Remediation</h2>"
                            "<p><strong>If consumer thread pool exhausted:</strong></p>"
                            "<p>Increase consumer thread pool size or redrive the blocked message "
                            "to DLQ manually: aws sqs change-message-visibility.</p>"
                            "<p><strong>If no DLQ configured:</strong></p>"
                            "<p>Add DLQ with maxReceiveCount=3. Existing failed messages will "
                            "continue to block until manually removed or redriven.</p>"
                            "<p><strong>If consumer service down:</strong></p>"
                            "<p>Restart consumer service. Messages will be processed on recovery.</p>"
                            "<h2>Escalation</h2>"
                            "<p>If backlog exceeds 10,000 messages and is not decreasing: "
                            "page Platform Engineering team immediately.</p>"
                            "<h2>Verification</h2>"
                            "<p>Confirm ApproximateNumberOfMessagesVisible is decreasing. "
                            "Confirm NumberOfMessagesDeleted is increasing. "
                            "Confirm downstream notification delivery is recovering.</p>"
                        )
                    }
                },
            },
            {
                "id": "CON-002",
                "title": "Cache Invalidation Failure Runbook",
                "type": "page",
                "metadata": {
                    "labels": {"results": [{"name": "runbook"}, {"name": "redis"}, {"name": "cache"}]}
                },
                "body": {
                    "storage": {
                        "value": (
                            "<h1>Cache Invalidation Failure Runbook</h1>"
                            "<h2>Overview</h2>"
                            "<p>This runbook covers incidents where cached data becomes stale or "
                            "incorrect, causing users to see outdated information or incorrect "
                            "responses despite data being updated in the database.</p>"
                            "<h2>Symptoms</h2>"
                            "<ul>"
                            "<li>Users report seeing outdated data after writes</li>"
                            "<li>Inconsistency between API responses for different users</li>"
                            "<li>Cache hit rate unusually high (>99%) during an incident</li>"
                            "<li>Database shows correct data but API returns stale data</li>"
                            "</ul>"
                            "<h2>Common Root Causes</h2>"
                            "<p><strong>1. Cache key collision (multi-tenant)</strong></p>"
                            "<p>Cache key does not include tenant ID, causing cross-tenant data leakage.</p>"
                            "<p><strong>2. Missing cache invalidation on write</strong></p>"
                            "<p>Write path does not call cache.delete() or cache.invalidate().</p>"
                            "<p><strong>3. Race condition between write and invalidation</strong></p>"
                            "<p>Cache re-populated with stale data between write and invalidation.</p>"
                            "<p><strong>4. Incorrect TTL</strong></p>"
                            "<p>TTL set too high — data stays cached long after it changes.</p>"
                            "<h2>Diagnosis Steps</h2>"
                            "<p>1. Reproduce the issue — fetch data via API (should show stale) "
                            "vs directly from database (should show fresh).</p>"
                            "<p>2. Check Redis for the cache key: redis-cli GET {cache_key}.</p>"
                            "<p>3. Verify cache key format includes all discriminating fields "
                            "(user_id, tenant_id, resource_id).</p>"
                            "<p>4. Check write path code for cache.delete() calls.</p>"
                            "<h2>Remediation</h2>"
                            "<p><strong>Immediate (all cases):</strong> Flush affected cache namespace.</p>"
                            "<pre>redis-cli --scan --pattern 'course:*' | xargs redis-cli del</pre>"
                            "<p><strong>If key collision:</strong> Fix key generation to include "
                            "missing discriminating field. Re-deploy.</p>"
                            "<p><strong>If missing invalidation:</strong> Add cache.delete(key) "
                            "to write path. Re-deploy.</p>"
                            "<h2>Verification</h2>"
                            "<p>Verify stale data is no longer returned. "
                            "Confirm cache miss rate increases briefly then stabilises. "
                            "Monitor database load during cache warm-up.</p>"
                        )
                    }
                },
            },
        ]

    def transform_to_incident(self, raw: dict) -> Optional[dict]:
        """Confluence post-mortem pages → incident JSON. Returns None for runbook pages."""
        labels = [l["name"] for l in raw.get("metadata", {}).get("labels", {}).get("results", [])]
        if "post-mortem" not in labels:
            return None  # runbook pages are handled by transform_to_runbook
        # Post-mortem parsing would follow the same HTML extraction pattern
        return None  # extend in Phase 7 with real post-mortem parsing

    def transform_to_runbook(self, raw: dict) -> Optional[tuple[str, str]]:
        """Confluence runbook pages → Markdown files."""
        labels = [l["name"] for l in raw.get("metadata", {}).get("labels", {}).get("results", [])]
        if "runbook" not in labels:
            return None

        html = raw.get("body", {}).get("storage", {}).get("value", "")
        markdown = _html_to_markdown(html)
        # Derive filename from page title
        filename = raw["title"].lower().replace(" ", "-") + ".md"
        filename = re.sub(r"[^a-z0-9\-.]", "", filename)
        return filename, markdown
