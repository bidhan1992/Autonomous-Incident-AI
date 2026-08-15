"""LangGraph node functions — Phase 3+ multi-agent architecture.

Graph topology:
    START → supervisor
    supervisor → log_agent | deployment_agent | knowledge_agent | root_cause | critic | approval_gate | report
    log_agent / deployment_agent / knowledge_agent ← shared agent_tools (tool-call loop)
    root_cause   → supervisor
    critic       → supervisor
    approval_gate (interrupt — waits for human) → execution | supervisor (if rejected)
    execution    → verification → report (resolved) or supervisor (still failing)
    report       → END
"""
import json
import logging
import time
from datetime import datetime
from typing import Any

logger = logging.getLogger(__name__)

from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from langgraph.types import interrupt

from app.agents.critic_agent import CriticOutput, build_critic_prompt
from app.agents.deployment_agent import DEPLOYMENT_AGENT_TOOLS, build_deployment_agent_prompt
from app.agents.knowledge_agent import KNOWLEDGE_AGENT_TOOLS, build_knowledge_agent_prompt
from app.agents.log_agent import LOG_AGENT_TOOLS, build_log_agent_prompt
from app.agents.root_cause_agent import HypothesisOutput, build_root_cause_prompt
from app.agents.supervisor import SupervisorDecision, build_supervisor_routing_prompt
from app.config.llm import get_llm
from app.config.settings import get_settings
from app.graph.state import IncidentState
from app.models.evidence import EvidenceType
from app.models.incident import IncidentStatus
from app.observability.tracing import record_tool_call
from app.tools import TOOL_REGISTRY


# ── Evidence helpers (shared across all specialist nodes) ──────────────────────

_TOOL_EVIDENCE_TYPE: dict[str, EvidenceType] = {
    "search_logs": EvidenceType.LOG,
    "get_error_summary": EvidenceType.METRIC,
    "get_recent_deployments": EvidenceType.DEPLOYMENT,
    "get_deployment": EvidenceType.DEPLOYMENT,
    "search_runbooks": EvidenceType.RUNBOOK,
    "search_previous_incidents": EvidenceType.HISTORICAL_INCIDENT,
    "get_service_dependencies": EvidenceType.SERVICE_DEPENDENCY,
    "get_service_metrics": EvidenceType.METRIC,
    "get_service_health": EvidenceType.METRIC,
    "simulate_rollback_deployment": EvidenceType.DEPLOYMENT,
    "simulate_restart_service": EvidenceType.DEPLOYMENT,
    "simulate_disable_feature_flag": EvidenceType.DEPLOYMENT,
}


def _summarise_tool_output(tool_name: str, raw: Any, tool_input: dict) -> str:
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except (json.JSONDecodeError, TypeError):
        return str(raw)[:300]

    if tool_name == "search_logs":
        count = len(data) if isinstance(data, list) else 0
        sample = data[0]["message"] if count else "no entries"
        return f"{count} log entries. First: {sample}"
    if tool_name == "get_error_summary":
        if isinstance(data, dict):
            return (
                f"Error rate: {data.get('error_rate_pct', '?')}% "
                f"({data.get('total_errors', '?')} errors). "
                f"Dominant: {data.get('dominant_error', 'unknown')[:100]}. "
                f"First seen: {data.get('first_error_at', 'unknown')}"
            )
    if tool_name == "get_recent_deployments":
        if isinstance(data, list):
            if not data:
                return "No deployments found in window"
            summaries = [
                f"{d['deployment_id']} at {d['deployed_at']} by {d.get('deployed_by','?')}"
                for d in data[:3]
            ]
            return f"{len(data)} deployment(s): " + "; ".join(summaries)
    if tool_name == "get_deployment":
        if isinstance(data, dict) and "deployment_id" in data:
            return (
                f"Deployment {data['deployment_id']}: {data.get('changes_summary','?')}. "
                f"Files changed: {data.get('changed_files', [])}"
            )
    if tool_name == "search_runbooks":
        if isinstance(data, list) and data:
            return (
                f"Found {len(data)} runbook(s). "
                f"Top: '{data[0].get('title','?')}' (score={data[0].get('relevance_score',0):.2f})"
            )
        return "No matching runbooks found"
    if tool_name == "search_previous_incidents":
        if isinstance(data, list) and data:
            top = data[0]
            return (
                f"Found {len(data)} historical incident(s). "
                f"Top: {top.get('incident_id','?')} — {top.get('root_cause','?')[:100]}"
            )
        return "No matching historical incidents"
    if tool_name in ("get_service_metrics", "get_service_health"):
        if isinstance(data, dict):
            return (
                f"Status: {data.get('status', data.get('error_rate_pct','?'))} "
                f"err={data.get('error_rate_pct','?')}% "
                f"p99={data.get('p99_latency_ms','?')}ms"
            )
    if tool_name in (
        "simulate_rollback_deployment", "simulate_restart_service", "simulate_disable_feature_flag"
    ):
        if isinstance(data, dict):
            return data.get("message", str(data)[:200])
    return str(raw)[:300]


