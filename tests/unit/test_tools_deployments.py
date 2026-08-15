"""Unit tests for deployment tools — deterministic, no LLM calls."""
import json

import pytest

from app.tools.deployments import get_deployment, get_recent_deployments


class TestGetRecentDeployments:
    def test_finds_dep5482_in_incident_window(self):
        result = json.loads(
            get_recent_deployments.invoke({
                "service": "course-catalog",
                "start_time": "2026-08-14T10:00:00Z",
                "end_time": "2026-08-14T11:00:00Z",
            })
        )
        assert len(result) >= 1
        ids = [d["deployment_id"] for d in result]
        assert "DEP-5482" in ids

    def test_dep5482_is_newest(self):
        result = json.loads(
            get_recent_deployments.invoke({
                "service": "course-catalog",
                "start_time": "2026-08-12T00:00:00Z",
                "end_time": "2026-08-14T11:00:00Z",
            })
        )
        # Results should be newest-first
        assert result[0]["deployment_id"] == "DEP-5482"

    def test_no_results_outside_window(self):
        result = json.loads(
            get_recent_deployments.invoke({
                "service": "course-catalog",
                "start_time": "2026-08-14T08:00:00Z",
                "end_time": "2026-08-14T10:00:00Z",
            })
        )
        assert result == []

    def test_filters_by_service(self):
        result = json.loads(
            get_recent_deployments.invoke({
                "service": "authentication",
                "start_time": "2026-08-13T00:00:00Z",
                "end_time": "2026-08-14T11:00:00Z",
            })
        )
        assert all(d["service"] == "authentication" for d in result)
        assert len(result) >= 1


class TestGetDeployment:
    def test_returns_full_dep5482_details(self):
        result = json.loads(get_deployment.invoke({"deployment_id": "DEP-5482"}))
        assert result["deployment_id"] == "DEP-5482"
        assert result["service"] == "course-catalog"
        assert "changed_files" in result
        assert "config_changes" in result
        assert result["rollback_available"] is True

    def test_config_change_shows_pool_size_reduction(self):
        result = json.loads(get_deployment.invoke({"deployment_id": "DEP-5482"}))
        pool_change = result["config_changes"]["spring.datasource.hikari.maximum-pool-size"]
        assert pool_change["before"] == 20
        assert pool_change["after"] == 5

    def test_unknown_deployment_returns_error(self):
        result = json.loads(get_deployment.invoke({"deployment_id": "DEP-9999"}))
        assert "error" in result
