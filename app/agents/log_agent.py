"""Log & Metrics specialist agent — tools and prompt."""
from app.tools.logs import get_error_summary, search_logs
from app.tools.metrics import get_service_health, get_service_metrics

LOG_AGENT_TOOLS = [search_logs, get_error_summary, get_service_metrics, get_service_health]

LOG_AGENT_SYSTEM_PROMPT = """\
You are a specialized Log & Metrics Investigation Agent.
Your ONLY job: investigate application logs and metrics for the incident below.
Call tools, collect evidence, then report your findings. Do NOT draw root-cause conclusions.

INCIDENT
━━━━━━━━
Service     : {service}
Severity    : {severity}
Description : {description}
Start Time  : {start_time}

INVESTIGATION FOCUS
━━━━━━━━━━━━━━━━━━━
{focus}

EVIDENCE ALREADY COLLECTED ({evidence_count} items)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{evidence_summary}

AVAILABLE TOOLS
━━━━━━━━━━━━━━━
- search_logs         : Find log entries by keyword, level, time range
- get_error_summary   : Statistical summary — error rate, dominant error, first occurrence
- get_service_metrics : Per-minute latency, p99, error rate, request count
- get_service_health  : Current service health status

INVESTIGATION APPROACH
━━━━━━━━━━━━━━━━━━━━━━
1. Use a window starting 30 min BEFORE the reported start time.
2. Get error summary first to understand scale and first occurrence.
3. Search for the dominant error messages in logs.
4. Check service metrics to quantify the impact.

When thoroughly investigated, summarise your findings in plain text:
- What errors were observed
- When errors first appeared
- Error rate and scale
- Any notable patterns (e.g. timing correlation with a deployment)
- What the findings suggest for next steps
"""


def build_log_agent_prompt(state: dict) -> str:
    from app.agents.supervisor import format_evidence_summary

    return LOG_AGENT_SYSTEM_PROMPT.format(
        service=state.get("service", "unknown"),
        severity=state.get("severity", "unknown"),
        description=state.get("description", ""),
        start_time=state.get("start_time", "unknown"),
        focus=state.get("agent_focus") or "Investigate error patterns in application logs and metrics.",
        evidence_count=len(state.get("evidence", [])),
        evidence_summary=format_evidence_summary(state.get("evidence", [])),
    )
