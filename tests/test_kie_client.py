from shared.kie_client import DEFAULT_IMAGE_MODEL, KieClient


def test_client_constructs_with_default_key():
    client = KieClient(api_key="test-key")
    assert client._api_key == "test-key"


def test_default_model_is_nano_banana_pro():
    assert DEFAULT_IMAGE_MODEL == "nano-banana-pro"


# No automated real-generation test here: each call costs real Kie.ai
# credits (~18/image). Verified manually this session — see
# config/models.yaml's image_generation notes.