def _build_evidence(
    tool_name: str,
    tool_input: dict,
    raw_output: str,
    service: str,
    existing_count: int,
) -> dict:
    evidence_id = f"E{existing_count + 1:03d}"
    return {
        "evidence_id": evidence_id,
        "source": tool_name,
        "type": _TOOL_EVIDENCE_TYPE.get(tool_name, EvidenceType.LOG).value,
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "service": tool_input.get("service", service),
        "content": _summarise_tool_output(tool_name, raw_output, tool_input),
        "tool_name": tool_name,
        "relevance": 1.0,
        "metadata": {"tool_input": tool_input},
    }


def _get_tool_loop_context(state: IncidentState) -> list:
    """Return recent messages for tool-loop continuation.

    Returns the last 8 messages when the last message is a ToolMessage (we are
    continuing a specialist's tool loop). Returns [] on a fresh specialist start.
    """
    messages = list(state.get("messages", []))
    if not messages:
        return []
    # If last message is an AIMessage, this specialist is starting fresh
    last = messages[-1]
    if isinstance(last, AIMessage):
        return []
    # Otherwise include recent history for tool loop context
    return messages[-8:]


# ── Supervisor node (routing only) ─────────────────────────────────────────────

def supervisor_node(state: IncidentState) -> dict:
    """Hybrid supervisor — deterministic routing for the standard sequence,
    LLM only when the Critic rejects a hypothesis and re-planning is needed.

    Standard sequence (no LLM):
      START → log_agent → deployment_agent → knowledge_agent
            → root_cause → critic → report

    LLM used only for:
      - Critic rejected: decides which specialist to re-run and with what focus
    """
    settings = get_settings()
    completed = list(state.get("completed_steps", []))
    current = state.get("current_step")
    if current and current not in completed:
        completed.append(current)

    # ── Safety valves (always deterministic) ─────────────────────────────────
    if state.get("replan_count", 0) >= settings.max_replan_count:
        return {
            "next_agent": "report",
            "completed_steps": completed,
            "status": IncidentStatus.INVESTIGATING.value,
        }

    # ── Standard sequence — deterministic, no LLM ────────────────────────────
    completed_set = set(completed)

    if "log_investigation" not in completed_set:
        return {
            "next_agent": "log_agent",
            "agent_focus": "Search error logs and get error summary for the incident time window.",
            "current_step": "log_investigation",
            "completed_steps": completed,
            "status": IncidentStatus.INVESTIGATING.value,
        }

    if "deployment_investigation" not in completed_set:
        return {
            "next_agent": "deployment_agent",
            "agent_focus": "Check for deployments in the 60 minutes before the incident started.",
            "current_step": "deployment_investigation",
            "completed_steps": completed,
            "status": IncidentStatus.INVESTIGATING.value,
        }

    if "knowledge_investigation" not in completed_set:
        # Build a focused search query from evidence collected so far
        evidence_keywords = _extract_keywords_from_evidence(state.get("evidence", []))
        return {
            "next_agent": "knowledge_agent",
            "agent_focus": f"Search runbooks and historical incidents for: {evidence_keywords}",
            "current_step": "knowledge_investigation",
            "completed_steps": completed,
            "status": IncidentStatus.INVESTIGATING.value,
        }

    if "root_cause_analysis" not in completed_set:
        return {
            "next_agent": "root_cause",
            "agent_focus": "Synthesise all collected evidence into a root cause hypothesis.",
            "current_step": "root_cause_analysis",
            "completed_steps": completed,
            "status": IncidentStatus.INVESTIGATING.value,
        }

    # ── Confidence check after root cause ─────────────────────────────────────
    # If confidence is critically low, re-plan immediately — no point running Critic
    hypothesis = state.get("active_hypothesis") or {}
    confidence = hypothesis.get("confidence", 0.0)
    # Hard floor: below 0.5 means clearly insufficient evidence
    if confidence < 0.5 and "critic_validation" not in completed_set:
        return _llm_replan_decision(
            state, completed,
            extra_focus=f"Root cause confidence is only {confidence:.0%} — need more evidence. "
                        f"Focus on: {hypothesis.get('missing_evidence', ['additional evidence'])}",
        )

    if "critic_validation" not in completed_set:
        return {
            "next_agent": "critic",
            "agent_focus": "Validate the active hypothesis against collected evidence.",
            "current_step": "critic_validation",
            "completed_steps": completed,
            "status": IncidentStatus.INVESTIGATING.value,
        }

    # ── Critic has run — check the result ─────────────────────────────────────
    validation = state.get("validation_result") or {}
    if validation.get("valid", True):
        # Hypothesis validated — always require human approval before executing
        action = state.get("recommended_action") or {}
        if action.get("action_type", "none") not in ("none", ""):
            return {
                "next_agent": "approval_gate",
                "completed_steps": completed,
                "status": IncidentStatus.AWAITING_APPROVAL.value,
            }
        # No action needed — go straight to report
        return {
            "next_agent": "report",
            "completed_steps": completed,
            "status": IncidentStatus.INVESTIGATING.value,
        }

    # ── Critic rejected — LLM needed to decide re-plan strategy ───────────────
    return _llm_replan_decision(state, completed)


