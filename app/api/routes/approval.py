"""Approval endpoints — human-in-the-loop gate before any remediation executes.

Flow:
  1. Investigation pauses at approval_gate_node (LangGraph interrupt)
  2. GET /incidents/{id}/approval-details  → engineer reviews what the AI found
  3. POST /incidents/{id}/approve          → engineer approves
     - For code_fix: GitHub PR is created automatically (if GITHUB_TOKEN set)
     - For rollback/restart: action executes immediately
  4. POST /incidents/{id}/reject           → engineer rejects, investigation re-plans

The AI never executes anything without explicit human approval.
"""
import json
import logging
import os
import urllib.request
from typing import Annotated, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel

from app.api.dependencies import get_incident_store
from app.models.incident import IncidentStatus

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/incidents", tags=["approval"])

# Action types that require a code change → suggest / create a GitHub PR
_CODE_FIX_ACTIONS = {"code_fix", "create_pr", "hotfix"}


# ── Request / response models ──────────────────────────────────────────────────

class ApprovalRequest(BaseModel):
    comment: str = ""
    # For code_fix actions: True = create PR automatically (requires GITHUB_TOKEN)
    create_pr: bool = True


class ApprovalResponse(BaseModel):
    incident_id: str
    approved: bool
    message: str
    pr_url: Optional[str] = None   # GitHub PR URL (if PR was created)


class ApprovalDetails(BaseModel):
    """What the engineer sees before deciding to approve or reject."""
    incident_id: str
    service: str
    severity: str
    root_cause: str
    confidence: float
    action_type: str
    action_parameters: dict
    risk_level: str
    justification: str
    supporting_evidence: list[str]
    requires_pr: bool
    pr_suggestion: Optional[dict] = None


# ── GitHub PR creation ────────────────────────────────────────────────────────

def _build_pr_suggestion(state: dict) -> dict:
    """Build a PR description from the current incident state."""
    hypothesis = state.get("active_hypothesis") or {}
    action = state.get("recommended_action") or {}
    service = state.get("service", "unknown")
    incident_id = state.get("incident_id", "INC-000")

    return {
        "title": f"fix({service}): {hypothesis.get('statement', 'Fix incident root cause')[:80]}",
        "description": (
            f"## Context\n"
            f"Incident: {incident_id} — {service} ({state.get('severity', 'P1')})\n\n"
            f"## Root Cause\n{hypothesis.get('statement', '')}\n\n"
            f"## Proposed Fix\n{action.get('justification', '')}\n\n"
            f"## Evidence\n"
            + "\n".join(f"- {eid}" for eid in hypothesis.get("supporting_evidence", []))
            + f"\n\n## Testing\n"
            f"- Verify error rate drops below 1% after deployment\n"
            f"- Load test the changed component in staging\n"
        ),
        "branch": f"fix/{service}-{incident_id.lower()}",
        "base": "main",
        "labels": ["incident-fix", state.get("severity", "p1").lower(), service],
        "note": "Suggested by AI incident investigation. Review and modify before merging.",
    }


