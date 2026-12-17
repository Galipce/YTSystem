"""Spec 0023 — the review card's thumbnail picker (AC-8), a video from before the deploy keeps one
thumbnail without a selector (AC-10), and the home page's spend line (AC-7). The dashboard runs on
a fake session; the pages render from the real templates."""

import contextlib
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import dashboard.app.main as main
from shared.config import settings
from shared.models import ImageSpendMonth, LlmSpendMonth, VideoState
from tests.test_owner_note import NOTE, _FakeSession, _video  # noqa: F401

USER = "operator"
PASSWORD = "s3cret-Passw0rd-for-tests-xyz"


def variants(vid):
    return [
        {"path": f"{vid}/thumbnail-1.jpg", "hook": "Half GONE", "accent_word": "GONE", "layout": "top_banner",
         "fallback": False, "image_source": "gemini:x", "credit": None},
        {"path": f"{vid}/thumbnail-2.jpg", "hook": "$4B GONE", "accent_word": "GONE", "layout": "left_block",
         "fallback": True, "image_source": "fallback:ImageCapReached", "credit": None},
        {"path": f"{vid}/thumbnail-3.jpg", "hook": "Amon's BET", "accent_word": "BET", "layout": "split",
         "fallback": False, "image_source": "commons",
         "credit": "Thumbnail photo: Jane Doe / Wikimedia Commons, CC BY-SA 4.0 - https://commons.wikimedia.org/wiki/File:X.jpg"},
    ]


def with_variants(**over):
    v = _video()
    v.thumbnail_variants = variants(v.id)
    v.thumbnail_selected = 0
    v.thumbnail_path = v.thumbnail_variants[0]["path"]
    for k, val in over.items():
        setattr(v, k, val)
    return v


def card(video):
    return main.templates.get_template("review.html").render(
        videos=[video], channels=[], channel_filter=None, note_max=200, note_for=None, note_error=None)


@pytest.fixture
def dash(monkeypatch):
    monkeypatch.setattr(settings, "dashboard_username", USER)
    monkeypatch.setattr(settings, "dashboard_password", PASSWORD)
    state = SimpleNamespace(session=_FakeSession(with_variants()))
    monkeypatch.setattr(main, "get_session", lambda: state.session)

    def pick(n):
        client = TestClient(main.app, raise_server_exceptions=True)
        r = client.post(f"/review/{state.session.video.id}/thumbnail/{n}", auth=(USER, PASSWORD),
                        follow_redirects=False)
        assert r.status_code == 303
        return r

    state.pick = pick
    return state


def _buttons(html):
    return re.findall(r'<button type="submit" class="thumb-pick" aria-pressed="(\w+)"\s+aria-label="([^"]+)">', html)


def test_three_variants_side_by_side_with_the_first_selected():
    html = card(with_variants())
    assert _buttons(html) == [
        ("true", "Variant 1 of 3, selected: Half GONE"),
        ("false", "Variant 2 of 3, fallback: $4B GONE"),
        ("false", "Variant 3 of 3: Amon&#39;s BET"),
    ]
    assert html.count('<figure class="thumb-variant') == 3 and html.count('<figure class="thumb-variant selected"') == 1
    # the hook is each variant's alt text and in its button's accessible name (review r1, L-1);
    # each downloads at full size
    for hook in ("Half GONE", "$4B GONE", "Amon&#39;s BET"):
        assert f'alt="{hook}"' in html
    vid = re.search(r'id="video-([0-9a-f-]+)"', html).group(1)
    for n in (1, 2, 3):
        assert f'<a href="/media/{vid}/thumbnail-{n}.jpg" download>Download full size</a>' in html
    assert ">fallback<" in html and "Wikimedia Commons, CC BY-SA 4.0" in html
    assert 'alt="thumbnail"' not in html  # no second, single thumbnail


def test_selecting_another_moves_the_mark_and_survives_a_reload(dash):
    r = dash.pick(3)
    v = dash.session.video
    assert v.thumbnail_selected == 2 and v.thumbnail_path == v.thumbnail_variants[2]["path"]
    assert dash.session.commits == 1 and "thumbnail variant 3 selected" in dash.session.added[-1].reason
    assert r.headers["location"] == f"/review#video-{v.id}"
    # a reload renders from the stored row
    assert _buttons(card(v))[2] == ("true", "Variant 3 of 3, selected: Amon&#39;s BET")
    assert _buttons(card(v))[0] == ("false", "Variant 1 of 3: Half GONE")


@pytest.mark.parametrize("n", [0, 4, 99])
def test_an_out_of_range_pick_changes_nothing(dash, n):
    dash.pick(n)
    assert dash.session.video.thumbnail_selected == 0 and dash.session.commits == 0