def _extract_keywords_from_evidence(evidence: list[dict]) -> str:
    """Build a search query from dominant error patterns in collected evidence."""
    keywords = []
    for e in evidence:
        content = e.get("content", "")
        # Extract key technical terms from evidence content
        for word in content.split():
            if len(word) > 6 and word.isalpha() and word.lower() not in (
                "service", "error", "found", "result", "returns", "entries"
            ):
                keywords.append(word.lower())
    # Return unique top keywords
    seen: set = set()
    unique = [k for k in keywords if not (k in seen or seen.add(k))]  # type: ignore[func-returns-value]
    return " ".join(unique[:8]) if unique else "error patterns incident"


def _llm_replan_decision(state: IncidentState, completed: list[str], extra_focus: str = "") -> dict:
    """Use LLM to decide which specialist to re-run and with what focus.

    Called in two cases:
      1. Critic rejected the hypothesis — critic feedback drives the focus
      2. Root Cause confidence < hard floor (0.5) — missing_evidence drives the focus
    """
    from app.agents.supervisor import SupervisorDecision, build_supervisor_routing_prompt
    from app.config.llm import get_llm

    llm = get_llm()
    structured_llm = llm.with_structured_output(SupervisorDecision)

    system_content = build_supervisor_routing_prompt(state)
    if extra_focus:
        system_content += f"\n\nADDITIONAL CONTEXT FOR THIS RE-PLAN:\n{extra_focus}"

    decision: SupervisorDecision = structured_llm.invoke(
        [SystemMessage(content=system_content)]
    )

    # Reset the completed step for the agent we're re-running so it runs again
    agent_to_step = {
        "log_agent": "log_investigation",
        "deployment_agent": "deployment_investigation",
        "knowledge_agent": "knowledge_investigation",
    }
    step_to_reset = agent_to_step.get(decision.next_agent)
    if step_to_reset and step_to_reset in completed:
        completed = [s for s in completed if s != step_to_reset]
    # Also reset root_cause and critic so they re-run after the specialist
    for step in ("root_cause_analysis", "critic_validation"):
        if step in completed:
            completed = [s for s in completed if s != step]

    return {
        "next_agent": decision.next_agent,
        "agent_focus": decision.focus,
        "current_step": decision.focus,
        "completed_steps": completed,
        "replan_count": state.get("replan_count", 0) + 1,
        "status": IncidentStatus.REPLANNING.value,
    }



# ── Shared tool executor node ──────────────────────────────────────────────────

