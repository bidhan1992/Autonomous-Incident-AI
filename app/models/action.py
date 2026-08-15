from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class RiskLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class ActionType(str, Enum):
    ROLLBACK_DEPLOYMENT = "rollback_deployment"
    RESTART_SERVICE = "restart_service"
    DISABLE_FEATURE_FLAG = "disable_feature_flag"
    SCALE_SERVICE = "scale_service"
    PURGE_CACHE = "purge_cache"


class Action(BaseModel):
    """A proposed remediation action — chosen by the LLM, executed by a deterministic tool."""

    action_type: ActionType
    parameters: dict[str, str]
    justification: str
    risk_level: RiskLevel


class RemediationResult(BaseModel):
    """Outcome of executing (or simulating) a remediation action."""

    action: Action
    success: bool
    executed_at: datetime = Field(default_factory=datetime.utcnow)
    output: str
    simulated: bool = True   # always True in Phase 1


class VerificationResult(BaseModel):
    """Service health comparison before and after remediation."""

    service: str
    checked_at: datetime = Field(default_factory=datetime.utcnow)
    error_rate_before: float
    error_rate_after: float
    latency_before_ms: float
    latency_after_ms: float
    health_status: str
    resolved: bool
