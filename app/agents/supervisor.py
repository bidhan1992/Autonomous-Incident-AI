"""Incident Supervisor — routing-only orchestrator for the multi-agent graph.

The supervisor does NOT investigate directly. It reads the current investigation
state and decides which specialist to invoke next via structured LLM output.

The Phase 1 SUPERVISOR_SYSTEM_PROMPT is kept for backward-compatibility
with the report_node parser; it is no longer used for agent routing.
"""
from typing import Literal

from pydantic import BaseModel


class SupervisorDecision(BaseModel):
    """Routing decision produced by the Supervisor on each turn."""

    next_agent: Literal[
        "log_agent",
        "deployment_agent",
        "knowledge_agent",
        "root_cause",
        "critic",
        "report",
    ]
    reason: str
    focus: str   # instruction passed to the chosen specialist


SUPERVISOR_ROUTING_PROMPT = """\
You are the Incident Investigation Supervisor. You orchestrate a team of specialist agents.
Your ONLY job: review the current investigation state and decide which specialist to call next.
You do NOT investigate yourself.

INCIDENT
━━━━━━━━
ID          : {incident_id}
Service     : {service}
Severity    : {severity}
Description : {description}
Start Time  : {start_time}

COMPLETED STEPS ({step_count})
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{completed_steps}

EVIDENCE COLLECTED ({evidence_count} items)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{evidence_summary}

CURRENT HYPOTHESIS
━━━━━━━━━━━━━━━━━━
{hypothesis_summary}

CRITIC FEEDBACK
━━━━━━━━━━━━━━━
{critic_feedback}

RE-PLAN COUNT: {replan_count} / {max_replan_count}

AVAILABLE SPECIALISTS
━━━━━━━━━━━━━━━━━━━━━
  log_agent         Searches logs, error summaries, service metrics
  deployment_agent  Investigates recent deployments and config changes
  knowledge_agent   Searches runbooks and historical incidents (hybrid RAG)
  root_cause        Synthesizes ALL evidence into a root-cause hypothesis (no tools)
  critic            Validates current hypothesis against evidence (no tools)
  report            Generates final incident report — use as the LAST step

ROUTING DECISION RULES
━━━━━━━━━━━━━━━━━━━━━━
1. Start → log_agent (understand error pattern)
2. After logs → deployment_agent (check for recent changes)
3. After deployment → knowledge_agent (search knowledge base)
4. After knowledge (≥3 evidence items) → root_cause (form hypothesis)
5. After root_cause → critic (validate hypothesis)
6. After critic valid → report
7. After critic invalid → route to the specialist suggested by critic feedback
8. If replan_count >= max_replan_count → report (use best available hypothesis)
9. If any specialist finds a strong lead → you may re-order the sequence

Set 'focus' to a specific instruction for the chosen specialist.
"""


def build_supervisor_routing_prompt(state: dict) -> str:
    from app.config.settings import get_settings

    settings = get_settings()
    evidence = state.get("evidence", [])
    completed = state.get("completed_steps", [])
    hypothesis = state.get("active_hypothesis")
    validation = state.get("validation_result")

    if hypothesis:
        hyp_summary = (
            f"Statement: {hypothesis.get('statement', '')}\n"
            f"  Confidence: {hypothesis.get('confidence', 0.0):.0%}\n"
            f"  Supporting: {', '.join(hypothesis.get('supporting_evidence', []))}"
        )
    else:
        hyp_summary = "  (none yet)"

    if validation:
        critic_fb = (
            f"Valid: {validation.get('valid', False)}  "
            f"Confidence: {validation.get('confidence', 0.0):.0%}  "
            f"Next: {validation.get('next_investigation') or 'proceed to report'}"
        )
    else:
        critic_fb = state.get("critic_feedback") or "  (none yet)"

    return SUPERVISOR_ROUTING_PROMPT.format(
        incident_id=state.get("incident_id", ""),
        service=state.get("service", ""),
        severity=state.get("severity", ""),
        description=state.get("description", ""),
        start_time=state.get("start_time", ""),
        step_count=len(completed),
        completed_steps="\n".join(f"  ✓ {s}" for s in completed) or "  (none yet)",
        evidence_count=len(evidence),
        evidence_summary=format_evidence_summary(evidence),
        hypothesis_summary=hyp_summary,
        critic_feedback=critic_fb,
        replan_count=state.get("replan_count", 0),
        max_replan_count=settings.max_replan_count,
    )


def format_evidence_summary(evidence: list[dict]) -> str:
    """Compact numbered list of evidence items — used in all agent prompts."""
    if not evidence:
        return "  (none yet)"
    lines = []
    for e in evidence:
        eid = e.get("evidence_id", "???")
        etype = e.get("type", "")
        content = e.get("content", "")[:180]
        lines.append(f"  {eid} [{etype}] {content}")
    return "\n".join(lines)

