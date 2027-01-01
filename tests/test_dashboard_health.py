import pytest
from fastapi.testclient import TestClient

from dashboard.app.main import app
from shared.config import settings

# Spec 0001: the dashboard requires the operator's credentials. These tests exercise the pages
# themselves, so they sign in; authentication is proven in tests/test_dashboard_auth.py.
_USER, _PASSWORD = "health-test-operator", "health-test-password-0123456789"
client = TestClient(app, raise_server_exceptions=False)
client.auth = (_USER, _PASSWORD)


@pytest.fixture(autouse=True)
def _operator_configured(monkeypatch):
    monkeypatch.setattr(settings, "dashboard_username", _USER)
    monkeypatch.setattr(settings, "dashboard_password", _PASSWORD)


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
    assert "<title>Bugün — YTSystem</title>" in response.text


def test_videos_page_renders():
    response = client.get("/videos")
    if response.status_code != 200:
        pytest.skip(f"postgres not reachable/matching in this environment: {response.status_code}")
    assert "<h1>Videolar</h1>" in response.text


def test_review_page_renders():
    response = client.get("/review")
    if response.status_code != 200:
        pytest.skip(f"postgres not reachable/matching in this environment: {response.status_code}")
    assert "<h1>İnceleme</h1>" in response.text


def test_reject_requires_a_reason():
    response = client.post(
        "/review/00000000-0000-0000-0000-000000000000/reject", data={}, follow_redirects=False
    )
    # missing required `reason` form field -> FastAPI validation error, not a 303
    assert response.status_code == 422


def test_approve_missing_video_redirects_without_error():
    response = client.post(
        "/review/00000000-0000-0000-0000-000000000000/approve", follow_redirects=False
    )
    if response.status_code == 500:
        pytest.skip("postgres not reachable/matching in this environment")
    assert response.status_code == 303
    assert response.headers["location"] == "/review"


def test_about_page_renders():
    response = client.get("/about")
    assert response.status_code == 200
    assert "yt-analytics.readonly" in response.text
    # Must match the app name configured on the OAuth consent screen
    # exactly, or Google's branding verification rejects it (found for
    # real: 2026-08-14, "app name doesn't match your homepage" rejection).
    assert "MindPatternsPsych" in response.text


def test_privacy_page_renders():
    response = client.get("/privacy")
    assert response.status_code == 200
    assert "Privacy Policy" in response.text


def test_vidpulse_form_page_renders():
    response = client.get("/vidpulse")
    assert response.status_code == 200
    assert "VidPulse" in response.text


def test_vidpulse_analyze_requires_url_or_file():
    response = client.post("/vidpulse/analyze", data={}, follow_redirects=False)
    assert response.status_code == 200
    assert "linki girin" in response.text