def agent_tool_node(state: IncidentState) -> dict:
    """Execute tool calls from the last AI message; accumulate evidence."""
    last_message: AIMessage = state["messages"][-1]
    tool_messages: list[ToolMessage] = []
    new_evidence: list[dict] = []
    new_tool_calls_log: list[dict] = []
    existing_count = len(state.get("evidence", []))

    for tool_call in last_message.tool_calls:
        tool_name: str = tool_call["name"]
        tool_args: dict = tool_call["args"]
        tool_id: str = tool_call["id"]

        tool_fn = TOOL_REGISTRY.get(tool_name)
        if tool_fn is None:
            content = json.dumps({"error": f"Unknown tool: {tool_name}"})
            tool_messages.append(
                ToolMessage(content=content, tool_call_id=tool_id, name=tool_name)
            )
            continue

        t0 = time.monotonic()
        try:
            raw_output: str = tool_fn.invoke(tool_args)
        except Exception as exc:  # noqa: BLE001
            raw_output = json.dumps({"error": str(exc)})
        latency_ms = (time.monotonic() - t0) * 1000

        tool_messages.append(
            ToolMessage(content=raw_output, tool_call_id=tool_id, name=tool_name)
        )
        evidence = _build_evidence(
            tool_name, tool_args, raw_output, state["service"],
            existing_count + len(new_evidence),
        )
        new_evidence.append(evidence)

        span = record_tool_call(
            agent=state.get("current_agent", "unknown"),
            tool_name=tool_name,
            tool_input=tool_args,
            tool_output=raw_output[:300],
            latency_ms=latency_ms,
            evidence_ids=[evidence["evidence_id"]],
        )
        new_tool_calls_log.append(span)

    return {
        "messages": tool_messages,
        "evidence": new_evidence,
        "tool_calls_log": new_tool_calls_log,
    }


# ── Specialist nodes ───────────────────────────────────────────────────────────

def _run_specialist(state: IncidentState, tools: list, system_prompt: str) -> dict:
    """Generic specialist execution — build context, call LLM with tools."""
    llm = get_llm()
    llm_with_tools = llm.bind_tools(tools)
    context = _get_tool_loop_context(state)
    messages = [SystemMessage(content=system_prompt)] + context
    response: AIMessage = llm_with_tools.invoke(messages)
    return {"messages": [response]}


def log_agent_node(state: IncidentState) -> dict:
    result = _run_specialist(state, LOG_AGENT_TOOLS, build_log_agent_prompt(state))
    result["current_agent"] = "log_agent"
    # Mark step complete only when the agent is done (no pending tool calls)
    last = result["messages"][-1]
    if not getattr(last, "tool_calls", None):
        completed = list(state.get("completed_steps", []))
        if "log_investigation" not in completed:
            completed.append("log_investigation")
        result["completed_steps"] = completed
    return result


def deployment_agent_node(state: IncidentState) -> dict:
    result = _run_specialist(state, DEPLOYMENT_AGENT_TOOLS, build_deployment_agent_prompt(state))
    result["current_agent"] = "deployment_agent"
    last = result["messages"][-1]
    if not getattr(last, "tool_calls", None):
        completed = list(state.get("completed_steps", []))
        if "deployment_investigation" not in completed:
            completed.append("deployment_investigation")
        result["completed_steps"] = completed
    return result


def knowledge_agent_node(state: IncidentState) -> dict:
    result = _run_specialist(state, KNOWLEDGE_AGENT_TOOLS, build_knowledge_agent_prompt(state))
    result["current_agent"] = "knowledge_agent"
    last = result["messages"][-1]
    if not getattr(last, "tool_calls", None):
        completed = list(state.get("completed_steps", []))
        if "knowledge_investigation" not in completed:
            completed.append("knowledge_investigation")
        result["completed_steps"] = completed
    return result


# ── Root Cause node ────────────────────────────────────────────────────────────

