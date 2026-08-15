"""Webhook endpoints — one per alert platform.

All webhooks follow the same pattern:
  1. Verify the request signature (skip if WEBHOOK_VERIFY_SIGNATURES=false)
  2. Parse the platform-specific payload into a ParsedAlert
  3. Skip resolved / non-firing alerts
  4. Create an incident (deduplication by external_id)
  5. Start the autonomous investigation in the background
  6. Return 200 immediately (async investigation)

The manual trigger flow (POST /incidents → POST /incidents/{id}/investigate)
remains fully operational as a fallback for humans and test scripts.

Signature verification docs:
  PagerDuty : https://developer.pagerduty.com/docs/ZG9jOjExMDI5NTkz-webhook-signatures
  Datadog   : https://docs.datadoghq.com/integrations/webhooks/#security
  CloudWatch: token in URL query param (simpler than SNS cert verification)
  New Relic : X-NR-WEBHOOK-KEY shared secret header
"""
import hashlib
import hmac
import json
import logging
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel

from app.api.dependencies import get_incident_store
from app.api.intake.parsers import (
    ParsedAlert,
    parse_cloudwatch,
    parse_datadog,
    parse_newrelic,
    parse_pagerduty,
)
from app.config.settings import get_settings
from app.models.incident import IncidentStatus
from app.storage.incident_store import InMemoryStore

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks", tags=["webhooks"])


# ── Shared helpers ─────────────────────────────────────────────────────────────

class WebhookResponse(BaseModel):
    status: str
    incident_id: Optional[str] = None
    message: str


def _normalise_service(raw: str) -> str:
    """Apply SERVICE_NAME_ALIASES map to get the canonical service name."""
    settings = get_settings()
    try:
        aliases: dict = json.loads(settings.service_name_aliases) if settings.service_name_aliases else {}
    except (json.JSONDecodeError, TypeError):
        aliases = {}
    return aliases.get(raw, raw)


def _find_cascade_parent(service: str, active_incidents: list[dict]) -> Optional[str]:
    """Return the parent incident_id if this service's alert is a cascade.

    Loads the service dependency graph and checks whether any upstream
    dependency is currently being investigated. If so, this alert is a
    downstream symptom (cascade) of the upstream root cause.
    """
    settings = get_settings()
    svc_file = Path(settings.data_path) / "services" / f"{service}.json"
    if not svc_file.exists():
        return None   # unknown service — can't determine topology

    try:
        svc_data = json.loads(svc_file.read_text())
    except (json.JSONDecodeError, OSError):
        return None

    upstreams: list[str] = svc_data.get("upstream_dependencies", [])
    if not upstreams:
        return None   # service has no upstream dependencies

    active_statuses = {
        s for s in IncidentStatus
        if s not in (IncidentStatus.RESOLVED, IncidentStatus.FAILED)
    }
    active_status_values = {s.value for s in active_statuses}

    for incident in active_incidents:
        if (
            incident.get("service") in upstreams
            and incident.get("status") in active_status_values
        ):
            logger.info(
                "Cascade detected: %s is downstream of %s (incident %s)",
                service, incident["service"], incident["incident_id"],
            )
            return incident["incident_id"]

    return None


