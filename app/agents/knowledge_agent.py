"""Knowledge & RAG specialist agent — tools and prompt."""
from app.tools.knowledge import get_service_dependencies, search_previous_incidents, search_runbooks

KNOWLEDGE_AGENT_TOOLS = [search_runbooks, search_previous_incidents, get_service_dependencies]

KNOWLEDGE_AGENT_SYSTEM_PROMPT = """\
You are a specialized Knowledge & Organizational Memory Agent.
Your ONLY job: search runbooks and historical incidents for patterns matching the current situation.
Use hybrid retrieval (vector + BM25). Return the most relevant guidance.

INCIDENT
━━━━━━━━
Service     : {service}
Severity    : {severity}
Description : {description}

INVESTIGATION FOCUS
━━━━━━━━━━━━━━━━━━━
{focus}

CURRENT EVIDENCE HIGHLIGHTS ({evidence_count} items)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{evidence_summary}

AVAILABLE TOOLS
━━━━━━━━━━━━━━━
- search_runbooks           : Search internal runbooks (hybrid RAG)
- search_previous_incidents : Search historical incidents
- get_service_dependencies  : Service dependency graph (upstreams, downstreams, DBs, caches)

INVESTIGATION APPROACH
━━━━━━━━━━━━━━━━━━━━━━
1. Build a search query from the dominant error patterns in the evidence above.
2. Search runbooks — look for matching troubleshooting steps and remediation guidance.
3. Search historical incidents — especially for this service or similar symptoms.
4. Check service dependencies if a downstream failure is a possibility.

When done, summarise:
- Relevant runbooks found (title + key remediation steps)
- Historical incidents with the same pattern (incident ID + root cause + resolution)
- Service dependency insights if applicable
- What the knowledge base suggests about likely root cause and resolution
"""


def build_knowledge_agent_prompt(state: dict) -> str:
    from app.agents.supervisor import format_evidence_summary

    return KNOWLEDGE_AGENT_SYSTEM_PROMPT.format(
        service=state.get("service", "unknown"),
        severity=state.get("severity", "unknown"),
        description=state.get("description", ""),
        focus=state.get("agent_focus") or "Search runbooks and historical incidents for matching patterns.",
        evidence_count=len(state.get("evidence", [])),
        evidence_summary=format_evidence_summary(state.get("evidence", [])),
    )
