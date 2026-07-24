import pytest

from services.originality_gate.checker import (
    LOOKBACK_N,
    PASSED_STATES,
    SIMILARITY_REJECT_THRESHOLD,
    _cosine_similarity,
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
