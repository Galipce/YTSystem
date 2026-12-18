# metadata_gen

Picks the oldest `ASSEMBLED` video that already has a `thumbnail_path`
(i.e. `thumbnail_gen` ran) and no metadata yet. Asks Claude
(`prompts/metadata_gen/v1.md`) for:

- 2 title variants (≤60 chars, keyword-front, genuinely different angles
  — for YouTube's Test & Compare A/B feature)
- a description (first-2-lines-critical hook + grounding source +
  hashtags)
- 10-15 search tags
- 3-6 chapters, each anchored to a real `scene_index` from the video's
  `assets_manifest`

Chapter **timestamps** are never left to the LLM — `metadata_gen` ffprobes
each scene's real audio file and computes true cumulative start times,
so `metadata_chapters` always matches the actual assembled video.

Also sets `contains_synthetic_media = true` (every video this pipeline
produces is TTS + AI-generated imagery — CLAUDE.md section 2's AI
Disclosure requirement), for the future `uploader` service to read when
setting YouTube Studio's "altered or synthetic content" flag.

Advances state straight to `PENDING_REVIEW` — the last automated stage;
nothing else happens between metadata completing and a human needing to
look at it (see `dashboard`'s `/review` page), so there's no separate
`METADATA_READY` resting state.

Runs as its own arq worker on the `metadata_gen` queue; `scheduler`
enqueues `generate_metadata` after `thumbnail_gen`.

Spec 0024: a video with a `search_term` gets prompt v4: both title variants start with the term,
follow neither refused template and do not share their first three words (after the term) with
the channel's last 10 long-form titles (`shared/title_rules.py`, checked as hard breaks: one
rewrite, then rejected). A video made before 0024 keeps prompt v3 and the spec 0013/0017 title rules.

Run locally: `docker compose up metadata_gen`
