"""Spec 0012 — one button uploads the long-form video and its Short (CB-1…CB-5, PB-2).

Hermetic: the database session and both uploader primitives are fakes that record every call;
the page is rendered from the real template with a real (unsaved) Video row.
"""
import uuid
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

import dashboard.app.main as main
from shared.config import settings
from shared.models import Video, VideoState

USER = "operator"
PASSWORD = "s3cret-Passw0rd-for-tests-xyz"


class _FakeVideo:
    def __init__(self, *, long_path="v.mp4", shorts_path="s.mp4", long_id=None, shorts_id=None):
        self.id = uuid.uuid4()
        self.video_path = long_path
        self.shorts_video_path = shorts_path
        self.youtube_video_id = long_id
        self.shorts_youtube_video_id = shorts_id


class _FakeSession:
    def __init__(self, video):
        self.video = video

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, model, key):
        return self.video


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setattr(settings, "dashboard_username", USER)
    monkeypatch.setattr(settings, "dashboard_password", PASSWORD)
    state = {"video": _FakeVideo(), "calls": [], "fail": set()}

    def make_fake(kind, yt_id):
        async def fake(video_id):
            state["calls"].append(kind)
            if kind in state["fail"]:
                raise RuntimeError(f"{kind} boom")
            return yt_id
        return fake

    monkeypatch.setattr(main, "get_session", lambda: _FakeSession(state["video"]))
    monkeypatch.setattr(main, "upload_video_by_id", make_fake("long", "LONG123"))
    monkeypatch.setattr(main, "upload_shorts_by_id", make_fake("shorts", "SHORT456"))
    return state


def _post(state):
    client = TestClient(main.app, raise_server_exceptions=False)
    response = client.post(
        f"/videos/{state['video'].id}/upload-all", auth=(USER, PASSWORD), follow_redirects=False
    )
    assert response.status_code == 303
    query = parse_qs(urlsplit(response.headers["location"]).query)
    return query.get("msg", [None])[0], query.get("error", [None])[0]


def test_uploads_long_then_shorts(setup):
    msg, error = _post(setup)
    assert setup["calls"] == ["long", "shorts"]
    assert error is None


def test_message_names_each_outcome(setup):
    msg, _ = _post(setup)
    assert "Uzun video: yüklendi (LONG123)" in msg
    assert "Short: yüklendi (SHORT456)" in msg


def test_skips_cut_already_on_youtube(setup):
    setup["video"] = _FakeVideo(long_id="OLD1")
    msg, error = _post(setup)
    assert setup["calls"] == ["shorts"]
    assert "Uzun video: zaten YouTube'da" in msg and "Short: yüklendi (SHORT456)" in msg
    assert error is None

    setup["calls"].clear()
    setup["video"] = _FakeVideo(long_id="OLD1", shorts_id="OLD2")
    msg, _ = _post(setup)
    assert setup["calls"] == []
    assert "Uzun video: zaten YouTube'da" in msg and "Short: zaten YouTube'da" in msg


def test_skips_missing_cut(setup):
    setup["video"] = _FakeVideo(shorts_path=None)
    msg, _ = _post(setup)
    assert setup["calls"] == ["long"]
    assert "Short: hazır değil" in msg


def test_long_failure_stops_before_shorts(setup):
    setup["fail"].add("long")
    msg, error = _post(setup)
    assert setup["calls"] == ["long"]
    assert msg is None
    assert "Uzun video yüklenemedi" in error and "long boom" in error


def test_shorts_failure_keeps_long_outcome(setup):
    setup["fail"].add("shorts")
    msg, error = _post(setup)
    assert setup["calls"] == ["long", "shorts"]
    assert "Uzun video: yüklendi (LONG123)" in error and "Short yüklenemedi" in error


def _render(**fields) -> str:
    video = Video(
        id=uuid.uuid4(), channel="Mind Patterns", niche="n", state=VideoState.APPROVED,
        created_at=datetime(2026, 12, 9, tzinfo=timezone.utc), **fields,
    )
    template = main.templates.env.get_template("video_detail.html")
    return template.render(v=video, channel=None, msg=None, error=None, timeline=[])


def test_page_shows_one_upload_button():
    html = _render(video_path="v.mp4", shorts_video_path="s.mp4")
    assert html.count("/upload-all\"") == 1  # spec 0030: the page also has the late reject's form
    assert "/upload-all" in html and ">YouTube'a yükle<" in html
    assert "/upload-shorts" not in html and '/upload"' not in html

    html = _render(video_path="v.mp4", shorts_video_path="s.mp4", youtube_video_id="L1")
    assert "/upload-all" in html  # the Short is still missing


def test_uploaded_cuts_keep_links_and_no_button():
    publish = datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc)
    html = _render(
        video_path="v.mp4", shorts_video_path="s.mp4", youtube_video_id="L1", shorts_youtube_video_id="S1",
        scheduled_publish_at=publish, shorts_scheduled_publish_at=publish,
    )
    assert "/upload-all" not in html
    assert "watch?v=L1" in html and "Uzun video YouTube'da" in html
    assert "watch?v=S1" in html and "Short YouTube'da" in html
    assert html.count("yayın zamanı: 10 Aralık 2026 03:00") == 2
