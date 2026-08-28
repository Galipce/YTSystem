import pytest

from services.metadata_gen.generator import METADATA_SCHEMA, _scene_start_times, _system_prompt


@pytest.mark.parametrize("slug", ["mind_patterns", "delta_ledger"])
def test_system_prompt_includes_prompt_and_sources(slug):
    prompt = _system_prompt(slug)
    assert "title_variants" in prompt
    assert "credibility_rule" in prompt
    assert "chapters" in prompt


def test_metadata_schema_requires_all_fields():
    assert set(METADATA_SCHEMA["required"]) == set(METADATA_SCHEMA["properties"].keys())
    assert METADATA_SCHEMA["additionalProperties"] is False
    chapter_item = METADATA_SCHEMA["properties"]["chapters"]["items"]
    assert set(chapter_item["required"]) == {"scene_index", "label"}


@pytest.mark.asyncio
async def test_scene_start_times_are_real_cumulative_durations(tmp_path, monkeypatch):
    durations = {"a.mp3": 5.0, "b.mp3": 3.0, "c.mp3": 7.0}

    async def fake_ffprobe_duration(path):
        return durations[path.name]

    monkeypatch.setattr("services.metadata_gen.generator._ffprobe_duration", fake_ffprobe_duration)

    scenes = [{"audio": "a.mp3"}, {"audio": "b.mp3"}, {"audio": "c.mp3"}]
    starts = await _scene_start_times(tmp_path, scenes)

    assert starts == [0.0, 5.0, 8.0]