def root_cause_node(state: IncidentState) -> dict:
    """Synthesize all evidence into a structured root-cause hypothesis."""
    llm = get_llm()
    structured_llm = llm.with_structured_output(HypothesisOutput)

    system_content = build_root_cause_prompt(state)
    output: HypothesisOutput = structured_llm.invoke([SystemMessage(content=system_content)])

    hypothesis_id = f"H{len(state.get('hypotheses', [])) + 1:03d}"
    now = datetime.utcnow().isoformat() + "Z"

    hypothesis = {
        "hypothesis_id": hypothesis_id,
        "statement": output.statement,
        "confidence": output.confidence,
        "supporting_evidence": output.supporting_evidence_ids,
        "contradicting_evidence": output.contradicting_evidence_ids,
        "missing_evidence": output.missing_evidence,
        "generated_at": now,
        "is_active": True,
        "remediation_type": output.remediation_type,
        "remediation_description": output.remediation_description,
        "remediation_params": output.remediation_params,
        "risk_level": output.risk_level,
        "alternative_hypotheses": output.alternative_hypotheses,
    }

    summary_msg = AIMessage(
        content=(
            f"Root Cause Analysis [{hypothesis_id}]: {output.statement} "
            f"(confidence: {output.confidence:.0%}, risk: {output.risk_level})"
        )
    )

    completed = list(state.get("completed_steps", []))
    if "root_cause_analysis" not in completed:
        completed.append("root_cause_analysis")

    return {
        "messages": [summary_msg],
        "hypotheses": state.get("hypotheses", []) + [hypothesis],
        "active_hypothesis": hypothesis,
        "confidence": output.confidence,
        "recommended_action": {
            "action_type": output.remediation_type,
            "parameters": output.remediation_params,
            "justification": output.remediation_description,
            "risk_level": output.risk_level,
        },
        "status": IncidentStatus.HYPOTHESIS.value,
        "current_agent": "root_cause",
        "completed_steps": completed,
    }


# ── Critic node ────────────────────────────────────────────────────────────────

def critic_node(state: IncidentState) -> dict:
    """Validate the active hypothesis; trigger re-planning if invalid."""
    llm = get_llm()
    structured_llm = llm.with_structured_output(CriticOutput)

    system_content = build_critic_prompt(state)
    output: CriticOutput = structured_llm.invoke([SystemMessage(content=system_content)])

    validation = {
        "valid": output.valid,
        "confidence": output.adjusted_confidence,
        "contradictions": output.contradictions,
        "missing_evidence": output.missing_evidence,
        "alternative_hypotheses": output.alternative_hypotheses,
        "next_investigation": output.next_investigation,
        "verdict_reason": output.verdict_reason,
    }

    verdict = "VALID ✓" if output.valid else f"INVALID ✗ — {output.next_investigation}"
    critic_msg = AIMessage(
        content=(
            f"Critic validation: {verdict}  "
            f"Confidence: {output.adjusted_confidence:.0%}  "
            f"Reason: {output.verdict_reason}"
        )
    )

    # Only increment replan_count when the critic rejects the hypothesis
    replan_delta = 0 if output.valid else 1

    completed = list(state.get("completed_steps", []))
    if "critic_validation" not in completed:
        completed.append("critic_validation")

    return {
        "messages": [critic_msg],
        "validation_result": validation,
        "confidence": output.adjusted_confidence,
        "critic_feedback": output.next_investigation,
        "replan_count": state.get("replan_count", 0) + replan_delta,
        "status": IncidentStatus.VALIDATING.value,
        "current_agent": "critic",
        "completed_steps": completed,
    }


# ── Approval gate node ────────────────────────────────────────────────────────

# Remediation types that require code changes → suggest PR instead of auto-execute
_CODE_CHANGE_ACTIONS = {"code_fix", "hotfix", "create_pr"}


