import pytest

from services.script_gen.generator import SCRIPT_SCHEMA, _system_prompt


@pytest.mark.parametrize("slug", ["mind_patterns", "delta_ledger"])
def test_system_prompt_includes_prompt_and_sources(slug):
    prompt = _system_prompt(slug)
    assert "Grounding rules" in prompt
    assert "credibility_rule" in prompt
    assert "originality_gate" in prompt
    assert "Shorts" in prompt


def test_script_schema_requires_script_and_shorts_segment():
    assert set(SCRIPT_SCHEMA["required"]) == {"unique_angle", "script", "shorts_segment", "cta_line"}
    assert SCRIPT_SCHEMA["additionalProperties"] is False
