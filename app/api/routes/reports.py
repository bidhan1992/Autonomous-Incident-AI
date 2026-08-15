"""GET /incidents/{incident_id}/report  •  /timeline  •  /evidence"""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from app.api.dependencies import get_incident_store
from app.storage.incident_store import IncidentStore

router = APIRouter(prefix="/incidents", tags=["reports"])


@router.get("/{incident_id}/report", response_class=PlainTextResponse)
def get_report(
    incident_id: str,
    store: Annotated[IncidentStore, Depends(get_incident_store)],
) -> str:
    """Return the final incident investigation report as plain text."""
    state = store.get(incident_id)
    if not state:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found")
    report = state.get("final_report")
    if not report:
        raise HTTPException(status_code=404, detail="Report not yet available")
    return report


class TimelineEntry(BaseModel):
    at: str
    agent: str
    tool_name: str
    latency_ms: float
    evidence_ids: list[str]


@router.get("/{incident_id}/timeline", response_model=list[TimelineEntry])
def get_timeline(
    incident_id: str,
    store: Annotated[IncidentStore, Depends(get_incident_store)],
) -> list[TimelineEntry]:
    """Return a chronological list of all tool calls made during investigation."""
    state = store.get(incident_id)
    if not state:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found")
    return [
        TimelineEntry(
            at=tc.get("called_at", ""),
            agent=tc.get("agent", "supervisor"),
            tool_name=tc.get("tool_name", ""),
            latency_ms=tc.get("latency_ms", 0.0),
            evidence_ids=tc.get("evidence_ids", []),
        )
        for tc in state.get("tool_calls_log", [])
    ]


@router.get("/{incident_id}/evidence")
def get_evidence(
    incident_id: str,
    store: Annotated[IncidentStore, Depends(get_incident_store)],
) -> list[dict]:
    """Return all evidence items collected during the investigation."""
    state = store.get(incident_id)
    if not state:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found")
    return state.get("evidence", [])
