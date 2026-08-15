"""POST /incidents/{incident_id}/investigate — starts the LangGraph investigation."""
import asyncio
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from pydantic import BaseModel

from app.api.dependencies import get_incident_store
from app.graph.incident_graph import get_graph
from app.models.incident import IncidentStatus
from app.storage.incident_store import IncidentStore

router = APIRouter(prefix="/incidents", tags=["investigation"])


class InvestigateResponse(BaseModel):
    incident_id: str
    status: str
    message: str


def _run_investigation(incident_id: str, store: IncidentStore) -> None:
    """Execute the LangGraph investigation synchronously (called from BackgroundTasks)."""
    state = store.get(incident_id)
    if not state:
        return

    store.update(incident_id, {"status": IncidentStatus.INVESTIGATING.value})
    graph = get_graph()
    config = {"configurable": {"thread_id": incident_id}}

    try:
        final_state = graph.invoke(state, config=config)
        # Merge final graph state back into the store
        store.update(
            incident_id,
            {
                "status": final_state.get("status", IncidentStatus.FAILED.value),
                "evidence": final_state.get("evidence", []),
                "hypotheses": final_state.get("hypotheses", []),
                "active_hypothesis": final_state.get("active_hypothesis"),
                "confidence": final_state.get("confidence", 0.0),
                "recommended_action": final_state.get("recommended_action"),
                "tool_calls_log": final_state.get("tool_calls_log", []),
                "final_report": final_state.get("final_report"),
                "resolved_at": final_state.get("resolved_at"),
                "messages": final_state.get("messages", []),
            },
        )
    except Exception as exc:  # noqa: BLE001
        store.update(
            incident_id,
            {"status": IncidentStatus.FAILED.value, "final_report": f"Investigation failed: {exc}"},
        )


@router.post("/{incident_id}/investigate", response_model=InvestigateResponse)
def start_investigation(
    incident_id: str,
    background_tasks: BackgroundTasks,
    store: Annotated[IncidentStore, Depends(get_incident_store)],
) -> InvestigateResponse:
    """Start an autonomous investigation for the given incident.

    The investigation runs asynchronously. Poll GET /incidents/{incident_id}
    to track progress, or GET /incidents/{incident_id}/report for the final report.
    """
    state = store.get(incident_id)
    if not state:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found")

    if state["status"] not in (IncidentStatus.INTAKE.value, IncidentStatus.REPLANNING.value):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Investigation already in progress or completed (status={state['status']})",
        )

    background_tasks.add_task(_run_investigation, incident_id, store)

    return InvestigateResponse(
        incident_id=incident_id,
        status=IncidentStatus.INVESTIGATING.value,
        message="Investigation started. Poll GET /incidents/{incident_id} for status updates.",
    )