def test_no_pick_once_the_video_left_review(dash):
    dash.session.video.state = VideoState.APPROVED
    dash.pick(2)
    assert dash.session.video.thumbnail_selected == 0 and dash.session.commits == 0


def test_the_picker_is_keyboard_reachable():
    # native <button>s in <form>s: focusable and activated by Enter/Space without script
    html = card(with_variants())
    assert len(re.findall(r"<button type=\"submit\" class=\"thumb-pick\"", html)) == 3
    assert "tabindex=\"-1\"" not in html and ".thumb-pick:focus-visible" in html


# --- AC-10 ------------------------------------------------------------------------------------

def test_a_video_from_before_the_deploy_shows_one_thumbnail_without_a_selector():
    v = _video(thumbnail_path="old/thumbnail.jpg")
    v.thumbnail_variants = None
    html = card(v)
    assert '<img src="/media/old/thumbnail.jpg" alt="thumbnail">' in html
    assert 'class="thumb-pick"' not in html and "Variant 1 of" not in html


def test_a_video_without_any_thumbnail_shows_no_thumbnail_section():
    v = _video(thumbnail_path=None)
    html = card(v)
    assert 'class="thumb-variants"' not in html and 'alt="thumbnail"' not in html


# --- AC-7: the spend line ----------------------------------------------------------------------

class _SpendSession:
    def __init__(self, totals):
        self.totals = totals

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def scalar(self, stmt):
        table = stmt.get_final_froms()[0].name
        return self.totals.get(table)


def test_the_home_page_shows_both_month_totals(monkeypatch):
    monkeypatch.setattr(settings, "dashboard_username", USER)
    monkeypatch.setattr(settings, "dashboard_password", PASSWORD)
    monkeypatch.setattr(settings, "anthropic_monthly_cap_usd", 15.0)
    monkeypatch.setattr(settings, "image_monthly_cap_usd", 10.0)
    session = _SpendSession({LlmSpendMonth.__tablename__: Decimal("3.4"),
                             ImageSpendMonth.__tablename__: Decimal("2.017")})
    monkeypatch.setattr(main, "get_session", lambda: session)
    html = TestClient(main.app).get("/", auth=(USER, PASSWORD)).text
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    assert f"Spend this month ({month}, UTC):" in html
    assert "Anthropic $3.40 of $15.00" in html and "Images $2.02 of $10.00" in html


def test_the_home_page_renders_without_a_database(monkeypatch):
    monkeypatch.setattr(settings, "dashboard_username", USER)
    monkeypatch.setattr(settings, "dashboard_password", PASSWORD)

    def broken():
        raise ConnectionError("no database")

    monkeypatch.setattr(main, "get_session", broken)
    r = TestClient(main.app).get("/", auth=(USER, PASSWORD))
    assert r.status_code == 200 and "Spend this month: unavailable" in r.text


# --- Spec 0025, CB-5: one thumbnail, used as is - no selector ------------------------------------

def single(**over):
    v = _video()
    v.thumbnail_variants = [{"path": f"{v.id}/thumbnail-1.jpg", "hook": "$4B GONE", "accent_word": "GONE",
                             "layout": "big_number", "design": "big_number", "slot": 4, "made_at": "2026-12-20",
                             "fallback": False, "image_source": "gemini:x", "credit": None}]
    v.thumbnail_selected = 0
    v.thumbnail_path = v.thumbnail_variants[0]["path"]
    for k, val in over.items():
        setattr(v, k, val)
    return v


def test_single_thumbnail_no_selector():
    v = single()
    html = card(v)
    assert _buttons(html) == [] and 'class="thumb-pick"' not in html and f"/review/{v.id}/thumbnail/" not in html
    assert html.count(f'src="/media/{v.id}/thumbnail-1.jpg"') == 1  # shown once, not again below
    assert "design big_number (slot 4 of 5)" in html
    assert f'<a href="/media/{v.id}/thumbnail-1.jpg" download>Download full size</a>' in html
    assert 'alt="Thumbnail (big_number): $4B GONE"' in html
    assert 'class="pill muted">fallback<' not in html


def test_single_thumbnail_marks_a_fallback_and_shows_a_credit():
    v = single()
    v.thumbnail_variants[0].update(fallback=True, design="top_banner", layout="top_banner",
                                   credit="Thumbnail photo: Jane Doe / Wikimedia Commons, CC BY-SA 4.0")
    html = card(v)
    assert 'class="pill muted">fallback<' in html and "design top_banner (slot 4 of 5)" in html
    assert "Jane Doe / Wikimedia Commons" in html
