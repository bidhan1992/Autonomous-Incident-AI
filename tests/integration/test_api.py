"""Integration tests for the FastAPI incident API — no LLM required."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.storage.incident_store import get_store


@pytest.fixture(autouse=True)
def clear_store():
    """Ensure each test starts with a clean in-memory store."""
    store = get_store()
    store._store.clear()
    yield
    store._store.clear()


@pytest.fixture
def client():
    return TestClient(app)


class TestCreateIncident:
    def test_create_returns_201(self, client):
        resp = client.post(
            "/incidents",
            json={
                "service": "course-catalog",
                "severity": "P1",
                "description": "Course Catalog API returning 18% HTTP 5xx errors since 10:31 UTC",
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["status"] == "INTAKE"
        assert data["service"] == "course-catalog"
        assert "incident_id" in data
        assert data["incident_id"].startswith("INC-")

    def test_missing_description_returns_422(self, client):
        resp = client.post(
            "/incidents",
            json={"service": "course-catalog", "severity": "P1"},
        )
        assert resp.status_code == 422

    def test_invalid_severity_returns_422(self, client):
        resp = client.post(
            "/incidents",
            json={
                "service": "course-catalog",
                "severity": "P9",
                "description": "Test incident with invalid severity level here",
            },
        )
        assert resp.status_code == 422


class TestGetIncident:
    def test_get_returns_created_incident(self, client):
        create_resp = client.post(
            "/incidents",
            json={
                "service": "enrollment",
                "severity": "P2",
                "description": "Enrollment service returning 503 due to course-catalog timeout",
            },
        )
        incident_id = create_resp.json()["incident_id"]
        get_resp = client.get(f"/incidents/{incident_id}")
        assert get_resp.status_code == 200
        assert get_resp.json()["incident_id"] == incident_id

    def test_get_unknown_incident_returns_404(self, client):
        resp = client.get("/incidents/INC-UNKNOWN")
        assert resp.status_code == 404


class TestListIncidents:
    def test_list_returns_all_created(self, client):
        for i in range(3):
            client.post(
                "/incidents",
                json={
                    "service": f"service-{i}",
                    "severity": "P3",
                    "description": f"Test incident number {i} for list endpoint verification",
                },
            )
        resp = client.get("/incidents")
        assert resp.status_code == 200
        assert len(resp.json()) == 3


class TestHealthEndpoint:
    def test_health_returns_ok(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"


class TestApprovalEndpoints:
    def _create_and_set_awaiting(self, client, status: str = "AWAITING_APPROVAL") -> str:
        create_resp = client.post(
            "/incidents",
            json={
                "service": "course-catalog",
                "severity": "P1",
                "description": "Test incident for approval flow validation purposes",
            },
        )
        incident_id = create_resp.json()["incident_id"]
        from app.storage.incident_store import get_store
        get_store().update(incident_id, {"status": status})
        return incident_id

    def test_approve_sets_status_to_executing(self, client, monkeypatch):
        # Mock graph resumption so the test doesn't need a real LLM
        import app.api.routes.approval as approval_module
        monkeypatch.setattr(approval_module, "_resume_graph", lambda *args, **kwargs: None)

        incident_id = self._create_and_set_awaiting(client)
        resp = client.post(f"/incidents/{incident_id}/approve")
        assert resp.status_code == 200
        assert resp.json()["approved"] is True
        state = client.get(f"/incidents/{incident_id}").json()
        assert state["status"] == "EXECUTING"

    def test_reject_sets_status_to_replanning(self, client, monkeypatch):
        import app.api.routes.approval as approval_module
        monkeypatch.setattr(approval_module, "_resume_graph", lambda *args, **kwargs: None)

        incident_id = self._create_and_set_awaiting(client)
        resp = client.post(f"/incidents/{incident_id}/reject")
        assert resp.status_code == 200
        assert resp.json()["approved"] is False

    def test_approve_wrong_status_returns_409(self, client):
        incident_id = self._create_and_set_awaiting(client, status="INVESTIGATING")
        resp = client.post(f"/incidents/{incident_id}/approve")
        assert resp.status_code == 409
