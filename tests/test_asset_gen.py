from services.asset_gen.generator import SCENE_SCHEMA, _system_prompt


def test_system_prompt_has_verbatim_and_no_text_rules():
    prompt = _system_prompt("delta_ledger")
    assert "verbatim" in prompt
    assert "shorts_scenes" in prompt


def test_scene_schema_shape():
    assert set(SCENE_SCHEMA["required"]) == {"scenes", "shorts_scenes"}
    assert SCENE_SCHEMA["additionalProperties"] is False
    scene_item = SCENE_SCHEMA["properties"]["scenes"]["items"]
    assert set(scene_item["required"]) == {"narration", "image_prompt", "stock_search_query"}
    shorts_scene_item = SCENE_SCHEMA["properties"]["shorts_scenes"]["items"]
    assert set(shorts_scene_item["required"]) == {"narration", "image_prompt"}
