"""Webhook payload parsers — one pure function per platform.

Each parser takes the raw JSON body dict and returns a ParsedAlert.
All parsers are deterministic and have no side effects, making them
fully unit-testable without any HTTP calls or external dependencies.
"""
import json
import re
from dataclasses import dataclass
from typing import Optional


@dataclass
class ParsedAlert:
    """Normalised alert extracted from any platform's webhook payload."""

    service: str
    severity: str          # P1 | P2 | P3 | P4
    description: str
    source: str            # cloudwatch | pagerduty | datadog | newrelic
    start_time: Optional[str]   # ISO8601 or None
    external_id: str       # platform's own alert/incident ID (for deduplication)
    state: str             # firing | resolved | unknown


# ── Severity helpers ───────────────────────────────────────────────────────────

def _map_urgency(urgency: str) -> str:
    return {"high": "P1", "low": "P2"}.get(urgency.lower(), "P2")


def _extract_severity_from_text(text: str) -> str:
    """Look for [P1] / [P2] / severity:P1 patterns in alert title or tags."""
    m = re.search(r"\[?(P[1-4])\]?", text, re.IGNORECASE)
    return m.group(1).upper() if m else "P2"


# ── CloudWatch / SNS ───────────────────────────────────────────────────────────

def parse_cloudwatch(body: dict) -> Optional[ParsedAlert]:
    """Parse an AWS CloudWatch alarm delivered via SNS HTTP subscription.

    SNS wraps the alarm JSON as a string in the 'Message' field.
    We also handle direct (non-SNS) CloudWatch payloads.

    Alarm naming convention expected: {service}-{metric}-{threshold}
    e.g. "course-catalog-5xx-high" → service = "course-catalog"
    """
    # SNS wraps the real alarm payload as a JSON string
    raw_message = body.get("Message", "")
    if raw_message:
        try:
            alarm = json.loads(raw_message)
        except (json.JSONDecodeError, TypeError):
            alarm = body
    else:
        alarm = body

    new_state = alarm.get("NewStateValue", "")
    if new_state == "OK":
        state = "resolved"
    elif new_state == "ALARM":
        state = "firing"
    else:
        state = "unknown"

    alarm_name = alarm.get("AlarmName", "")
    # Extract service from alarm name: "course-catalog-5xx-high" → "course-catalog"
    service = alarm_name.split("-")[0] if alarm_name else "unknown"
    # Try to match known service names more robustly
    known_prefixes = [
        "course-catalog", "student-profile", "enrollment", "notification", "authentication"
    ]
    for prefix in known_prefixes:
        if alarm_name.startswith(prefix):
            service = prefix
            break

    return ParsedAlert(
        service=service,
        severity="P1",   # CloudWatch alarm = always P1 by convention
        description=alarm.get("NewStateReason", alarm_name or "CloudWatch alarm triggered"),
        source="cloudwatch",
        start_time=alarm.get("StateChangeTime"),
        external_id=alarm_name or body.get("MessageId", ""),
        state=state,
    )


# ── PagerDuty ─────────────────────────────────────────────────────────────────

def parse_pagerduty(body: dict) -> Optional[ParsedAlert]:
    """Parse a PagerDuty webhook V3 payload.

    PagerDuty sends a list of messages. We process the first one.
    Handles both V2 (body.event) and V3 (body.messages[]) formats.
    """
    # V3 format
    messages = body.get("messages", [])
    if messages:
        msg = messages[0]
        event_type = msg.get("event", "")
        incident = msg.get("incident", {})
    else:
        # V2 format
        event_type = body.get("event", "")
        incident = body.get("incident", body)

    if "resolve" in event_type.lower():
        state = "resolved"
    elif "trigger" in event_type.lower() or "acknowledge" in event_type.lower():
        state = "firing"
    else:
        state = "unknown"

    service_obj = incident.get("service", {})
    service = service_obj.get("name", "unknown") if isinstance(service_obj, dict) else str(service_obj)
    # Normalize service name (PagerDuty names may include spaces/caps)
    service = service.lower().replace(" ", "-")

    urgency = incident.get("urgency", "high")
    severity = _map_urgency(urgency)

    return ParsedAlert(
        service=service,
        severity=severity,
        description=incident.get("title", incident.get("summary", "PagerDuty incident triggered")),
        source="pagerduty",
        start_time=incident.get("created_at"),
        external_id=incident.get("id", body.get("id", "")),
        state=state,
    )


