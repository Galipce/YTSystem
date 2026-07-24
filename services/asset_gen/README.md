# asset_gen

Picks the oldest `ORIGINALITY_PASSED` video and turns its script into real
media: asks Claude (`prompts/asset_gen/v1.md`) to split the script into
4-8 scenes (verbatim narration slice + an image prompt per scene, plus one
image prompt for the `shorts_segment`), then for each scene generates:

- one image via Kie.ai (`shared/kie_client.py`, `nano-banana-2`, 16:9)
- one narration clip via ElevenLabs (`shared/tts_client.py`, voice_id in
  `config/models.yaml`'s `voice_generation`)

...plus a dedicated 9:16 image + narration clip for the Shorts cut.

Files land at `data/media/<video_id>/` (scene_0.png/mp3, scene_1.png/mp3,
..., shorts.png/mp3); the `assets_manifest` JSON column records the
mapping. State moves to `ASSETS_READY` — `assembler` renders the actual
mp4s from these files next.

Runs as its own arq worker on the `asset_gen` queue; `scheduler` enqueues
`generate_assets` after `originality_gate`.

Run locally: `docker compose up asset_gen`
