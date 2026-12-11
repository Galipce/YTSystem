"""Spec 0019, AC-7 — the channel audit's cross-channel section: an `attention` line for each
element two channels share (voice, thumbnail system, on-screen style, structure, publishing hour)
and none when they share nothing. Read from the channel rows and config/channels/ only."""

import shutil
from pathlib import Path
from types import SimpleNamespace

from scripts import audit_channel
from shared import look as L

REAL = Path(L.ROOT) / "config" / "channels"


def _config(tmp_path, slugs=("mind_patterns", "delta_ledger")):
    for slug in slugs:
        shutil.copytree(REAL / slug, tmp_path / "config" / "channels" / slug)
    return tmp_path


def _edit(root, slug, name, old, new):
    path = root / "config" / "channels" / slug / name
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _channel(slug, voice):
    return SimpleNamespace(slug=slug, tts_voice_id=voice)


def _attention(lines):
    return [(item, detail) for status, item, detail in lines if status == "attention"]


def test_nothing_shared_no_attention(tmp_path):
    root = _config(tmp_path)
    # The real files share the animated subscribe reminder (A-3); a card here makes them share nothing.
    path = root / "config" / "channels" / "delta_ledger" / "look.yaml"
    text = path.read_text(encoding="utf-8")
    start = text.index("  reminder:")
    end = text.index("\n", text.index("clip:", start))
    path.write_text(text[:start] + '  reminder:\n    card: "Subscribe for the next ledger"' + text[end:], encoding="utf-8")

    lines = L.compare_channels(_channel("mind_patterns", "af_heart"), _channel("delta_ledger", "am_michael"), root)
    assert _attention(lines) == []
    assert {item for _, item, _ in lines} == {"voice", "thumbnail system", "on-screen style", "structure",
                                              "publishing hour"}


def test_shared_elements_are_attention(tmp_path):
    root = _config(tmp_path)
    _edit(root, "delta_ledger", "calendar.yaml", "hour: 12", "hour: 19")
    _edit(root, "delta_ledger", "structures.yaml", "id: claim-check", "id: situation-first")
    mp, dl = L.load_look("mind_patterns", root), L.load_look("delta_ledger", root)
    _edit(root, "delta_ledger", "look.yaml", f'box: "{dl.thumbnail.box}"', f'box: "{mp.thumbnail.box}"')

    found = _attention(L.compare_channels(_channel("mind_patterns", "am_michael"),
                                          _channel("delta_ledger", "am_michael"), root))
    items = [item for item, _ in found]
    assert "voice" in items and "publishing hour" in items and "structure" in items
    assert "thumbnail system" in items and "on-screen style" in items  # the shared reminder (A-3)
    assert any("situation-first" in d for i, d in found if i == "structure")
    assert any("19:00" in d for i, d in found if i == "publishing hour")


def test_the_real_channels_share_only_the_reminder(tmp_path):
    lines = L.compare_channels(_channel("mind_patterns", "af_heart"), _channel("delta_ledger", "am_michael"))
    assert _attention(lines) == [("on-screen style", "mind_patterns / delta_ledger: same subscribe reminder")]


def test_audit_prints_the_section_and_counts_it(capsys, tmp_path):
    root = _config(tmp_path)
    channels = [_channel("delta_ledger", "am_michael"), _channel("mind_patterns", "am_michael")]
    count = audit_channel.cross_channel(channels, root)
    out = capsys.readouterr().out
    assert "== cross-channel (spec 0019)" in out
    assert "attention voice: delta_ledger / mind_patterns: same narration voice am_michael" in out
    assert count == out.count("  attention ")
    # One channel: nothing to compare, no section.
    assert audit_channel.cross_channel(channels[:1], root) == 0
    assert "cross-channel" not in capsys.readouterr().out


def test_a_missing_file_is_named_not_fatal(capsys, tmp_path):
    root = _config(tmp_path)
    (root / "config" / "channels" / "delta_ledger" / "structures.yaml").unlink()
    count = audit_channel.cross_channel([_channel("mind_patterns", "a"), _channel("delta_ledger", "b")], root)
    assert count == 1 and "FileNotFoundError" in capsys.readouterr().out
