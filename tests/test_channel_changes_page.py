"""Spec 0024 (Requirement 12, AC-14, AC-16, User experience) - /channel-changes shows the exact
list (playlists to create, to make private, videos to add, videos with no sub-niche, old and new
keywords) with one Approve and one Decline; the decision is one-off and nothing on the page
calls YouTube. States: waiting, applied, declined. Real templates behind the operator check;
real SQL on aiosqlite."""

import base64
import uuid

import pytest
from fastapi.testclient import TestClient

import dashboard.app.main as dashboard_main
from shared import channel_changes as cc
from shared.config import settings
from shared.models import ChannelChangeProposal
from tests.test_channel_changes import _mp, _refused, env, mp_youtube  # noqa: F401 - the fixture

USER, PASSWORD = "operator", "s3cret-Passw0rd-for-tests-xyz"
GOOD = {"Authorization": "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()}


@pytest.fixture
def client(env, monkeypatch):
    monkeypatch.setattr(dashboard_main, "get_session", env.session)
    monkeypatch.setattr(settings, "dashboard_username", USER)
    monkeypatch.setattr(settings, "dashboard_password", PASSWORD)
    return TestClient(dashboard_main.app)


async def _waiting(env):
    yt = mp_youtube()
    await _mp(env)
    await cc.build_all(session_factory=env.session, client_factory=lambda c: yt)
    return yt


async def test_the_page_shows_the_exact_list_and_one_decision(env, client):
    assert client.get("/channel-changes").status_code == 401
    yt = await _waiting(env)
    html = client.get("/channel-changes", headers=GOOD).text
    for text in ("Mind Patterns — waiting for your approval", "Playlists to create (public)", "Loneliness Psychology",
                 "Playlists to make private", "Depression Psychology", "Videos to add to their sub-niche playlist",
                 "Video V1", "Videos with no sub-niche (not added)", "Imported V3", "— no sub-niche",
                 "Old (", "New (", cc.build_keywords("mind_patterns")[:40].replace('"', "&#34;")):
        assert text in html, text
    assert html.count('<button class="btn approve"') == 1 and html.count('<button class="btn decline"') == 1
    assert "Build a new list" not in html  # one list at a time
    assert yt.writes == []


async def test_decline_changes_nothing_and_says_so(env, client):
    yt = await _waiting(env)
    [row] = await env.proposals()
    resp = client.post("/channel-changes/decide", headers=GOOD, data={"action": "decline", "ids": [str(row.id)]},
                       follow_redirects=False)
    assert resp.status_code == 303 and "Declined" in resp.headers["location"]
    html = client.get("/channel-changes", headers=GOOD).text
    assert "declined — nothing changed" in html and "Build a new list" in html
    await cc.apply_approved(session_factory=env.session, client_factory=lambda c: yt)
    assert yt.writes == []
    again = client.post("/channel-changes/decide", headers=GOOD, data={"action": "approve", "ids": [str(row.id)]},
                        follow_redirects=False)
    assert "already%20decided" in again.headers["location"]  # one-off
    assert [p.status for p in await env.proposals()] == ["declined"]


async def test_approve_then_applied_shows_progress(env, client):
    yt = await _waiting(env)
    [row] = await env.proposals()
    resp = client.post("/channel-changes/decide", headers=GOOD, data={"action": "approve", "ids": [str(row.id)]},
                       follow_redirects=False)
    assert "Approved" in resp.headers["location"] and yt.writes == []  # the page itself writes nothing
    total = cc.progress(row.payload)[1]
    assert f"approved: applied 0 of {total}" in client.get("/channel-changes", headers=GOOD).text
    await cc.apply_approved(session_factory=env.session, client_factory=lambda c: yt)
    html = client.get("/channel-changes", headers=GOOD).text
    assert f"applied ({total} changes)" in html and "Build a new list" in html


async def test_build_makes_a_fresh_waiting_list(env, client, monkeypatch):
    calls = []

    async def build_all():
        calls.append(1)

    monkeypatch.setattr(cc, "build_all", build_all)
    resp = client.post("/channel-changes/build", headers=GOOD, follow_redirects=False)
    assert resp.status_code == 303 and "New%20list%20built" in resp.headers["location"] and calls == [1]
    assert "No list built yet." in client.get("/channel-changes", headers=GOOD).text


async def test_unknown_action_or_list_is_refused(env, client):
    for data in ({"action": "apply", "ids": [str(uuid.uuid4())]}, {"action": "approve", "ids": ["nope"]}):
        resp = client.post("/channel-changes/decide", headers=GOOD, data=data, follow_redirects=False)
        assert "error=" in resp.headers["location"]
    assert await env.proposals() == []


async def test_a_refused_item_shows_its_reason(env, client):
    # Review round 1 M-2: the owner sees which item YouTube refused and why, and can build again.
    yt = await _waiting(env)
    real_add = yt.add_video_to_playlist

    async def add(video_id, playlist_id):
        if video_id == "V1":
            raise _refused(404, "videoNotFound")
        await real_add(video_id, playlist_id)

    yt.add_video_to_playlist = add
    [row] = await env.proposals()
    client.post("/channel-changes/decide", headers=GOOD, data={"action": "approve", "ids": [str(row.id)]},
                follow_redirects=False)

    async def quiet(text):
        return True

    await cc.apply_approved(session_factory=env.session, client_factory=lambda c: yt, notify=quiet)
    total = cc.progress(row.payload)[1]
    html = client.get("/channel-changes", headers=GOOD).text
    assert f"applied ({total - 1} of {total} changes, 1 refused by YouTube)" in html
    assert "refused, skipped: YouTube 404 videoNotFound" in html and "Build a new list" in html


async def test_an_unlisted_video_is_shown_as_not_added(env, client):
    # Review round 2 L-1: the owner sees the non-public videos the list leaves out, with their status.
    yt = mp_youtube()
    yt.privacy["V2"] = "unlisted"
    await _mp(env)
    await cc.build_all(session_factory=env.session, client_factory=lambda c: yt)
    html = client.get("/channel-changes", headers=GOOD).text
    assert "Videos not public and not scheduled (not added; a public playlist would show them) — 1" in html
    assert "(V2, unlisted)" in html
