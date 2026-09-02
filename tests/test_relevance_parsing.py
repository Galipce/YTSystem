"""Free vision models answer a boolean field with whatever they feel like.

Measured against one image on 2026-09-02, same model, three prompt
placements: 'true', 'Yes', and a proper Python False all came back.
Python treats every non-empty string as true, so a model answering
"false" would have had its rejection read as an acceptance - and the
mismatched stock it was rejecting would have shipped.
"""

import inspect

import pytest

from services.asset_gen.generator import _as_bool
from shared.llm_client import LLMClient


@pytest.mark.parametrize("value", [True, "true", "True", " TRUE ", "yes", "Yes", "1", "passes"])
def test_affirmatives_are_true(value):
    assert _as_bool(value) is True


@pytest.mark.parametrize("value", [False, "false", "False", "no", "No", "0", "", None])
def test_everything_else_is_false(value):
    """Including the string "false", which is the one that mattered."""
    assert _as_bool(value) is False


def test_an_unrecognised_answer_rejects_rather_than_accepts():
    """The check's existing bias: a wrongly-rejected candidate costs one
    AI image, a wrongly-accepted one costs a visual that contradicts the
    narration."""
    assert _as_bool("maybe") is False
    assert _as_bool({"unexpected": "shape"}) is False


def test_the_json_instruction_rides_on_the_user_turn():
    """In the system prompt the 11b answers in prose every time - the
    failure that had it written off as unusable. On the user turn, behind
    the same channel bar as system, it returns parseable JSON in 1.5-8.8s.

    That prose was also the latency: it fails _loads_lenient, which sends
    the call on to the 90b (45-170s) and then two 402s."""
    source = inspect.getsource(LLMClient._generate_json_vision_direct)

    assert "prompt=prompt + self._compact_json_reminder(schema)" in source
    assert 'system=system or ""' in source