def approval_gate_node(state: IncidentState) -> dict:
    """Pause the graph and wait for human approval before any remediation.

    Uses LangGraph's interrupt() — the graph is suspended here and resumes
    only when POST /incidents/{id}/approve or /reject is called.

    The human sees:
      - Root cause hypothesis
      - Recommended action + risk level
      - Evidence that supports it
      - For code fixes: a proposed PR description

    This node NEVER auto-executes. All risk levels require approval.
    """
    action = state.get("recommended_action") or {}
    action_type = action.get("action_type", "none")
    risk_level = action.get("risk_level", "MEDIUM")
    hypothesis = state.get("active_hypothesis") or {}

    # Build the approval request presented to the human
    approval_request = {
        "incident_id": state["incident_id"],
        "service": state["service"],
        "severity": state["severity"],
        "root_cause": hypothesis.get("statement", ""),
        "confidence": hypothesis.get("confidence", 0.0),
        "action_type": action_type,
        "action_parameters": action.get("parameters", {}),
        "justification": action.get("justification", ""),
        "risk_level": risk_level,
        "supporting_evidence": hypothesis.get("supporting_evidence", []),
        "requires_pr": action_type in _CODE_CHANGE_ACTIONS,
    }

    # If this is a code change, suggest a PR description
    if action_type in _CODE_CHANGE_ACTIONS:
        approval_request["pr_suggestion"] = _build_pr_suggestion(state, hypothesis, action)

    # ── INTERRUPT — graph pauses here until human approves or rejects ──────────
    # The human's decision is passed back when the graph is resumed via the API.
    human_decision: dict = interrupt(approval_request)
    # ── RESUMED — execution continues below with the human's decision ──────────

    approved = human_decision.get("approved", False)
    rejection_reason = human_decision.get("reason", "")

    if not approved:
        logger.info(
            "Remediation rejected for %s: %s", state["incident_id"], rejection_reason
        )
        return {
            "human_approval": False,
            "status": IncidentStatus.REPLANNING.value,
            "replan_count": state.get("replan_count", 0) + 1,
            "next_agent": "supervisor",
        }

    logger.info("Remediation approved for %s (risk=%s)", state["incident_id"], risk_level)
    return {
        "human_approval": True,
        "approval_requested_at": state.get("approval_requested_at"),
        "status": IncidentStatus.EXECUTING.value,
    }


def _build_pr_suggestion(state: IncidentState, hypothesis: dict, action: dict) -> dict:
    """Build a PR description for code-level fixes.

    Returns a structured PR suggestion that the engineer reviews and
    creates manually (or via an automated tool in Phase 7).
    """
    return {
        "title": f"fix({state['service']}): {hypothesis.get('statement', 'Fix incident root cause')[:80]}",
        "description": (
            f"## Context\n"
            f"Incident: {state['incident_id']} — {state['service']} ({state['severity']})\n\n"
            f"## Root Cause\n{hypothesis.get('statement', '')}\n\n"
            f"## Proposed Fix\n{action.get('justification', '')}\n\n"
            f"## Evidence\n"
            + "\n".join(f"- {eid}" for eid in hypothesis.get("supporting_evidence", []))
            + f"\n\n## Testing\n"
            f"- Verify error rate drops below 1% after deployment\n"
            f"- Run connection pool load test in staging\n"
        ),
        "branch": f"fix/{state['service']}-{state['incident_id'].lower()}",
        "labels": ["incident-fix", state["severity"].lower(), state["service"]],
        "note": "This PR was suggested by the AI investigation system. "
                "Review and modify before merging.",
    }


def route_from_approval_gate(state: IncidentState) -> str:
    """Route to execution if approved, back to supervisor if rejected."""
    if state.get("human_approval") is False:
        return "supervisor"
    return "execution"


# ── Execution node ─────────────────────────────────────────────────────────────

# Maps action_type to the corresponding simulated tool name
_ACTION_TOOL_MAP = {
    "rollback_deployment": "simulate_rollback_deployment",
    "restart_service": "simulate_restart_service",
    "disable_feature_flag": "simulate_disable_feature_flag",
}


def execution_node(state: IncidentState) -> dict:
    """Execute the approved remediation action via simulated tools.

    Only reached after human explicitly approved in approval_gate_node.
    The LLM chose the action; this node executes it deterministically.
    """
    action = state.get("recommended_action") or {}
    action_type = action.get("action_type", "none")
    parameters = action.get("parameters", {})

    tool_name = _ACTION_TOOL_MAP.get(action_type)
    if not tool_name:
        logger.warning("Unknown action_type '%s' — skipping execution", action_type)
        return {"status": IncidentStatus.EXECUTING.value}

    tool_fn = TOOL_REGISTRY.get(tool_name)
    if tool_fn is None:
        return {"status": IncidentStatus.EXECUTING.value}

    t0 = time.monotonic()
    raw_output: str = tool_fn.invoke(parameters)
    latency_ms = (time.monotonic() - t0) * 1000

    try:
        result_dict = json.loads(raw_output)
    except json.JSONDecodeError:
        result_dict = {"success": False, "output": raw_output}

    existing_count = len(state.get("evidence", []))
    evidence = _build_evidence(tool_name, parameters, raw_output, state["service"], existing_count)
    span = record_tool_call(
        agent="execution",
        tool_name=tool_name,
        tool_input=parameters,
        tool_output=raw_output[:300],
        latency_ms=latency_ms,
        evidence_ids=[evidence["evidence_id"]],
    )

    return {
        "remediation_result": {
            "action_type": action_type,
            "parameters": parameters,
            "risk_level": risk_level,
            "success": result_dict.get("success", True),
            "output": result_dict.get("message", raw_output[:300]),
            "simulated": True,
            "executed_at": datetime.utcnow().isoformat() + "Z",
        },
        "evidence": [evidence],
        "tool_calls_log": [span],
        "status": IncidentStatus.EXECUTING.value,
    }