# ── Datadog ───────────────────────────────────────────────────────────────────

def parse_datadog(body: dict) -> Optional[ParsedAlert]:
    """Parse a Datadog monitor webhook payload.

    Datadog sends a flat dict. Service is extracted from the 'tags' field
    using the 'service:...' tag convention.
    """
    alert_transition = body.get("alert_transition", body.get("type", "")).lower()
    if "recovered" in alert_transition or "resolved" in alert_transition:
        state = "resolved"
    elif "triggered" in alert_transition or "no data" in alert_transition:
        state = "firing"
    else:
        state = "unknown"

    # Extract service from Datadog tags: "service:course-catalog,env:production"
    tags_raw = body.get("tags", "")
    service = "unknown"
    if tags_raw:
        tags = [t.strip() for t in tags_raw.split(",")]
        for tag in tags:
            if tag.startswith("service:"):
                service = tag.split(":", 1)[1]
                break

    title = body.get("title", "")
    severity = _extract_severity_from_text(tags_raw + " " + title)

    # Datadog date is Unix timestamp (seconds)
    date_ts = body.get("date", 0)
    start_time = None
    if date_ts:
        from datetime import datetime, timezone
        start_time = datetime.fromtimestamp(int(date_ts), tz=timezone.utc).isoformat()

    return ParsedAlert(
        service=service,
        severity=severity,
        description=title or body.get("body", "Datadog monitor alert triggered"),
        source="datadog",
        start_time=start_time,
        external_id=str(body.get("id", body.get("alert_id", ""))),
        state=state,
    )


# ── New Relic ─────────────────────────────────────────────────────────────────

def parse_newrelic(body: dict) -> Optional[ParsedAlert]:
    """Parse a New Relic alert webhook payload (Workflows / Alerts v3).

    New Relic sends either the legacy alert format or the newer Workflows format.
    We handle both.
    """
    # Workflows format
    state_str = body.get("state", body.get("current_state", "")).upper()
    if state_str in ("RESOLVED", "CLOSED"):
        state = "resolved"
    elif state_str in ("ACTIVATED", "OPEN", "TRIGGERED"):
        state = "firing"
    else:
        state = "unknown"

    # Extract service — New Relic uses entityNames or targets
    entity_names = body.get("entityNames", body.get("targets", []))
    if isinstance(entity_names, list) and entity_names:
        first = entity_names[0]
        service = first.get("name", first) if isinstance(first, dict) else str(first)
    else:
        service = body.get("service", "unknown")
    service = service.lower().replace(" ", "-")

    nr_severity = body.get("severity", body.get("priority", "CRITICAL")).upper()
    severity_map = {"CRITICAL": "P1", "HIGH": "P2", "MEDIUM": "P3", "LOW": "P4"}
    severity = severity_map.get(nr_severity, "P2")

    # opened_at is Unix timestamp in milliseconds
    opened_ms = body.get("openedAt", 0)
    start_time = None
    if opened_ms:
        from datetime import datetime, timezone
        start_time = datetime.fromtimestamp(int(opened_ms) / 1000, tz=timezone.utc).isoformat()

    description = (
        body.get("title")
        or body.get("condition_name")
        or body.get("policy_name")
        or "New Relic alert triggered"
    )

    return ParsedAlert(
        service=service,
        severity=severity,
        description=description,
        source="newrelic",
        start_time=start_time,
        external_id=str(body.get("issueId", body.get("incident_id", ""))),
        state=state,
    )
