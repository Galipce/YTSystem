import pytest

from services.originality_gate.checker import (
    CHUNK_WORDS,
    LOOKBACK_N,
    PASSED_STATES,
    SIMILARITY_REJECT_THRESHOLD,
    _cosine_similarity,
    _embed_full_script,
)
from shared.models import VideoState


def test_passed_states_excludes_idea_scripted():
    assert VideoState.IDEA not in PASSED_STATES
    assert VideoState.SCRIPTED not in PASSED_STATES
    assert VideoState.ORIGINALITY_PASSED in PASSED_STATES
    assert VideoState.PUBLISHED in PASSED_STATES


def test_lookback_and_threshold_are_sane():
    assert LOOKBACK_N > 0
    assert 0.0 < SIMILARITY_REJECT_THRESHOLD < 1.0


def test_cosine_similarity_identical_vectors_is_one():
    np = pytest.importorskip("numpy")
    v = np.array([0.1, 0.2, 0.3, 0.4])
    assert _cosine_similarity(v, v) == pytest.approx(1.0)


def test_cosine_similarity_orthogonal_vectors_is_zero():
    np = pytest.importorskip("numpy")
    a = np.array([1.0, 0.0])
    b = np.array([0.0, 1.0])
    assert _cosine_similarity(a, b) == pytest.approx(0.0)


def test_embed_full_script_mean_pools_all_chunks():
    """A naive model.encode(long_script) call silently truncates to
    MiniLM's 256-token (~200 word) limit - this channel's scripts run
    1300-1700 words, so that would only ever embed the opening hook. This
    locks in that the whole document is chunked and pooled instead, using
    a fake model so it doesn't need the real ~90MB embedding model."""
    np = pytest.importorskip("numpy")

    class FakeModel:
        def encode(self, texts, normalize_embeddings=False):
            return np.array([[float(i), float(i)] for i in range(len(texts))])

    word_count = CHUNK_WORDS * 2 + 40  # 3 uneven chunks
    text = " ".join(["word"] * word_count)
    result = _embed_full_script(FakeModel(), text)
    assert result == pytest.approx([1.0, 1.0])  # mean of chunk indices [0, 1, 2]


def test_embed_full_script_handles_short_text_as_one_chunk():
    np = pytest.importorskip("numpy")

    class FakeModel:
        def encode(self, texts, normalize_embeddings=False):
            assert len(texts) == 1
            return np.array([[5.0, 5.0]])

    result = _embed_full_script(FakeModel(), "a short script")
    assert result == pytest.approx([5.0, 5.0])