# ── Verification node ──────────────────────────────────────────────────────────

def verification_node(state: IncidentState) -> dict:
    """Check service health after remediation and determine if the incident is resolved."""
    from app.tools.metrics import get_service_health

    health_json = get_service_health.invoke({"service": state["service"]})
    health = json.loads(health_json) if isinstance(health_json, str) else health_json

    error_rate_after = health.get("error_rate_pct", 100.0)

    # Extract the initial error rate from evidence collected at investigation start
    error_rate_before = _extract_initial_error_rate(state.get("evidence", []))

    # Resolved if: status healthy, or error rate dropped by 90%+, or absolute rate < 1%
    resolved = (
        health.get("status") == "healthy"
        or error_rate_after < 1.0
        or (error_rate_before > 0 and error_rate_after < error_rate_before * 0.1)
    )

    verification = {
        "service": state["service"],
        "checked_at": datetime.utcnow().isoformat() + "Z",
        "error_rate_before": error_rate_before,
        "error_rate_after": error_rate_after,
        "avg_latency_ms": health.get("avg_latency_ms", 0),
        "p99_latency_ms": health.get("p99_latency_ms", 0),
        "health_status": health.get("status", "unknown"),
        "resolved": resolved,
    }

    existing_count = len(state.get("evidence", []))
    evidence = _build_evidence("get_service_health", {"service": state["service"]},
                               health_json, state["service"], existing_count)
    span = record_tool_call(
        agent="verification",
        tool_name="get_service_health",
        tool_input={"service": state["service"]},
        tool_output=health_json[:300],
        latency_ms=0,
        evidence_ids=[evidence["evidence_id"]],
    )

    return {
        "verification_result": verification,
        "evidence": [evidence],
        "tool_calls_log": [span],
        "status": IncidentStatus.VERIFYING.value,
    }


def _extract_initial_error_rate(evidence: list[dict]) -> float:
    """Pull the error rate from the early metric evidence items."""
    import re
    for e in evidence:
        content = e.get("content", "")
        if "error rate" in content.lower() or "error_rate" in content.lower():
            match = re.search(r"(\d+\.?\d+)%", content)
            if match:
                return float(match.group(1))
    return 0.0


def route_from_verification(state: IncidentState) -> str:
    """Route to report if resolved, or back to supervisor for re-planning."""
    verification = state.get("verification_result") or {}
    if verification.get("resolved", False):
        return "report"
    settings = get_settings()
    if state.get("replan_count", 0) >= settings.max_replan_count:
        return "report"   # give up and report with what we have
    return "supervisor"


# ── Report node ────────────────────────────────────────────────────────────────

