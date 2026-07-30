from services.idea_gen.generator import NICHE, _brief_schema, _sub_niche_names, _system_prompt


def test_system_prompt_includes_prompt_and_sources():
    prompt = _system_prompt()
    assert "psychology_behavior_daily" in prompt
    assert "credibility_rule" in prompt
    assert "trusted_sources" in prompt
    assert "sub_niches" in prompt


def test_brief_schema_requires_all_fields():
    schema = _brief_schema()
    required = set(schema["required"])
    assert required == set(schema["properties"].keys())
    assert schema["additionalProperties"] is False
    assert schema["properties"]["sub_niche"]["enum"] == _sub_niche_names()


def test_sub_niche_names_nonempty():
    names = _sub_niche_names()
    assert len(names) >= 5
    assert "depression_psychology" in names


def test_niche_constant():
    assert NICHE == "psychology_behavior_daily"


def test_system_prompt_frames_competitor_insights_as_shape_only():
    prompt = _system_prompt()
    assert "competitor_scout" in prompt
    assert "never content" in prompt.lower() or "never given the other video's" in prompt
