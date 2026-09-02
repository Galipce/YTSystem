"""Free models put unquoted values where JSON needs quoted or lowercase ones.

Seen live 2026-09-02 as "Expecting value: line 1 column 12 (char 11)" -
the offset immediately after `{"passes": `. The model had written
Python's True, or a bare `no`. The parse failure sent the whole relevance
check through the entire vision chain; one such check was measured at
473s, against a 20s budget.
"""

import pytest

from shared.llm_client import _loads_lenient


@pytest.mark.parametrize("raw,expected", [
    ('{"passes": True, "reason": "x"}', True),
    ('{"passes": False, "reason": "x"}', False),
    ('{"passes": true, "reason": "x"}', True),
])
def test_python_booleans_are_repaired(raw, expected):
    assert _loads_lenient(raw)["passes"] is expected


def test_bare_words_become_strings_for_the_caller_to_coerce():
    """_as_bool in asset_gen already handles 'no'/'yes' - the parser's job
    is only to stop the document being unparseable."""
    assert _loads_lenient('{"passes": no, "reason": "x"}')["passes"] == "no"


def test_none_becomes_null():
    assert _loads_lenient('{"a": None}')["a"] is None


def test_repairs_reach_inside_arrays():
    assert _loads_lenient('{"a": [True, False, None]}')["a"] == [True, False, None]


def test_prose_inside_a_string_is_never_rewritten():
    """The rule that keeps this safe: "the image shows no people" must
    survive untouched, or the repair corrupts real answers."""
    parsed = _loads_lenient('{"passes": no, "reason": "the image shows no people, None at all"}')

    assert parsed["reason"] == "the image shows no people, None at all"


def test_valid_json_is_untouched():
    """The repair only runs after a normal parse fails, so a well-formed
    reply never goes near it."""
    raw = '{"passes": true, "reason": "True and None appear here"}'

    assert _loads_lenient(raw) == {"passes": True, "reason": "True and None appear here"}


def test_something_genuinely_unparseable_still_raises():
    with pytest.raises(ValueError):
        _loads_lenient("there is no json here at all")