def _create_and_investigate(alert: ParsedAlert, store, background_tasks: BackgroundTasks) -> Optional[str]:
    """Create an incident from a parsed alert and start investigation in background.

    Returns the incident_id if a new investigation was started, None if deduplicated.
    Applies:
      1. Service name normalisation (alias map)
      2. Same-service deduplication
      3. Dependency-aware cascade deduplication (Option 3)
    """
    # 1. Normalise service name across platforms
    service = _normalise_service(alert.service)
    all_incidents = store.list_all()

    # 2. Same-service deduplication
    for existing in all_incidents:
        if (
            existing.get("service") == service
            and existing.get("status") not in (
                IncidentStatus.RESOLVED.value, IncidentStatus.FAILED.value
            )
        ):
            logger.info(
                "Deduplicating %s alert — active investigation exists for %s",
                alert.source, service,
            )
            return None

    # 3. Cascade deduplication — check if an upstream dependency is being investigated
    parent_id = _find_cascade_parent(service, all_incidents)
    if parent_id:
        # Record this service as an affected cascade on the parent incident
        parent = store.get(parent_id)
        if parent is not None:
            affected = list(parent.get("affected_services", []))
            if service not in affected:
                affected.append(service)
                store.update(parent_id, {"affected_services": affected})
        logger.info(
            "Alert for %s suppressed — cascade of %s investigation",
            service, parent_id,
        )
        return None

    incident_id = f"INC-{uuid.uuid4().hex[:8].upper()}"
    now = datetime.utcnow()
    start_time = alert.start_time or now.isoformat() + "Z"

    state: dict = {
        "messages": [],
        "incident_id": incident_id,
        "service": service,          # normalised canonical name
        "severity": alert.severity,
        "description": f"[{alert.source.upper()}] {alert.description}",
        "start_time": start_time,
        "detected_at": now.isoformat() + "Z",
        "status": IncidentStatus.INTAKE.value,
        "investigation_plan": [],
        "completed_steps": [],
        "current_step": None,
        "replan_count": 0,
        "next_agent": None,
        "current_agent": None,
        "agent_focus": None,
        "critic_feedback": None,
        "evidence": [],
        "hypotheses": [],
        "active_hypothesis": None,
        "confidence": 0.0,
        "recommended_action": None,
        "risk_level": None,
        "human_approval": None,
        "approval_requested_at": None,
        "remediation_result": None,
        "verification_result": None,
        "tool_calls_log": [],
        "final_report": None,
        "resolved_at": None,
        "affected_services": [],     # populated when downstream cascades are detected
        "webhook_source": alert.source,
        "webhook_external_id": alert.external_id,
    }
    store.create(state)  # type: ignore[arg-type]

    # Start the LangGraph investigation asynchronously
    from app.api.routes.investigation import _run_investigation
    background_tasks.add_task(_run_investigation, incident_id, store)

    logger.info("Created incident %s from %s webhook (service=%s)", incident_id, alert.source, alert.service)
    return incident_id


def _verify_hmac(body: bytes, secret: str, signature_header: str, algorithm: str = "sha256") -> bool:
    """Verify an HMAC signature header against the raw request body."""
    if not secret:
        return True  # no secret configured — skip verification
    expected = hmac.new(secret.encode(), body, getattr(hashlib, algorithm)).hexdigest()
    # Strip 'sha256=' prefix if present (PagerDuty format)
    received = signature_header.split("=")[-1] if "=" in signature_header else signature_header
    return hmac.compare_digest(expected, received)


# ── CloudWatch / SNS ───────────────────────────────────────────────────────────

@router.post("/cloudwatch", response_model=WebhookResponse)
async def cloudwatch_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    store: Annotated[object, Depends(get_incident_store)],
    token: str = Query(default=""),
) -> WebhookResponse:
    """Receive CloudWatch alarm notifications delivered via SNS HTTP subscription.

    Register this URL in SNS as an HTTP/HTTPS subscription endpoint.
    Set CLOUDWATCH_WEBHOOK_TOKEN and append ?token=<value> to the subscription URL.
    """
    settings = get_settings()
    body_bytes = await request.body()

    # Token-based auth (simpler than SNS certificate verification)
    if settings.webhook_verify_signatures and settings.cloudwatch_webhook_token:
        if token != settings.cloudwatch_webhook_token:
            raise HTTPException(status_code=401, detail="Invalid webhook token")

    try:
        import json
        body = json.loads(body_bytes)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    # SNS sends a SubscriptionConfirmation — return 200 to confirm subscription
    if body.get("Type") == "SubscriptionConfirmation":
        logger.info("CloudWatch SNS subscription confirmation received")
        return WebhookResponse(status="confirmed", message="SNS subscription confirmed")

    alert = parse_cloudwatch(body)
    if not alert or alert.state != "firing":
        return WebhookResponse(status="skipped", message=f"Alert state: {alert.state if alert else 'unparseable'}")

    incident_id = _create_and_investigate(alert, store, background_tasks)
    return WebhookResponse(
        status="investigating" if incident_id else "deduplicated",
        incident_id=incident_id,
        message=f"Investigation started" if incident_id else "Active investigation already exists",
    )


