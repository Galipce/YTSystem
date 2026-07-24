from services.script_gen.generator import _system_prompt


def test_system_prompt_includes_prompt_and_sources():
    prompt = _system_prompt()
    assert "Grounding rules" in prompt
    assert "credibility_rule" in prompt
    assert "originality_gate" in prompt
