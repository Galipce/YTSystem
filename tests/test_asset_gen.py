from services.asset_gen.generator import SCENE_SCHEMA, VOICE_ID, _system_prompt


def test_system_prompt_has_verbatim_and_no_text_rules():
    prompt = _system_prompt()
    assert "verbatim" in prompt
    assert "shorts_image_prompt" in prompt


def test_scene_schema_shape():
    assert set(SCENE_SCHEMA["required"]) == {"scenes", "shorts_image_prompt"}
    assert SCENE_SCHEMA["additionalProperties"] is False
    scene_item = SCENE_SCHEMA["properties"]["scenes"]["items"]
    assert set(scene_item["required"]) == {"narration", "image_prompt", "stock_search_query"}


def test_voice_id_is_set():
    assert VOICE_ID