# ── PagerDuty ─────────────────────────────────────────────────────────────────

@router.post("/pagerduty", response_model=WebhookResponse)
async def pagerduty_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    store: Annotated[object, Depends(get_incident_store)],
    x_pagerduty_signature: str = Header(default=""),
) -> WebhookResponse:
    """Receive PagerDuty V3 webhook events.

    Configure in PagerDuty: Integrations → Webhooks → Add webhook.
    Set PAGERDUTY_WEBHOOK_SECRET to the signing secret provided by PagerDuty.
    """
    settings = get_settings()
    body_bytes = await request.body()

    if settings.webhook_verify_signatures and settings.pagerduty_webhook_secret:
        if not _verify_hmac(body_bytes, settings.pagerduty_webhook_secret, x_pagerduty_signature):
            raise HTTPException(status_code=401, detail="Invalid PagerDuty signature")

    import json
    body = json.loads(body_bytes)
    alert = parse_pagerduty(body)
    if not alert or alert.state != "firing":
        return WebhookResponse(status="skipped", message=f"Alert state: {alert.state if alert else 'unparseable'}")

    incident_id = _create_and_investigate(alert, store, background_tasks)
    return WebhookResponse(
        status="investigating" if incident_id else "deduplicated",
        incident_id=incident_id,
        message="Investigation started" if incident_id else "Active investigation already exists",
    )


# ── Datadog ───────────────────────────────────────────────────────────────────

@router.post("/datadog", response_model=WebhookResponse)
async def datadog_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    store: Annotated[object, Depends(get_incident_store)],
    x_datadog_signature: str = Header(default=""),
) -> WebhookResponse:
    """Receive Datadog monitor alert webhooks.

    Configure in Datadog: Integrations → Webhooks → New webhook.
    Set DATADOG_WEBHOOK_SECRET to the secret you configure in Datadog.
    """
    settings = get_settings()
    body_bytes = await request.body()

    if settings.webhook_verify_signatures and settings.datadog_webhook_secret:
        if not _verify_hmac(body_bytes, settings.datadog_webhook_secret, x_datadog_signature):
            raise HTTPException(status_code=401, detail="Invalid Datadog signature")

    import json
    body = json.loads(body_bytes)
    alert = parse_datadog(body)
    if not alert or alert.state != "firing":
        return WebhookResponse(status="skipped", message=f"Alert state: {alert.state if alert else 'unparseable'}")

    incident_id = _create_and_investigate(alert, store, background_tasks)
    return WebhookResponse(
        status="investigating" if incident_id else "deduplicated",
        incident_id=incident_id,
        message="Investigation started" if incident_id else "Active investigation already exists",
    )


# ── New Relic ─────────────────────────────────────────────────────────────────

@router.post("/newrelic", response_model=WebhookResponse)
async def newrelic_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    store: Annotated[object, Depends(get_incident_store)],
    x_nr_webhook_key: str = Header(default=""),
) -> WebhookResponse:
    """Receive New Relic alert webhook notifications (Workflows / Alerts v3).

    Configure in New Relic: Alerts → Destinations → Webhook.
    Set NEWRELIC_WEBHOOK_KEY to the key you configure in New Relic.
    """
    settings = get_settings()
    body_bytes = await request.body()

    if settings.webhook_verify_signatures and settings.newrelic_webhook_key:
        if x_nr_webhook_key != settings.newrelic_webhook_key:
            raise HTTPException(status_code=401, detail="Invalid New Relic webhook key")

    import json
    body = json.loads(body_bytes)
    alert = parse_newrelic(body)
    if not alert or alert.state != "firing":
        return WebhookResponse(status="skipped", message=f"Alert state: {alert.state if alert else 'unparseable'}")

    incident_id = _create_and_investigate(alert, store, background_tasks)
    return WebhookResponse(
        status="investigating" if incident_id else "deduplicated",
        incident_id=incident_id,
        message="Investigation started" if incident_id else "Active investigation already exists",
    )
