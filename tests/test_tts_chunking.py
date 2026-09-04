"""Magpie caps a request at 400 characters and rejects anything longer.

"Input sentence is longer than maximum sequence length: 406 > 400" -
seen live 2026-09-04. The gRPC error propagated straight out of
_synthesize_blocking, so one 406-character narration line killed the
whole asset_gen job and discarded every scene already built with it.
"""

import pytest

from shared.nvidia_tts import MAX_CHARS, _chunks

TWO_SENTENCES = (
    "AMD said Zen 4 would arrive in Q1 2026, and the company repeated that date at its "
    "Investor Day in April. " * 3
)


def test_short_narration_is_one_request():
    assert _chunks("A single short line.") == ["A single short line."]


def test_empty_text_produces_nothing():
    assert _chunks("") == []
    assert _chunks("   ") == []


def test_every_chunk_fits_the_model_limit():
    for chunk in _chunks(TWO_SENTENCES):
        assert len(chunk) <= MAX_CHARS


def test_the_words_all_survive():
    """A split that drops or duplicates words changes what the video
    says - worse than the failure it replaces."""
    chunks = _chunks(TWO_SENTENCES)

    assert " ".join(chunks).split() == TWO_SENTENCES.split()


def test_it_prefers_to_break_between_sentences():
    """So the seam between two synthesised pieces falls where a reader
    would pause anyway."""
    text = ("First sentence here. " * 12) + ("Second one follows. " * 12)

    for chunk in _chunks(text):
        assert chunk.endswith(".") or len(chunk) + 20 > MAX_CHARS


def test_a_single_overlong_sentence_is_still_split():
    """Awkward, but audible speech beats a failed scene."""
    text = "word " * 200   # 1000 chars, no sentence boundary at all

    chunks = _chunks(text)

    assert len(chunks) > 1
    assert all(len(c) <= MAX_CHARS for c in chunks)
    assert " ".join(chunks).split() == text.split()


def test_the_real_failing_length_now_splits():
    """406 characters was the exact line that killed the job."""
    text = "x" * 60 + ". " + "y" * 344

    chunks = _chunks(text)

    assert len(chunks) >= 2
    assert all(len(c) <= MAX_CHARS for c in chunks)
