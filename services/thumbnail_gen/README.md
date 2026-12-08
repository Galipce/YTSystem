# thumbnail_gen

Picks the oldest `ASSEMBLED` video with no `thumbnail_path` yet, asks
Claude (`prompts/thumbnail_gen/v1.md`) for a short (1-3 word) punchy
on-image hook + an image prompt, generates the background image via
Kie.ai (`shared/kie_client.py`, same `nano-banana-2` model as
`asset_gen`), and burns the text in with Pillow (bold, high-contrast,
stroke outline, auto-shrinks to fit) at YouTube's recommended 1280x720.

Without Kie.ai (spec 0009): when `KIE_API_KEY` is empty, or Kie.ai fails, the background is a
frame of the video's own footage instead — the first scene visual found on disk, a clip's middle
frame (ffmpeg) or a still as-is — with the same text box burned in. The history line says which:
`source=kie`, `source=frame scene_0.mp4 (kie: not configured)` or
`source=frame scene_0.mp4 (kie failed: <error type>)`. No usable scene → the job fails with
`ThumbnailSourceMissing` and the video stays `ASSEMBLED`.

Writes `thumbnail_path` (relative to `data/media/`). Does not change
`state` — thumbnail generation is one input to the not-yet-built
`metadata_gen`/human-review step, not a state-machine milestone itself.

Runs as its own arq worker on the `thumbnail_gen` queue; `scheduler`
enqueues `generate_thumbnail` after `assembler`.

Run locally: `docker compose up thumbnail_gen`
