"""Unit tests for Pydantic models — schema validation, field constraints."""
import pytest
from pydantic import ValidationError

from app.models.action import Action, ActionType, RiskLevel
from app.models.evidence import Evidence, EvidenceType
from app.models.hypothesis import Hypothesis
from app.models.incident import IncidentCreate, IncidentStatus


class TestEvidenceModel:
    def test_valid_evidence(self):
        e = Evidence(
            evidence_id="E001",
            source="logs",
            type=EvidenceType.LOG,
            timestamp="2026-08-14T10:31:02Z",
            service="course-catalog",
            content="HikariPool connection timeout",
            tool_name="search_logs",
        )
        assert e.evidence_id == "E001"
        assert e.relevance == 1.0

    def test_relevance_clamped_to_range(self):
        with pytest.raises(ValidationError):
            Evidence(
                evidence_id="E001",
                source="logs",
                type=EvidenceType.LOG,
                timestamp="2026-08-14T10:31:02Z",
                service="course-catalog",
                content="test",
                tool_name="search_logs",
                relevance=1.5,   # out of range
            )

    def test_evidence_type_enum_values(self):
        assert EvidenceType.LOG.value == "log"
        assert EvidenceType.HISTORICAL_INCIDENT.value == "historical_incident"


class TestHypothesisModel:
    def test_valid_hypothesis(self):
        h = Hypothesis(
            hypothesis_id="H001",
            statement="Connection pool exhausted due to deployment",
            confidence=0.91,
            supporting_evidence=["E001", "E002"],
        )
        assert h.is_active is True
        assert len(h.contradicting_evidence) == 0

    def test_confidence_out_of_range_raises(self):
        with pytest.raises(ValidationError):
            Hypothesis(
                hypothesis_id="H001",
                statement="test",
                confidence=1.5,
            )


class TestActionModel:
    def test_valid_action(self):
        a = Action(
            action_type=ActionType.ROLLBACK_DEPLOYMENT,
            parameters={"deployment_id": "DEP-5482"},
            justification="Deployment reduced pool size causing exhaustion",
            risk_level=RiskLevel.MEDIUM,
        )
        assert a.action_type == ActionType.ROLLBACK_DEPLOYMENT
        assert a.risk_level == RiskLevel.MEDIUM

    def test_risk_level_values(self):
        assert RiskLevel.LOW.value == "LOW"
        assert RiskLevel.MEDIUM.value == "MEDIUM"
        assert RiskLevel.HIGH.value == "HIGH"


class TestIncidentCreate:
    def test_valid_create(self):
        req = IncidentCreate(
            service="course-catalog",
            severity="P1",
            description="Course Catalog is returning 18% HTTP 5xx errors",
        )
        assert req.severity == "P1"
        assert req.start_time is None

    def test_invalid_severity_raises(self):
        with pytest.raises(ValidationError):
            IncidentCreate(
                service="course-catalog",
                severity="P5",   # invalid
                description="test incident description here",
            )

    def test_description_too_short_raises(self):
        with pytest.raises(ValidationError):
            IncidentCreate(
                service="course-catalog",
                severity="P1",
                description="short",   # < 10 chars
            )
