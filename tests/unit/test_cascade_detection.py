"""Unit tests for cascade detection and service name normalisation."""
import json

import pytest

from app.api.routes.webhooks import _find_cascade_parent, _normalise_service
from app.models.incident import IncidentStatus


def _active_incident(service: str, incident_id: str = "INC-001") -> dict:
    return {
        "incident_id": incident_id,
        "service": service,
        "status": IncidentStatus.INVESTIGATING.value,
    }


def _resolved_incident(service: str) -> dict:
    return {
        "incident_id": "INC-DONE",
        "service": service,
        "status": IncidentStatus.RESOLVED.value,
    }


# ── Service name normalisation ────────────────────────────────────────────────

class TestNormaliseService:
    def test_returns_same_name_when_no_alias(self, monkeypatch):
        monkeypatch.setenv("SERVICE_NAME_ALIASES", "{}")
        from app.config.settings import get_settings
        get_settings.cache_clear()
        assert _normalise_service("course-catalog") == "course-catalog"

    def test_applies_alias_when_configured(self, monkeypatch):
        monkeypatch.setenv(
            "SERVICE_NAME_ALIASES",
            '{"course-catalog-api": "course-catalog", "Course Catalog": "course-catalog"}'
        )
        from app.config.settings import get_settings
        get_settings.cache_clear()
        assert _normalise_service("course-catalog-api") == "course-catalog"
        assert _normalise_service("Course Catalog") == "course-catalog"

    def test_unknown_alias_returns_original(self, monkeypatch):
        monkeypatch.setenv("SERVICE_NAME_ALIASES", '{"other": "something"}')
        from app.config.settings import get_settings
        get_settings.cache_clear()
        assert _normalise_service("unknown-service") == "unknown-service"


# ── Cascade detection ─────────────────────────────────────────────────────────

class TestFindCascadeParent:
    def test_returns_none_for_service_with_no_upstream(self):
        """course-catalog has no upstream — its failures are never cascades."""
        # course-catalog has upstream_dependencies = ["postgres-primary", "redis-cache", "elasticsearch"]
        # None of those are services in our incident store
        result = _find_cascade_parent("course-catalog", [])
        assert result is None

    def test_returns_parent_when_upstream_is_being_investigated(self):
        """enrollment → upstream: course-catalog. If course-catalog is in INC-001, enrollment is a cascade."""
        active = [_active_incident("course-catalog", "INC-001")]
        result = _find_cascade_parent("enrollment", active)
        assert result == "INC-001"

    def test_no_cascade_when_upstream_resolved(self):
        """Resolved upstream does not block new investigation for downstream."""
        incidents = [_resolved_incident("course-catalog")]
        result = _find_cascade_parent("enrollment", incidents)
        assert result is None

    def test_no_cascade_when_no_active_incidents(self):
        result = _find_cascade_parent("enrollment", [])
        assert result is None

    def test_no_cascade_for_unrelated_active_service(self):
        """authentication being investigated should not affect enrollment."""
        active = [_active_incident("authentication", "INC-002")]
        result = _find_cascade_parent("enrollment", active)
        assert result is None

    def test_returns_none_for_unknown_service_file(self):
        """Service without a definition file — no topology info available."""
        result = _find_cascade_parent("nonexistent-service", [_active_incident("anything")])
        assert result is None

    def test_notification_cascade_from_enrollment(self):
        """notification → downstream of enrollment. enrollment alert shouldn't cascade notification."""
        # notification's upstream deps: postgres-notifications, ses-aws, twilio — not enrollment
        active = [_active_incident("enrollment", "INC-003")]
        result = _find_cascade_parent("notification", active)
        assert result is None

    def test_enrollment_cascade_from_notification_upstream(self):
        """enrollment uses notification as upstream. notification failing = cascade for enrollment."""
        active = [_active_incident("notification", "INC-004")]
        result = _find_cascade_parent("enrollment", active)
        assert result == "INC-004"