def report_node(state: IncidentState) -> dict:
    """Generate the final structured incident report from investigation state."""
    hypothesis = state.get("active_hypothesis") or {}
    validation = state.get("validation_result") or {}
    evidence = state.get("evidence", [])
    tool_calls = state.get("tool_calls_log", [])
    resolved_at = datetime.utcnow().isoformat() + "Z"

    confidence = hypothesis.get("confidence", 0.0)
    root_cause = hypothesis.get("statement", "Could not determine root cause.")
    remediation = hypothesis.get("remediation_description", "")
    remediation_type = hypothesis.get("remediation_type", "none")
    risk_level = hypothesis.get("risk_level", "MEDIUM")
    supporting_ids = ", ".join(hypothesis.get("supporting_evidence", [])) or "none"
    alternatives = "; ".join(hypothesis.get("alternative_hypotheses", [])) or "none"
    missing = "; ".join(hypothesis.get("missing_evidence", [])) or "none"
    remediation_params = json.dumps(hypothesis.get("remediation_params", {}))

    tool_trace = "\n".join(
        f"  {i + 1}. {tc['tool_name']}({_fmt_args(tc.get('input', {}))}) → {tc['latency_ms']:.0f}ms"
        for i, tc in enumerate(tool_calls)
    ) or "  (none)"

    evidence_lines = "\n".join(
        f"  {e['evidence_id']} [{e['type']}] {e['content'][:110]}"
        for e in evidence
    ) or "  (none)"

    critic_summary = ""
    if validation:
        critic_summary = (
            f"  Verdict    : {'VALID' if validation.get('valid') else 'INVALID'}\n"
            f"  Confidence : {validation.get('confidence', 0.0):.0%}\n"
            f"  Reason     : {validation.get('verdict_reason', '')}"
        )

    report = f"""
╔══════════════════════════════════════════════════════════════════════════════╗
║         INCIDENT INVESTIGATION REPORT — {state['incident_id']}
╚══════════════════════════════════════════════════════════════════════════════╝

INCIDENT
─────────────────────────────────────────────────────────────────────────────
  ID          : {state['incident_id']}
  Service     : {state['service']}
  Severity    : {state['severity']}
  Description : {state['description']}
  Started     : {state.get('start_time', 'unknown')}
  Resolved    : {resolved_at}

ROOT CAUSE
─────────────────────────────────────────────────────────────────────────────
  {root_cause}

CONFIDENCE
─────────────────────────────────────────────────────────────────────────────
  {confidence:.0%}

SUPPORTING EVIDENCE
─────────────────────────────────────────────────────────────────────────────
  Referenced IDs : {supporting_ids}
  Total collected: {len(evidence)}
{evidence_lines}

ALTERNATIVE HYPOTHESES
─────────────────────────────────────────────────────────────────────────────
  {alternatives}

MISSING EVIDENCE
─────────────────────────────────────────────────────────────────────────────
  {missing}

CRITIC VALIDATION
─────────────────────────────────────────────────────────────────────────────
{critic_summary or '  (not validated)'}

REMEDIATION
─────────────────────────────────────────────────────────────────────────────
  Action     : {remediation}
  Type       : {remediation_type}
  Parameters : {remediation_params}
  Risk Level : {risk_level}

INVESTIGATION TRACE  ({len(tool_calls)} tool call(s))
─────────────────────────────────────────────────────────────────────────────
{tool_trace}

STATUS
─────────────────────────────────────────────────────────────────────────────
  {'✓ RESOLVED' if confidence >= 0.6 else '✗ INVESTIGATION INCOMPLETE'}
""".strip()

    status = (
        IncidentStatus.RESOLVED.value if confidence >= 0.6 else IncidentStatus.FAILED.value
    )
    return {
        "final_report": report,
        "status": status,
        "confidence": confidence,
        "resolved_at": resolved_at,
    }


def _fmt_args(args: dict) -> str:
    return ", ".join(f"{k}={repr(v)}" for k, v in list(args.items())[:3])


# ── Routing functions ──────────────────────────────────────────────────────────

def route_from_supervisor(state: IncidentState) -> str:
    """Read next_agent set by supervisor_node; apply safety-valve overrides."""
    settings = get_settings()
    if state.get("replan_count", 0) >= settings.max_replan_count:
        return "report"
    if len(state.get("tool_calls_log", [])) >= settings.max_tool_calls:
        return "report"
    next_agent = state.get("next_agent", "log_agent")
    valid = {"log_agent", "deployment_agent", "knowledge_agent",
             "root_cause", "critic", "approval_gate", "execution", "report"}
    return next_agent if next_agent in valid else "report"


def route_from_specialist(state: IncidentState) -> str:
    """Route to tools if the specialist made tool calls, else back to supervisor."""
    if not state.get("messages"):
        return "supervisor"
    last = state["messages"][-1]
    if getattr(last, "tool_calls", None):
        return "tools"
    return "supervisor"


def route_from_tools(state: IncidentState) -> str:
    """Return to the specialist that triggered the tool call."""
    agent = state.get("current_agent", "log_agent")
    valid = {"log_agent", "deployment_agent", "knowledge_agent"}
    return agent if agent in valid else "log_agent"
