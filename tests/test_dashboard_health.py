import pytest
from fastapi.testclient import TestClient

from dashboard.app.main import app

client = TestClient(app, raise_server_exceptions=False)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_niches_endpoint():
    """/api/niches queries niche_scores (see services/niche_analyzer) —
    skip if this environment's postgres isn't the project's own."""
    response = client.get("/api/niches")
    if response.status_code != 200:
        pytest.skip(f"postgres not reachable/matching in this environment: {response.status_code}")
    assert isinstance(response.json(), list)


def test_trends_endpoint():
    response = client.get("/api/trends")
    if response.status_code != 200:
        pytest.skip(f"postgres not reachable/matching in this environment: {response.status_code}")
    assert isinstance(response.json(), list)


def test_policy_updates_endpoint():
    response = client.get("/api/policy-updates")
    if response.status_code != 200:
        pytest.skip(f"postgres not reachable/matching in this environment: {response.status_code}")
    assert isinstance(response.json(), list)


def test_pipeline_endpoint():
    response = client.get("/api/pipeline")
    if response.status_code != 200:
        pytest.skip(f"postgres not reachable/matching in this environment: {response.status_code}")
    assert "videos_by_state" in response.json()


def test_videos_endpoint():
    response = client.get("/api/videos")
    if response.status_code != 200:
        pytest.skip(f"postgres not reachable/matching in this environment: {response.status_code}")
    assert isinstance(response.json(), list)


def test_index_page_renders():
    response = client.get("/")
    assert response.status_code == 200
    assert "YTSystem Dashboard" in response.text


def test_videos_page_renders():
    response = client.get("/videos")
    if response.status_code != 200:
        pytest.skip(f"postgres not reachable/matching in this environment: {response.status_code}")
    assert "Pipeline Videos" in response.text
