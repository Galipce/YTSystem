"""Spec 0001 — dashboard authentication (AC-1…AC-8).

Hermetic: the database session, the uploader and VidPulse are replaced by fakes that record
every call, so "has no effect" (AC-2) is observable without Postgres or the network.
"""
import base64
import logging
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import dashboard.app.main as main
import dashboard.app.vidpulse as vidpulse
from shared.config import settings
from shared.models import VideoState

USER = "operator"
PASSWORD = "s3cret-Passw0rd-for-tests-xyz"
ROOT = Path(__file__).resolve().parent.parent


def _basic(user: str, password: str) -> dict:
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


GOOD = _basic(USER, PASSWORD)


class _Calls:
    def __init__(self):
        self.items: list[str] = []


class _FakeVideo:
    def __init__(self, state=VideoState.PENDING_REVIEW):
        self.id = uuid.uuid4()
        self.state = state
        self.youtube_video_id = None
        self.shorts_youtube_video_id = None
        self.video_path = "v.mp4"
        self.shorts_video_path = "s.mp4"


class _FakeSession:
    def __init__(self, calls: _Calls, video: _FakeVideo):
        self.calls, self.video = calls, video

    async def __aenter__(self):
        self.calls.items.append("session")
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, model, key):
        self.calls.items.append("get")
        return self.video

    def add(self, obj):
        self.calls.items.append("add")

    async def commit(self):
        self.calls.items.append("commit")


class _FakeVidPulse:
    calls: _Calls

    def __init__(self):
        _FakeVidPulse.calls.items.append("vidpulse")

    async def submit_video_url(self, url):
        return "vid"

    async def submit_video(self, data, filename):
        return "vid"

    async def start_analysis(self, video_id):
        return "an"


@pytest.fixture
def calls(monkeypatch):
    c = _Calls()
    video = _FakeVideo()

    async def fake_upload(video_id):
        c.items.append("upload")
        return "yt123"

    monkeypatch.setattr(main, "get_session", lambda: _FakeSession(c, video))
    monkeypatch.setattr(main, "upload_video_by_id", fake_upload)
    monkeypatch.setattr(main, "upload_shorts_by_id", fake_upload)
    _FakeVidPulse.calls = c
    monkeypatch.setattr(vidpulse, "VidPulseClient", _FakeVidPulse)
    c.video = video
    return c


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(settings, "dashboard_username", USER)
    monkeypatch.setattr(settings, "dashboard_password", PASSWORD)


@pytest.fixture
def client():
    return TestClient(main.app, raise_server_exceptions=False)


VIDEO_ID = str(uuid.uuid4())
ACTIONS = [
    ("post", f"/review/{VIDEO_ID}/approve", {}),
    ("post", f"/review/{VIDEO_ID}/reject", {"data": {"reason": "nope"}}),
    ("post", f"/videos/{VIDEO_ID}/upload", {}),
    ("post", f"/videos/{VIDEO_ID}/upload-shorts", {}),
    ("post", f"/videos/{VIDEO_ID}/upload-all", {}),
    ("post", "/vidpulse/analyze", {"data": {"source_url": "https://youtu.be/x"}}),
]
PUBLIC = ["/about", "/privacy", "/about/delta_ledger", "/privacy/delta_ledger", "/static/style.css", "/health"]


def _assert_challenge(response):
    assert response.status_code == 401
    assert response.headers.get("www-authenticate", "").lower().startswith("basic")


@pytest.fixture
def media_file(monkeypatch, tmp_path):
    """Serve /media from tmp_path (review 0001 L-2): works in the read-only check, and pytest
    removes the file whatever the outcome."""
    mount = next(route for route in main.app.routes if getattr(route, "name", None) == "media")
    monkeypatch.setattr(mount.app, "directory", tmp_path)
    monkeypatch.setattr(mount.app, "all_directories", [tmp_path])
    (tmp_path / "auth-test.txt").write_text("unlisted video bytes")
    return "/media/auth-test.txt"


# AC-1
def test_protected_content_requires_credentials(client, configured, calls, media_file):
    # The file really is served to the operator, so its absence below is the refusal, not a 404.
    assert "unlisted video bytes" in client.get(media_file, headers=GOOD).text
    responses = {
        path: client.get(path)
        for path in ["/vidpulse", "/api/videos", media_file, "/does-not-exist"]
    }
    for path, response in responses.items():
        _assert_challenge(response)
        assert "unlisted video bytes" not in response.text
        assert "<html" not in response.text.lower(), path
    assert responses["/does-not-exist"].text == responses["/vidpulse"].text
    assert calls.items == []


