from datetime import datetime
from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field


class IncidentStatus(str, Enum):
    INTAKE = "INTAKE"
    PLANNING = "PLANNING"
    INVESTIGATING = "INVESTIGATING"
    HYPOTHESIS = "HYPOTHESIS"
    VALIDATING = "VALIDATING"
    REPLANNING = "REPLANNING"
    REMEDIATION = "REMEDIATION"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    EXECUTING = "EXECUTING"
    VERIFYING = "VERIFYING"
    RESOLVED = "RESOLVED"
    FAILED = "FAILED"


class IncidentCreate(BaseModel):
    """Request body for creating a new incident."""

    service: str = Field(..., min_length=1, max_length=100)
    severity: Literal["P1", "P2", "P3", "P4"]
    description: str = Field(..., min_length=10, max_length=2000)
    start_time: Optional[datetime] = None


class IncidentResponse(BaseModel):
    """Public-facing incident representation returned by the API."""

    incident_id: str
    service: str
    severity: str
    description: str
    status: IncidentStatus
    created_at: datetime
    resolved_at: Optional[datetime] = None
    final_report: Optional[str] = None
    confidence: Optional[float] = None
