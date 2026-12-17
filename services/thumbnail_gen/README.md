# thumbnail_gen

Picks the oldest `ASSEMBLED` video with no `thumbnail_path` yet.

## One thumbnail, five designs in rotation (spec 0025)

Since spec 0025 a long-form video with a thumbnail concept gets ONE thumbnail, used as is
(`make_thumbnail`). Each channel has five designs (`look.yaml`: `layouts` = slots 1-3, the 0023
layouts; `experiments` = slots 4-5, two of `big_word`, `full_illustration`, `big_number`,
`before_after`, never shared). `next_design` gives the slot after the channel's last one (newest
`made_at` among its recent one-thumbnail videos; columns-only query) - a fallback never shifts the
order. One Claude request (`prompts/thumbnail_gen/<slug>_v3.md`) asks for the spec of that design;
the checks below apply, plus the design's own (big_number: a number the script writes;
before_after: both sides, 1-2 words). `big_word` and `before_after` request no image. CB-4:
big_number without an honest number → a design-1 spec; full_illustration without an image or
before_after without its sides → design 1's fallback composition with the concept's honest hook;
any other design without an image → its own fallback composition. At most one image per video.
Writes `thumbnail-1.jpg`, `thumbnail_variants` = one entry (+ `design`, `slot`, `made_at`),
`thumbnail_selected = 0`, `thumbnail_path`. The review card shows it without a picker. The
three-variant flow below is how spec 0023 videos were made; they keep their variants.

## Three variants (spec 0023, superseded for new videos by spec 0025)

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
