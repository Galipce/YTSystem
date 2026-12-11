"""Spec 0019, AC-6 and AC-8 — the owner's note at review: a filled note goes into the long-form
description (a Short's description is unchanged) and is checked like every other description
line; an empty note changes nothing; over 200 characters it is refused with the limit named and
nothing is saved; a note that blocks shows its reason on the card; a video without a note is
unchanged. The dashboard runs on a fake session; the page renders from the real template."""

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

import dashboard.app.main as main
from shared import youtube_metadata as ym
from shared.config import settings
from shared.models import Video, VideoState
from tests.test_youtube_metadata import video as metadata_video

USER = "operator"
PASSWORD = "s3cret-Passw0rd-for-tests-xyz"
NOTE = "Thanks to everyone who asked for this one."


def with_note(**over):
    return metadata_video(owner_note=over.pop("owner_note", None), **over)


# --- What YouTube receives ---------------------------------------------------------------------

def test_note_in_long_description_and_validated():
    plain, noted = with_note(), with_note(owner_note=NOTE)
    assert ym.long_description(noted) == f"{ym.long_description(plain)}\n\n{NOTE}"
    assert ym.short_description(noted, "X" * 11) == ym.short_description(plain, "X" * 11)  # plan R-3
    stored = ym.validate(plain)
    noted.metadata_validation = stored
    result = ym.with_note(noted)
    assert result == {**stored, "checked_at": result["checked_at"]}
    assert result["status"] == "passed"


def test_note_stays_above_the_sources_block():
    from shared.actors import SOURCES_HEADER

    block = f"{SOURCES_HEADER}\n- Nvidia, FY2026 Q3 10-Q"
    v = with_note(owner_note=NOTE, metadata_description=f"Body text.\n\n{block}", sources=["Nvidia, FY2026 Q3 10-Q"],
                  metadata_chapters=None)
    assert ym.long_description(v) == f"Body text.\n\n{NOTE}\n\n{block}"


def test_empty_note_changes_nothing():
    plain = with_note()
    for empty in (None, "", "   "):
        assert ym.long_description(with_note(owner_note=empty)) == ym.long_description(plain)


def test_video_without_note_unchanged():
    # A video made before spec 0019 has no owner_note attribute at all.
    old = metadata_video()
    assert not hasattr(old, "owner_note")
    assert ym.long_description(old) == ym.long_description(with_note())
    # Never validated (before spec 0008): a note leaves it unvalidated, the uploader checks the limits.
    v = with_note(owner_note=NOTE, metadata_validation=None)
    assert ym.with_note(v) is None


def test_note_breaks_are_its_own_and_replaced():
    stored = ym.validate(with_note())
    v = with_note(owner_note="<b>bold</b>", metadata_validation=stored)
    blocked = ym.with_note(v)
    assert blocked["status"] == "blocked" and blocked["note_hard"] and blocked["hard"] == blocked["note_hard"]
    assert any("<" in h or "forbidden" in h.lower() for h in blocked["note_hard"])
    # A fixed note replaces its own breaks; what metadata_gen found is never touched.
    v.metadata_validation, v.owner_note = blocked, NOTE
    fixed = ym.with_note(v)
    assert fixed["status"] == "passed" and "note_hard" not in fixed and fixed["hard"] == []


# --- The dashboard -----------------------------------------------------------------------------

class _FakeSession:
    def __init__(self, video):
        self.video, self.added, self.commits = video, [], 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, model, key):
        return self.video

    def add(self, row):
        self.added.append(row)

    async def commit(self):
        self.commits += 1


def _video(**over):
    fields = vars(metadata_video())
    fields.pop("localizations")
    v = Video(id=uuid.uuid4(), channel="mind_patterns", channel_id=uuid.uuid4(), niche="n",
              state=VideoState.PENDING_REVIEW, created_at=datetime(2026, 12, 11, tzinfo=timezone.utc), **fields)
    v.metadata_validation = ym.validate(v)
    for k, val in over.items():
        setattr(v, k, val)
    return v