def _create_github_pr(service: str, pr_suggestion: dict) -> Optional[str]:
    """Create a GitHub PR and return its URL. Returns None if GITHUB_TOKEN not set."""
    token = os.getenv("GITHUB_TOKEN", "")
    org = os.getenv("GITHUB_ORG", "")
    if not token or not org:
        logger.info("GITHUB_TOKEN/GITHUB_ORG not set — skipping automatic PR creation")
        return None

    payload = json.dumps({
        "title": pr_suggestion["title"],
        "head": pr_suggestion["branch"],
        "base": pr_suggestion.get("base", "main"),
        "body": pr_suggestion["description"],
        "draft": True,   # always draft — engineer reviews before merging
    }).encode()

    req = urllib.request.Request(
        f"https://api.github.com/repos/{org}/{service}/pulls",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
            pr_url = data.get("html_url", "")
            logger.info("GitHub PR created: %s", pr_url)
            return pr_url
    except Exception as exc:
        logger.warning("GitHub PR creation failed: %s", exc)
        return None


# ── Graph resumption ───────────────────────────────────────────────────────────

def _resume_graph(incident_id: str, decision: dict, store) -> None:
    """Resume the paused LangGraph graph with the human's decision."""
    from langgraph.types import Command
    from app.graph.incident_graph import get_graph

    graph = get_graph()
    config = {"configurable": {"thread_id": incident_id}}
    try:
        final_state = graph.invoke(Command(resume=decision), config=config)
        store.update(incident_id, {
            "status": final_state.get("status", IncidentStatus.FAILED.value),
            "human_approval": final_state.get("human_approval"),
            "remediation_result": final_state.get("remediation_result"),
            "verification_result": final_state.get("verification_result"),
            "evidence": final_state.get("evidence", []),
            "tool_calls_log": final_state.get("tool_calls_log", []),
            "final_report": final_state.get("final_report"),
            "resolved_at": final_state.get("resolved_at"),
        })
    except Exception as exc:
        logger.error("Graph resumption failed for %s: %s", incident_id, exc)
        store.update(incident_id, {"status": IncidentStatus.FAILED.value})


# ── Endpoints ──────────────────────────────────────────────────────────────────

@router.get("/{incident_id}/approval-details", response_model=ApprovalDetails)
def get_approval_details(
    incident_id: str,
    store: Annotated[object, Depends(get_incident_store)],
) -> ApprovalDetails:
    """Return everything the engineer needs to approve or reject the remediation."""
    state = store.get(incident_id)
    if not state:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found")
    if state["status"] != IncidentStatus.AWAITING_APPROVAL.value:
        raise HTTPException(
            status_code=409,
            detail=f"Incident is not awaiting approval (status={state['status']})",
        )

    hypothesis = state.get("active_hypothesis") or {}
    action = state.get("recommended_action") or {}
    action_type = action.get("action_type", "none")
    requires_pr = action_type in _CODE_FIX_ACTIONS

    return ApprovalDetails(
        incident_id=incident_id,
        service=state["service"],
        severity=state["severity"],
        root_cause=hypothesis.get("statement", ""),
        confidence=hypothesis.get("confidence", 0.0),
        action_type=action_type,
        action_parameters=action.get("parameters", {}),
        risk_level=action.get("risk_level", "MEDIUM"),
        justification=action.get("justification", ""),
        supporting_evidence=hypothesis.get("supporting_evidence", []),
        requires_pr=requires_pr,
        pr_suggestion=_build_pr_suggestion(state) if requires_pr else None,
    )


@router.post("/{incident_id}/approve", response_model=ApprovalResponse)
def approve_remediation(
    incident_id: str,
    background_tasks: BackgroundTasks,
    store: Annotated[object, Depends(get_incident_store)],
    body: ApprovalRequest = ApprovalRequest(),
) -> ApprovalResponse:
    """Approve the proposed remediation.

    For code_fix actions with create_pr=True: creates a GitHub draft PR automatically.
    For rollback/restart actions: the action executes immediately on graph resumption.
    """
    state = store.get(incident_id)
    if not state:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found")
    if state["status"] != IncidentStatus.AWAITING_APPROVAL.value:
        raise HTTPException(
            status_code=409,
            detail=f"Incident is not awaiting approval (status={state['status']})",
        )

    action = state.get("recommended_action") or {}
    action_type = action.get("action_type", "none")
    pr_url: Optional[str] = None

    # Auto-create GitHub PR for code-level fixes
    if action_type in _CODE_FIX_ACTIONS and body.create_pr:
        pr_suggestion = _build_pr_suggestion(state)
        pr_url = _create_github_pr(state["service"], pr_suggestion)

    store.update(incident_id, {
        "human_approval": True,
        "status": IncidentStatus.EXECUTING.value,
    })

    # Resume the paused graph — pass PR URL to the graph state if created
    decision = {"approved": True, "comment": body.comment, "pr_url": pr_url}
    background_tasks.add_task(_resume_graph, incident_id, decision, store)

    msg = "Remediation approved."
    if pr_url:
        msg += f" Draft PR created: {pr_url}"
    elif action_type in _CODE_FIX_ACTIONS:
        msg += " (Set GITHUB_TOKEN + GITHUB_ORG to enable automatic PR creation)"

    return ApprovalResponse(
        incident_id=incident_id,
        approved=True,
        message=msg,
        pr_url=pr_url,
    )


@router.post("/{incident_id}/reject", response_model=ApprovalResponse)
def reject_remediation(
    incident_id: str,
    background_tasks: BackgroundTasks,
    store: Annotated[object, Depends(get_incident_store)],
    body: ApprovalRequest = ApprovalRequest(),
) -> ApprovalResponse:
    """Reject the proposed remediation. The investigation will re-plan."""
    state = store.get(incident_id)
    if not state:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found")
    if state["status"] != IncidentStatus.AWAITING_APPROVAL.value:
        raise HTTPException(
            status_code=409,
            detail=f"Incident is not awaiting approval (status={state['status']})",
        )

    store.update(incident_id, {
        "human_approval": False,
        "status": IncidentStatus.REPLANNING.value,
    })

    decision = {
        "approved": False,
        "reason": body.comment or "Rejected by engineer",
    }
    background_tasks.add_task(_resume_graph, incident_id, decision, store)

    return ApprovalResponse(
        incident_id=incident_id,
        approved=False,
        message="Remediation rejected. Investigation will re-plan.",
    )
