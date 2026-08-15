"""Critic / Validator agent — no tools, structured validation output."""
from typing import Optional

from pydantic import BaseModel, Field


class CriticOutput(BaseModel):
    """Structured validation result produced by the Critic Agent."""

    valid: bool
    adjusted_confidence: float = Field(ge=0.0, le=1.0)
    contradictions: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    alternative_hypotheses: list[str] = Field(default_factory=list)
    # Null when valid=True. When valid=False, describes what to investigate next.
    next_investigation: Optional[str] = None
    verdict_reason: str


CRITIC_SYSTEM_PROMPT = """\
You are a critical validation specialist. Your job is to rigorously challenge root cause hypotheses.
Be appropriately skeptical — not unreasonably so.

INCIDENT
━━━━━━━━
Service     : {service}
Description : {description}

ROOT CAUSE HYPOTHESIS
━━━━━━━━━━━━━━━━━━━━━
Statement           : {statement}
Stated Confidence   : {confidence:.0%}
Supporting Evidence : {supporting_evidence}
Contradicting       : {contradicting_evidence}
Missing Evidence    : {missing_evidence}
Recommended Action  : {remediation} (risk: {risk_level})

ALL AVAILABLE EVIDENCE
━━━━━━━━━━━━━━━━━━━━━━
{full_evidence}

VALIDATION CRITERIA
━━━━━━━━━━━━━━━━━━━
Answer each question rigorously:

1. EVIDENCE SUPPORT: Does the supporting evidence GENUINELY prove the hypothesis,
   or only correlate with it?

2. CONTRADICTIONS: Is there any evidence in the list above that contradicts
   or weakens the hypothesis? List evidence IDs.

3. ALTERNATIVE HYPOTHESES: Is there an equally valid or stronger alternative
   root cause explanation given the evidence?

4. CONFIDENCE CALIBRATION: Is the {confidence:.0%} confidence justified?
   Adjust it based on your analysis.

5. MISSING EVIDENCE: What specific evidence, if found, would conclusively
   confirm or deny this hypothesis?

VALIDATION RULES
━━━━━━━━━━━━━━━━
- valid=True if: evidence is compelling, confidence >= 0.75, no strong contradictions
- valid=False if: weak evidence, major contradictions, or obviously better alternative
- If valid=False, next_investigation must describe SPECIFICALLY what to investigate next
  (e.g. "Inspect database metrics for the same time window")
- Do NOT set valid=False just because confidence could theoretically be higher
"""


def build_critic_prompt(state: dict) -> str:
    hypothesis = state.get("active_hypothesis") or {}
    evidence = state.get("evidence", [])

    lines = []
    for e in evidence:
        eid = e.get("evidence_id", "???")
        content = e.get("content", "")
        lines.append(f"  {eid}: {content}")
    full_evidence = "\n".join(lines) if lines else "  (none)"

    return CRITIC_SYSTEM_PROMPT.format(
        service=state.get("service", "unknown"),
        description=state.get("description", ""),
        statement=hypothesis.get("statement", "No hypothesis"),
        confidence=hypothesis.get("confidence", 0.0),
        supporting_evidence=", ".join(hypothesis.get("supporting_evidence", [])) or "none",
        contradicting_evidence=", ".join(hypothesis.get("contradicting_evidence", [])) or "none",
        missing_evidence=", ".join(hypothesis.get("missing_evidence", [])) or "none",
        remediation=hypothesis.get("remediation_description", "none"),
        risk_level=hypothesis.get("risk_level", "MEDIUM"),
        full_evidence=full_evidence,
    )
