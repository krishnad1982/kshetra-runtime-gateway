from fastapi.testclient import TestClient
from main import app

client = TestClient(app)


def test_health_endpoint():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "kshetra-gateway"


def test_events_endpoint_returns_empty_list():
    response = client.get("/api/v1/events")
    assert response.status_code == 200
    data = response.json()
    assert "events" in data
    assert data["events"] == []
    assert data["page"] == 1


def test_metrics_summary_shape():
    response = client.get("/api/v1/metrics/summary")
    assert response.status_code == 200
    data = response.json()
    assert "total_events" in data
    assert "allow" in data
    assert "deny" in data
    assert "redact" in data


def test_policies_endpoint():
    response = client.get("/api/v1/policies")
    assert response.status_code == 200
    assert "policies" in response.json()


def test_agents_endpoint():
    response = client.get("/api/v1/agents")
    assert response.status_code == 200
    assert "agents" in response.json()
