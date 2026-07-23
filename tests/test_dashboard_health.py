from fastapi.testclient import TestClient

from dashboard.app.main import app

client = TestClient(app)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_niches_empty_placeholder():
    response = client.get("/api/niches")
    assert response.status_code == 200
    assert response.json() == []


def test_pipeline_empty_placeholder():
    response = client.get("/api/pipeline")
    assert response.status_code == 200
    assert response.json() == {"videos_by_state": {}}


def test_index_page_renders():
    response = client.get("/")
    assert response.status_code == 200
    assert "YTSystem Dashboard" in response.text
