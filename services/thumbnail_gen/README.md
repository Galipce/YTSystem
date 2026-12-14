# thumbnail_gen

Picks the oldest `ASSEMBLED` video with no `thumbnail_path` yet.

## Three variants (spec 0023)

A long-form video whose idea carries a thumbnail concept (`videos.thumbnail_concept`, set by
idea_gen under `shared/thumbnail_concept.py`'s rules) gets three variants:

1. One Claude request (`prompts/thumbnail_gen/<slug>_v2.md`) returns three variant specs:
   framing, focal-image prompt, hook (≤ 3 words) with its accent word, the names it shows, an
   optional real person, and a fallback (shape / number / chart / claim-vs-reality split).
2. Honesty check: every number and declared name on a variant must appear verbatim in the script.
   A failing spec is asked for once more, then replaced by a fallback variant — the card always
   has three.
3. Focal image: a real person only as a freely licensed Wikimedia Commons photo
   (`shared/commons_client.py`; credit kept with the variant and added to the description), never
   generated; otherwise the image model (`shared/image_client.py`, Gemini, ADR 0024) with the
   channel's `image_style`, the names removed and a guard (no text, logos, real people or
   photo-like scenes). The monthly ledger (`shared/image_spend.py`, US$10) reserves each image's
   price first. Failure, refusal or the cap → a fallback composition, marked `fallback`;
   production always continues (one Telegram message a day while the cap holds).
4. `shared/thumbnail_render.py` sets the hook in the channel's display face
   (`assets/fonts/`, OFL), the accent word in the accent colour, in the channel's three layouts
   (`config/channels/<slug>/look.yaml`), 1280×720, nothing in the bottom-right duration corner.

Writes `thumbnail-1..3.jpg` under `data/media/<video id>/`, `thumbnail_variants`,
`thumbnail_selected = 0` and `thumbnail_path` = variant 1. The owner picks another on the review
card (`POST /review/{id}/thumbnail/{n}`); the uploader sends `thumbnail_path`.

## One thumbnail (videos made before spec 0023)

A video without a concept keeps the old path: Claude (`prompts/thumbnail_gen/<slug>_v1.md`) gives a
short hook and an image prompt; the background is a Kie.ai image when `KIE_API_KEY` is set (empty
in production since spec 0009) or a frame of the video's own footage, with the text burned in by
`burn_text` in the channel's look. No usable scene → `ThumbnailSourceMissing`, the video stays
`ASSEMBLED`.

Does not change `state`. Runs as its own arq worker on the `thumbnail_gen` queue.

Samples for the owner's approval: `scripts/thumbnail_samples.py` (see its docstring).