@pytest.fixture
def dash(monkeypatch):
    monkeypatch.setattr(settings, "dashboard_username", USER)
    monkeypatch.setattr(settings, "dashboard_password", PASSWORD)
    state = SimpleNamespace(session=_FakeSession(_video()))

    async def channel(session, channel_id):
        return SimpleNamespace(slug="mind_patterns")

    # The stored validation names no concept and no "0017" topic: the note is checked on the
    # limits alone (shared/stored_rules.py).
    monkeypatch.setattr(main, "get_session", lambda: state.session)
    monkeypatch.setattr(main, "get_channel", channel)

    def call(path, data=None):
        client = TestClient(main.app, raise_server_exceptions=True)
        r = client.post(f"/review/{state.session.video.id}/{path}", data=data, auth=(USER, PASSWORD),
                        follow_redirects=False)
        assert r.status_code == 303
        return parse_qs(urlsplit(r.headers["location"]).query)

    state.post = lambda note: call("note", {"note": note})
    state.approve = lambda: call("approve")
    return state


def _card(video, **context):
    template = main.templates.get_template("review.html")
    return template.render(videos=[video], channels=[], channel_filter=None, note_max=ym.NOTE_MAX,
                           note_for=context.get("note_for"), note_error=context.get("note_error"))


def test_note_saved_and_shown(dash):
    query = dash.post(f"  {NOTE}  ")
    v = dash.session.video
    assert query == {} and v.owner_note == NOTE and dash.session.commits == 1
    assert v.metadata_validation["status"] == "passed"
    assert "note saved" in dash.session.added[0].reason
    assert f"Saved note: {NOTE}" in _card(v)


def test_over_200_refused_nothing_saved(dash):
    before = dict(dash.session.video.metadata_validation)
    query = dash.post("x" * 201)
    v = dash.session.video
    assert v.owner_note is None and dash.session.commits == 0 and v.metadata_validation == before
    assert query["note_error"] == ["Note not saved: 201 characters, the limit is 200."]
    card = _card(v, note_for=query["note_for"][0], note_error=query["note_error"][0])
    assert "the limit is 200" in card
    # Exactly 200 is accepted.
    dash.post("y" * 200)
    assert dash.session.video.owner_note == "y" * 200


def test_blocking_note_shows_reason(dash):
    dash.post("See <this> link")
    v = dash.session.video
    assert v.metadata_validation["status"] == "blocked"
    card = _card(v)
    assert "Metadata: blocked" in card and "Blocked by the note: description:" in card
    # Clearing it restores the result metadata_gen found.
    dash.post("")
    assert v.owner_note is None and v.metadata_validation["status"] == "passed"
    assert "cleared" in dash.session.added[-1].reason


def test_blocking_note_cannot_be_approved(dash):
    # Review r1, L-1: approved, a video blocked by its note would sit blocked with the note no
    # longer editable - Approve is refused until the note is fixed or cleared.
    dash.post("See <this> link")
    v = dash.session.video
    assert "Fix or clear the note before approving" in _card(v)
    assert "a fixed version needs a new generation" not in _card(v)
    query = dash.approve()
    assert v.state == VideoState.PENDING_REVIEW
    assert query["note_error"] == ["Not approved: your note blocks the upload. Fix or clear the note first."]
    dash.post("Thanks for watching.")
    dash.approve()
    assert v.state == VideoState.APPROVED


def test_blocked_without_the_note_keeps_its_hint_and_approve(dash):
    # A block metadata_gen found (not the note) keeps spec 0008's behaviour.
    v = dash.session.video
    v.metadata_validation = {**v.metadata_validation, "status": "blocked", "hard": ["tags: 510 > 500 characters"]}
    assert "a fixed version needs a new generation" in _card(v)
    dash.approve()
    assert v.state == VideoState.APPROVED


def test_note_hashtags_are_counted():
    # Review r1, L-2: the description carries 3 hashtags; a note with 3 more makes 6 (> 5).
    stored = ym.validate(with_note())
    v = with_note(owner_note="#ad #win #free", metadata_validation=stored)
    result = ym.with_note(v)
    assert result["status"] == "warnings"
    assert result["note_warnings"] == ["description: 6 hashtags, expected 3-5"]
    v.metadata_validation, v.owner_note = result, "One more: #mindpatterns"
    assert ym.with_note(v)["status"] == "passed"
