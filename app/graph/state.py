"""LangGraph shared state for the incident investigation graph."""
import operator
from typing import Annotated, Optional

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from typing_extensions import TypedDict


class IncidentState(TypedDict):
    # ── LangGraph message accumulator ────────────────────────────────────────
    messages: Annotated[list[AnyMessage], add_messages]

    # ── Incident identity ─────────────────────────────────────────────────────
    incident_id: str
    service: str
    severity: str
    description: str
    start_time: str          # ISO8601; the moment symptoms began
    detected_at: str         # ISO8601; when the alert was raised
    status: str              # IncidentStatus value

    # ── Investigation plan ────────────────────────────────────────────────────
    investigation_plan: list[str]
    completed_steps: list[str]
    current_step: Optional[str]
    replan_count: int

    # ── Multi-agent routing (Phase 3) ─────────────────────────────────────────
    next_agent: Optional[str]       # supervisor's routing decision
    current_agent: Optional[str]    # which specialist is currently running
    agent_focus: Optional[str]      # supervisor's instruction to the specialist
    critic_feedback: Optional[str]  # next_investigation from the critic

    # ── Evidence — append-only via operator.add reducer ───────────────────────
    # Each item is a serialised Evidence dict (not the Pydantic object) so
    # LangGraph can checkpoint it without custom serialisers.
    evidence: Annotated[list[dict], operator.add]

    # ── Reasoning ─────────────────────────────────────────────────────────────
    hypotheses: list[dict]
    active_hypothesis: Optional[dict]
    confidence: float

    # ── Remediation ───────────────────────────────────────────────────────────
    recommended_action: Optional[dict]
    risk_level: Optional[str]
    human_approval: Optional[bool]
    approval_requested_at: Optional[str]

    # ── Execution ─────────────────────────────────────────────────────────────
    remediation_result: Optional[dict]
    verification_result: Optional[dict]

    # ── Observability — append-only ───────────────────────────────────────────
    tool_calls_log: Annotated[list[dict], operator.add]

    # ── Output ────────────────────────────────────────────────────────────────
    final_report: Optional[str]
    resolved_at: Optional[str]
