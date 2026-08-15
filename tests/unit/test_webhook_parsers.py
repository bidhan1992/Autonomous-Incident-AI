"""Unit tests for webhook payload parsers — deterministic, no HTTP calls."""
import json

import pytest

from app.api.intake.parsers import (
    parse_cloudwatch,
    parse_datadog,
    parse_newrelic,
    parse_pagerduty,
)


# ── CloudWatch ─────────────────────────────────────────────────────────────────

class TestCloudWatchParser:
    def _alarm_payload(self, state="ALARM", name="course-catalog-5xx-high"):
        return {
            "AlarmName": name,
            "NewStateValue": state,
            "NewStateReason": "Threshold crossed: 18.4% errors in last 3 min",
            "StateChangeTime": "2026-08-14T10:31:00.000+0000",
        }

    def _sns_wrapped(self, alarm: dict) -> dict:
        return {
            "Type": "Notification",
            "Message": json.dumps(alarm),
            "MessageId": "sns-msg-001",
        }

    def test_extracts_service_from_alarm_name(self):
        alert = parse_cloudwatch(self._alarm_payload())
        assert alert.service == "course-catalog"

    def test_firing_state_for_alarm(self):
        alert = parse_cloudwatch(self._alarm_payload(state="ALARM"))
        assert alert.state == "firing"

    def test_resolved_state_for_ok(self):
        alert = parse_cloudwatch(self._alarm_payload(state="OK"))
        assert alert.state == "resolved"

    def test_severity_is_always_p1(self):
        alert = parse_cloudwatch(self._alarm_payload())
        assert alert.severity == "P1"

    def test_source_is_cloudwatch(self):
        alert = parse_cloudwatch(self._alarm_payload())
        assert alert.source == "cloudwatch"

    def test_parses_sns_wrapped_payload(self):
        alarm = self._alarm_payload()
        sns = self._sns_wrapped(alarm)
        alert = parse_cloudwatch(sns)
        assert alert.service == "course-catalog"
        assert alert.state == "firing"

    def test_external_id_is_alarm_name(self):
        alert = parse_cloudwatch(self._alarm_payload())
        assert alert.external_id == "course-catalog-5xx-high"

    def test_known_service_prefixes_parsed_correctly(self):
        for service in ["student-profile", "enrollment", "authentication", "notification"]:
            alert = parse_cloudwatch(self._alarm_payload(name=f"{service}-latency-high"))
            assert alert.service == service


# ── PagerDuty ──────────────────────────────────────────────────────────────────

class TestPagerDutyParser:
    def _v3_payload(self, event="incident.trigger", urgency="high", service="course-catalog"):
        return {
            "messages": [{
                "event": event,
                "incident": {
                    "id": "P12345",
                    "title": f"{service} high error rate",
                    "urgency": urgency,
                    "service": {"name": service},
                    "created_at": "2026-08-14T10:31:00Z",
                }
            }]
        }

    def test_extracts_service_name(self):
        alert = parse_pagerduty(self._v3_payload())
        assert alert.service == "course-catalog"

    def test_trigger_event_is_firing(self):
        alert = parse_pagerduty(self._v3_payload(event="incident.trigger"))
        assert alert.state == "firing"

    def test_resolve_event_is_resolved(self):
        alert = parse_pagerduty(self._v3_payload(event="incident.resolve"))
        assert alert.state == "resolved"

    def test_high_urgency_maps_to_p1(self):
        alert = parse_pagerduty(self._v3_payload(urgency="high"))
        assert alert.severity == "P1"

    def test_low_urgency_maps_to_p2(self):
        alert = parse_pagerduty(self._v3_payload(urgency="low"))
        assert alert.severity == "P2"

    def test_source_is_pagerduty(self):
        alert = parse_pagerduty(self._v3_payload())
        assert alert.source == "pagerduty"

    def test_external_id_is_incident_id(self):
        alert = parse_pagerduty(self._v3_payload())
        assert alert.external_id == "P12345"

    def test_service_name_normalised_to_lowercase(self):
        alert = parse_pagerduty(self._v3_payload(service="Course Catalog"))
        assert alert.service == "course-catalog"


# ── Datadog ────────────────────────────────────────────────────────────────────

class TestDatadogParser:
    def _payload(self, transition="Triggered", tags="service:course-catalog,env:production,severity:P1"):
        return {
            "title": "[Triggered] [P1] Course Catalog 5xx rate",
            "body": "Error rate is 18.4%",
            "tags": tags,
            "alert_transition": transition,
            "date": 1723631460,
            "id": "1234567890",
        }

    def test_extracts_service_from_tags(self):
        alert = parse_datadog(self._payload())
        assert alert.service == "course-catalog"

    def test_triggered_transition_is_firing(self):
        alert = parse_datadog(self._payload(transition="Triggered"))
        assert alert.state == "firing"

    def test_recovered_transition_is_resolved(self):
        alert = parse_datadog(self._payload(transition="Recovered"))
        assert alert.state == "resolved"

    def test_severity_extracted_from_tags(self):
        alert = parse_datadog(self._payload(tags="service:course-catalog,severity:P1"))
        assert alert.severity == "P1"

    def test_source_is_datadog(self):
        alert = parse_datadog(self._payload())
        assert alert.source == "datadog"

    def test_start_time_parsed_from_unix_timestamp(self):
        alert = parse_datadog(self._payload())
        assert alert.start_time is not None
        assert "2026" in alert.start_time or "T" in alert.start_time

    def test_unknown_service_when_no_tag(self):
        alert = parse_datadog(self._payload(tags="env:production"))
        assert alert.service == "unknown"


# ── New Relic ──────────────────────────────────────────────────────────────────

class TestNewRelicParser:
    def _payload(self, state="ACTIVATED", severity="CRITICAL", entity="course-catalog"):
        return {
            "issueId": "MjAxNjA4MTQ",
            "policyName": "Course Catalog SLO",
            "conditionName": "Error Rate > 1%",
            "severity": severity,
            "entityNames": [entity],
            "state": state,
            "openedAt": 1723631460000,
        }

    def test_extracts_service_from_entity_names(self):
        alert = parse_newrelic(self._payload())
        assert alert.service == "course-catalog"

    def test_activated_state_is_firing(self):
        alert = parse_newrelic(self._payload(state="ACTIVATED"))
        assert alert.state == "firing"

    def test_resolved_state_is_resolved(self):
        alert = parse_newrelic(self._payload(state="RESOLVED"))
        assert alert.state == "resolved"

    def test_critical_severity_maps_to_p1(self):
        alert = parse_newrelic(self._payload(severity="CRITICAL"))
        assert alert.severity == "P1"

    def test_high_severity_maps_to_p2(self):
        alert = parse_newrelic(self._payload(severity="HIGH"))
        assert alert.severity == "P2"

    def test_medium_severity_maps_to_p3(self):
        alert = parse_newrelic(self._payload(severity="MEDIUM"))
        assert alert.severity == "P3"

    def test_source_is_newrelic(self):
        alert = parse_newrelic(self._payload())
        assert alert.source == "newrelic"

    def test_start_time_from_opened_at_ms(self):
        alert = parse_newrelic(self._payload())
        assert alert.start_time is not None
        assert "T" in alert.start_time

    def test_external_id_is_issue_id(self):
        alert = parse_newrelic(self._payload())
        assert alert.external_id == "MjAxNjA4MTQ"
