from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class EvidenceType(str, Enum):
    LOG = "log"
    METRIC = "metric"
    DEPLOYMENT = "deployment"
    COMMIT = "commit"
    CODE = "code"
    RUNBOOK = "runbook"
    HISTORICAL_INCIDENT = "historical_incident"
    SERVICE_DEPENDENCY = "service_dependency"


class Evidence(BaseModel):
    """A single piece of structured evidence collected during an investigation."""

    evidence_id: str                          # E001, E002, …
    source: str                               # "logs", "github", "qdrant", …
    type: EvidenceType
    timestamp: datetime
    service: str
    content: str                              # human-readable summary of the finding
    tool_name: str                            # tool that produced this evidence
    relevance: float = Field(ge=0.0, le=1.0, default=1.0)
    raw: Optional[Any] = None                 # raw tool output (not sent to LLM)
    metadata: dict[str, Any] = Field(default_factory=dict)
