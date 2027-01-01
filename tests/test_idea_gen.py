"""idea_gen is per-channel: prompt, trusted sources and sub-niches all come
from config/channels/<slug>/. This file used to assert a single hardcoded
NICHE constant and called the helpers with no arguments - it stopped
importing when the multi-channel rollout landed, and nothing caught that
because arq (a container-only dependency) was not installed locally, so
the whole suite failed collection instead of running.
"""

import pytest

from services.idea_gen.generator import _brief_schema, _sub_niche_names, _system_prompt

CHANNELS = ["mind_patterns", "delta_ledger", "line_item"]


@pytest.mark.parametrize("slug", CHANNELS)
def test_system_prompt_carries_the_channels_own_config(slug):
    prompt = _system_prompt(slug)
    assert "credibility_rule" in prompt
    assert "sub_niches" in prompt
    # The two channels ground claims differently and legitimately so:
    # Mind Patterns names specific trusted sources, Delta Ledger names
    # acceptable source *types* (the news it covers is too fresh for a
    # fixed list). What matters is that every channel carries some
    # sourcing rule into the prompt - CLAUDE.md section 2 forbids
    # unanchored claims either way.
    assert "trusted_sources" in prompt or "trusted_source_types" in prompt


@pytest.mark.parametrize("slug", CHANNELS)
def test_brief_schema_requires_all_fields(slug):
    schema = _brief_schema(slug)
    assert set(schema["required"]) == set(schema["properties"].keys())
    assert schema["additionalProperties"] is False
    assert schema["properties"]["sub_niche"]["enum"] == _sub_niche_names(slug)


@pytest.mark.parametrize("slug", CHANNELS)
def test_sub_niche_names_nonempty(slug):
    assert len(_sub_niche_names(slug)) >= 5


def test_channels_do_not_share_a_sub_niche_list():
    """The whole point of per-channel config: Delta Ledger must not be
    handed Mind Patterns' psychology sub-niches."""
    mind = set(_sub_niche_names("mind_patterns"))
    delta = set(_sub_niche_names("delta_ledger"))
    assert mind != delta
    assert not mind & delta, "sub-niches must not overlap between channels"


def test_mind_patterns_keeps_its_psychology_niche():
    assert "depression_psychology" in _sub_niche_names("mind_patterns")


@pytest.mark.parametrize("slug", CHANNELS)
def test_system_prompt_frames_competitor_insights_as_shape_only(slug):
    prompt = _system_prompt(slug)
    assert "competitor_scout" in prompt
    assert "never content" in prompt.lower() or "never given the other video's" in prompt
