# asset_gen

Picks the oldest `ORIGINALITY_PASSED` video and turns its script into real
media: asks Claude (`prompts/asset_gen/v1.md`) to split the script into
scenes (verbatim narration slice + an image prompt per scene) AND, the
same way, split the `shorts_segment` into its own `shorts_scenes` list —
the Shorts cut is never a single static image held under narration for
its whole duration (found for real, 2026-08-25, that reads as templated
production and got a live video pulled). For each scene (long-form and
Shorts alike) generates:

- one image via Kie.ai (`shared/kie_client.py`, `nano-banana-2`, 16:9 for
  long-form scenes, 9:16 for Shorts scenes)
- one narration clip via ElevenLabs (`shared/tts_client.py`, voice_id in
  `config/models.yaml`'s `voice_generation`)

Files land at `data/media/<video_id>/` (scene_0.png/mp3, scene_1.png/mp3,
..., shorts_0.png/mp3, shorts_1.png/mp3, ...); the `assets_manifest` JSON
column records the mapping. State moves to `ASSETS_READY` — `assembler`
renders the actual mp4s from these files next (concatenating per-scene
clips for both the long-form video and the Shorts cut).

On a channel with `config/channels/<slug>/scenes.yaml`, `drawn.py` first has Claude draw a few scenes with
code (spec 0032; rendered by `services/scene_render`); every other scene is sourced as above.

Runs as its own arq worker on the `asset_gen` queue; `scheduler` enqueues
`generate_assets` after `originality_gate`.

Run locally: `docker compose up asset_gen`
