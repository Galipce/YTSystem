# thumbnail_gen

Picks the oldest `ASSEMBLED` video with no `thumbnail_path` yet, asks
Claude (`prompts/thumbnail_gen/v1.md`) for a short (1-3 word) punchy
on-image hook + an image prompt, generates the background image via
Kie.ai (`shared/kie_client.py`, same `nano-banana-2` model as
`asset_gen`), and burns the text in with Pillow (bold, high-contrast,
stroke outline, auto-shrinks to fit) at YouTube's recommended 1280x720.

Writes `thumbnail_path` (relative to `data/media/`). Does not change
`state` — thumbnail generation is one input to the not-yet-built
`metadata_gen`/human-review step, not a state-machine milestone itself.

Runs as its own arq worker on the `thumbnail_gen` queue; `scheduler`
enqueues `generate_thumbnail` after `assembler`.

Run locally: `docker compose up thumbnail_gen`