def test_only_the_stylesheet_public_pages_load_is_public_under_static(client, configured):
    """Review 0001 L-1: /static/ as a whole was public; R-1 opens only what the public pages load."""
    assert client.get("/static/style.css").status_code == 200
    _assert_challenge(client.get("/static/dashboard.js"))


# AC-2
@pytest.mark.parametrize("headers", [{}, _basic(USER, "wrong-password")], ids=["none", "wrong"])
@pytest.mark.parametrize("method,path,kwargs", ACTIONS, ids=[a[1].split("/")[-1] for a in ACTIONS])
def test_actions_without_or_with_wrong_credentials_have_no_effect(client, configured, calls, headers, method, path, kwargs):
    response = getattr(client, method)(path, headers=headers, follow_redirects=False, **kwargs)
    _assert_challenge(response)
    assert calls.items == []
    assert calls.video.state == VideoState.PENDING_REVIEW


# AC-3
@pytest.mark.parametrize(
    "user,password",
    [("intruder", PASSWORD), (USER, "x"), (USER.upper(), PASSWORD), (USER, PASSWORD.upper()), ("", ""), (USER, "")],
)
def test_near_miss_credentials_are_refused(client, configured, calls, user, password):
    _assert_challenge(client.get("/vidpulse", headers=_basic(user, password)))


@pytest.mark.parametrize("header", ["Basic", "Basic !!!notbase64", "Bearer abc", "Basic " + base64.b64encode(b"nocolon").decode()])
def test_malformed_authorization_is_refused(client, configured, calls, header):
    _assert_challenge(client.get("/vidpulse", headers={"Authorization": header}))


# AC-4
def test_valid_credentials_render_pages_and_run_actions(client, configured, calls):
    page = client.get("/vidpulse", headers=GOOD)
    assert page.status_code == 200
    assert "<html" in page.text.lower()

    approve = client.post(f"/review/{VIDEO_ID}/approve", headers=GOOD, follow_redirects=False)
    assert approve.status_code == 303
    assert calls.video.state == VideoState.APPROVED
    assert "commit" in calls.items


# AC-5
@pytest.mark.parametrize("path", PUBLIC)
@pytest.mark.parametrize("is_configured", [True, False], ids=["configured", "unconfigured"])
def test_public_pages_need_no_credentials(client, monkeypatch, path, is_configured):
    monkeypatch.setattr(settings, "dashboard_username", USER if is_configured else "")
    monkeypatch.setattr(settings, "dashboard_password", PASSWORD if is_configured else "")
    response = client.get(path, follow_redirects=False)
    assert response.status_code == 200, path


# AC-6
@pytest.mark.parametrize("user,password", [("", ""), (USER, ""), ("", PASSWORD)], ids=["both", "no-password", "no-user"])
@pytest.mark.parametrize("sent", [{}, GOOD, _basic("", "")], ids=["nothing", "good", "empty"])
def test_unconfigured_dashboard_fails_closed(client, monkeypatch, calls, caplog, user, password, sent):
    monkeypatch.setattr(settings, "dashboard_username", user)
    monkeypatch.setattr(settings, "dashboard_password", password)
    with caplog.at_level(logging.WARNING):
        _assert_challenge(client.get("/vidpulse", headers=sent))
        _assert_challenge(client.post(f"/review/{VIDEO_ID}/approve", headers=sent, follow_redirects=False))
    assert calls.items == []
    assert "not configured" in caplog.text


# AC-7
def test_password_never_appears_in_responses_or_logs(client, configured, calls, caplog):
    with caplog.at_level(logging.DEBUG):
        texts = [
            client.get("/vidpulse").text,
            client.get("/vidpulse", headers=_basic(USER, "wrong")).text,
            client.get("/vidpulse", headers=GOOD).text,
            client.get("/does-not-exist", headers=GOOD).text,
        ]
    for text in texts + [caplog.text]:
        assert PASSWORD not in text


# AC-8
def test_env_example_lists_dashboard_credentials_without_values():
    lines = [line.strip() for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()]
    assert "DASHBOARD_USERNAME=" in lines
    assert "DASHBOARD_PASSWORD=" in lines
