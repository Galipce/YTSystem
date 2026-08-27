"""The free routed models are asked for one fenced ```json block and
nothing else, and they do not always comply. Parsing the whole reply then
fails on whatever prose they wrapped it in - which is how quality_gate's
edit-coherence check disabled itself for a full run on 2026-08-28
("Extra data: line 1 column 5", "Expecting value: line 1 column 1") even
though the model had answered correctly every time.
"""

import json

import pytest

from shared.llm_client import _loads_lenient


@pytest.mark.parametrize(
    "label, text, expected",
    [
        ("fenced block", '```json\n{"passes": true, "reason": "ok"}\n```', True),
        ("bare object", '{"passes": false, "reason": "mismatch"}', False),
        ("leading prose", 'Here is my judgment:\n{"passes": true, "reason": "coherent"}', True),
        ("trailing prose", '{"passes": false, "reason": "bad"}\n\nLet me know if you need more.', False),
        ("prose both sides", 'Sure!\n{"passes": true, "reason": "fine"}\nHope that helps.', True),
    ],
)
def test_extracts_the_object_whatever_surrounds_it(label, text, expected):
    result = _loads_lenient(text)
    assert set(result) == {"passes", "reason"}, label
    assert result["passes"] is expected, label


@pytest.mark.parametrize(
    "label, text",
    [
        ("empty response", ""),
        ("refusal, no JSON at all", "I cannot analyze this image."),
    ],
)
def test_a_reply_with_no_json_still_raises(label, text):
    # Not a formatting quirk to paper over: there is no answer in here, and
    # the caller's retry/fail-open path is the right thing to reach.
    with pytest.raises(json.JSONDecodeError):
        _loads_lenient(text)
