"""POST /incidents  •  GET /incidents/{incident_id}  •  GET /incidents/"""
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_incident_store
from app.models.incident import IncidentCreate, IncidentResponse, IncidentStatus
from app.storage.incident_store import IncidentStore

router = APIRouter(prefix="/incidents", tags=["incidents"])


@router.post("", response_model=IncidentResponse, status_code=status.HTTP_201_CREATED)
def create_incident(
    body: IncidentCreate,
    store: Annotated[IncidentStore, Depends(get_incident_store)],
) -> IncidentResponse:
    """Create a new incident record. Returns the incident ID to use in follow-up calls."""
    incident_id = f"INC-{uuid.uuid4().hex[:8].upper()}"
    now = datetime.utcnow()
    start_time = body.start_time or now

    state = {
        "messages": [],
        "incident_id": incident_id,
        "service": body.service,
        "severity": body.severity,
        "description": body.description,
        "start_time": start_time.isoformat() + "Z",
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
        "affected_services": [],
    }
    store.create(state)  # type: ignore[arg-type]

    return IncidentResponse(
        incident_id=incident_id,
        service=body.service,
        severity=body.severity,
        description=body.description,
        status=IncidentStatus.INTAKE,
        created_at=now,
    )


@router.get("", response_model=list[IncidentResponse])
def list_incidents(
    store: Annotated[IncidentStore, Depends(get_incident_store)],
) -> list[IncidentResponse]:
    """List all incidents."""
    results = []
    for s in store.list_all():
        results.append(
            IncidentResponse(
                incident_id=s["incident_id"],
                service=s["service"],
                severity=s["severity"],
                description=s["description"],
                status=IncidentStatus(s["status"]),
                created_at=datetime.fromisoformat(s["detected_at"].replace("Z", "+00:00")),
                resolved_at=datetime.fromisoformat(s["resolved_at"].replace("Z", "+00:00"))
                if s.get("resolved_at")
                else None,
                confidence=s.get("confidence"),
            )
        )
    return results


@router.get("/{incident_id}", response_model=IncidentResponse)
def get_incident(
    incident_id: str,
    store: Annotated[IncidentStore, Depends(get_incident_store)],
) -> IncidentResponse:
    """Get current state of an incident."""
    state = store.get(incident_id)
    if not state:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found")
    return IncidentResponse(
        incident_id=state["incident_id"],
        service=state["service"],
        severity=state["severity"],
        description=state["description"],
        status=IncidentStatus(state["status"]),
        created_at=datetime.fromisoformat(state["detected_at"].replace("Z", "+00:00")),
        resolved_at=datetime.fromisoformat(state["resolved_at"].replace("Z", "+00:00"))
        if state.get("resolved_at")
        else None,
        final_report=state.get("final_report"),
        confidence=state.get("confidence"),
    )
