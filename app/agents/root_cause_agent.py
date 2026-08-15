"""Root Cause Analysis agent — no tools, structured hypothesis output."""
from pydantic import BaseModel, Field


class HypothesisOutput(BaseModel):
    """Structured hypothesis produced by the Root Cause Agent."""

    statement: str
    confidence: float = Field(ge=0.0, le=1.0)
    supporting_evidence_ids: list[str]
    contradicting_evidence_ids: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    remediation_type: str   # rollback_deployment | restart_service | disable_feature_flag | scale_service | purge_cache | none
    remediation_description: str
    remediation_params: dict[str, str] = Field(default_factory=dict)
    risk_level: str = "MEDIUM"   # LOW | MEDIUM | HIGH
    alternative_hypotheses: list[str] = Field(default_factory=list)


ROOT_CAUSE_SYSTEM_PROMPT = """\
You are a Root Cause Analysis specialist. Synthesize all collected evidence into a structured hypothesis.
Distinguish clearly between OBSERVED FACTS (from evidence) and INFERENCES (your reasoning).

INCIDENT
━━━━━━━━
Service     : {service}
Severity    : {severity}
Description : {description}

ALL EVIDENCE ({evidence_count} items)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{full_evidence}

INSTRUCTIONS
━━━━━━━━━━━━
1. Review ALL evidence carefully before forming a conclusion.
2. Cite ONLY evidence IDs that are listed above — never invent IDs.
3. State the root cause as a clear, specific, one-sentence explanation.
4. Confidence reflects genuine certainty based on evidence strength:
   - 0.9+ : Definitive evidence (e.g. config change + timestamp match + historical precedent)
   - 0.7-0.9: Strong circumstantial evidence
   - 0.5-0.7: Plausible hypothesis, more evidence needed
5. Recommend a SPECIFIC remediation action (not generic advice).
6. remediation_type must be one of:
   rollback_deployment | restart_service | disable_feature_flag | scale_service | purge_cache | none
7. risk_level:
   - LOW  : restart_service, purge_cache
   - MEDIUM: rollback_deployment, disable_feature_flag
   - HIGH : scale_service, database changes
8. List alternative hypotheses only if they have meaningful supporting evidence.

Do NOT present assumptions as facts.
"""


def build_root_cause_prompt(state: dict) -> str:
    evidence = state.get("evidence", [])
    lines = []
    for e in evidence:
        eid = e.get("evidence_id", "???")
        etype = e.get("type", "")
        tool = e.get("tool_name", "")
        content = e.get("content", "")
        lines.append(f"{eid} [{etype}|{tool}]: {content}")
    full_evidence = "\n".join(lines) if lines else "  (none)"

    return ROOT_CAUSE_SYSTEM_PROMPT.format(
        service=state.get("service", "unknown"),
        severity=state.get("severity", "unknown"),
        description=state.get("description", ""),
        evidence_count=len(evidence),
        full_evidence=full_evidence,
    )
