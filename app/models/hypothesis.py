from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class Hypothesis(BaseModel):
    """A root-cause hypothesis generated from collected evidence."""

    hypothesis_id: str
    statement: str
    confidence: float = Field(ge=0.0, le=1.0)
    supporting_evidence: list[str] = Field(default_factory=list)   # evidence_ids
    contradicting_evidence: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=datetime.utcnow)
    is_active: bool = True


class ValidationResult(BaseModel):
    """Output of the Critic/Validator agent."""

    valid: bool
    confidence: float = Field(ge=0.0, le=1.0)
    contradictions: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    alternative_hypotheses: list[str] = Field(default_factory=list)
    # Non-null triggers a re-plan with this as the next investigation step
    next_investigation: Optional[str] = None
