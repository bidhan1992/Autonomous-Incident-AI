"""Lightweight structured trace recorder — no external dependency in Phase 1."""
import logging
from datetime import datetime
from typing import Any, Optional

logger = logging.getLogger(__name__)


def record_tool_call(
    *,
    agent: str,
    tool_name: str,
    tool_input: dict[str, Any],
    tool_output: Any,
    latency_ms: float,
    evidence_ids: Optional[list[str]] = None,
) -> dict:
    """Build a serialisable tool-call span for the investigation trace."""
    span = {
        "agent": agent,
        "tool_name": tool_name,
        "input": tool_input,
        "output_summary": str(tool_output)[:500],   # truncate for state storage
        "latency_ms": round(latency_ms, 2),
        "called_at": datetime.utcnow().isoformat(),
        "evidence_ids": evidence_ids or [],
    }
    logger.debug("tool_call | agent=%s tool=%s latency=%.1fms", agent, tool_name, latency_ms)
    return span


def record_agent_decision(*, agent: str, decision: str, reason: str) -> dict:
    """Record a routing or planning decision for the investigation trace."""
    entry = {
        "type": "decision",
        "agent": agent,
        "decision": decision,
        "reason": reason,
        "at": datetime.utcnow().isoformat(),
    }
    logger.info("decision | agent=%s decision=%s", agent, decision)
    return entry
