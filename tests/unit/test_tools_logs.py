"""Unit tests for the log tools — no LLM calls, deterministic."""
import json

import pytest

from app.tools.logs import get_error_summary, search_logs


class TestSearchLogs:
    def test_returns_entries_in_window(self):
        result = json.loads(
            search_logs.invoke({
                "service": "course-catalog",
                "start_time": "2026-08-14T10:30:00Z",
                "end_time": "2026-08-14T10:35:00Z",
            })
        )
        assert isinstance(result, list)
        assert len(result) > 0

    def test_filters_by_error_level(self):
        result = json.loads(
            search_logs.invoke({
                "service": "course-catalog",
                "start_time": "2026-08-14T10:30:00Z",
                "end_time": "2026-08-14T10:35:00Z",
                "level": "ERROR",
            })
        )
        assert all(e["level"] == "ERROR" for e in result)
        assert len(result) > 0

    def test_filters_by_keyword(self):
        result = json.loads(
            search_logs.invoke({
                "service": "course-catalog",
                "start_time": "2026-08-14T10:25:00Z",
                "end_time": "2026-08-14T10:35:00Z",
                "query": "HikariPool",
            })
        )
        assert len(result) > 0
        assert all("HikariPool" in e["message"] or "hikari" in e["message"].lower() for e in result)

    def test_empty_window_returns_empty_list(self):
        result = json.loads(
            search_logs.invoke({
                "service": "course-catalog",
                "start_time": "2026-08-14T09:00:00Z",
                "end_time": "2026-08-14T09:05:00Z",
            })
        )
        assert result == []

    def test_unknown_service_returns_empty_list(self):
        result = json.loads(
            search_logs.invoke({
                "service": "nonexistent-service",
                "start_time": "2026-08-14T10:00:00Z",
                "end_time": "2026-08-14T11:00:00Z",
            })
        )
        assert result == []

    def test_respects_limit(self):
        result = json.loads(
            search_logs.invoke({
                "service": "course-catalog",
                "start_time": "2026-08-14T10:00:00Z",
                "end_time": "2026-08-14T11:00:00Z",
                "limit": 3,
            })
        )
        assert len(result) <= 3

    def test_deployment_entry_is_in_pre_incident_window(self):
        """The log should contain the DEP-5482 deployment entry at 10:27."""
        result = json.loads(
            search_logs.invoke({
                "service": "course-catalog",
                "start_time": "2026-08-14T10:26:00Z",
                "end_time": "2026-08-14T10:28:00Z",
                "query": "DEP-5482",
            })
        )
        assert len(result) > 0
        assert any("DEP-5482" in e["message"] for e in result)


class TestGetErrorSummary:
    def test_returns_high_error_rate_during_incident(self):
        result = json.loads(
            get_error_summary.invoke({
                "service": "course-catalog",
                "start_time": "2026-08-14T10:30:00Z",
                "end_time": "2026-08-14T10:35:00Z",
            })
        )
        assert result["total_errors"] > 0
        assert result["error_rate_pct"] > 50   # majority are errors in this window
        assert "HikariPool" in result["dominant_error"] or "DataAccess" in result["dominant_error"]

    def test_low_error_rate_before_incident(self):
        result = json.loads(
            get_error_summary.invoke({
                "service": "course-catalog",
                "start_time": "2026-08-14T10:20:00Z",
                "end_time": "2026-08-14T10:26:00Z",
            })
        )
        assert result["error_rate_pct"] == 0.0

    def test_returns_first_error_timestamp(self):
        result = json.loads(
            get_error_summary.invoke({
                "service": "course-catalog",
                "start_time": "2026-08-14T10:25:00Z",
                "end_time": "2026-08-14T10:35:00Z",
            })
        )
        assert result["first_error_at"] is not None
        assert "2026-08-14T10:3" in result["first_error_at"]
