from services.idea_gen.generator import BRIEF_SCHEMA, NICHE, _system_prompt


def test_system_prompt_includes_prompt_and_sources():
    prompt = _system_prompt()
    assert "psychology_behavior_daily" in prompt
    assert "credibility_rule" in prompt
    assert "trusted_sources" in prompt


def test_brief_schema_requires_all_fields():
    required = set(BRIEF_SCHEMA["required"])
    assert required == set(BRIEF_SCHEMA["properties"].keys())
    assert BRIEF_SCHEMA["additionalProperties"] is False


def test_niche_constant():
    assert NICHE == "psychology_behavior_daily"
