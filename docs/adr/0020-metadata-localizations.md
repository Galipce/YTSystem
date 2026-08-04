# ADR 0020: YouTube native metadata localizations (title/description, 18 languages)

**Status:** Accepted
**Date:** 2026-08-04

## Context

User request: translate titles (and, since YouTube's localization API
requires both, description too) into additional languages and attach
them to the upload. This is distinct from CLAUDE.md section 6's stated
priority-1 multi-language approach (multi-audio-track dubbing on a
single video) - that's audio, unbuilt, and a much bigger lift (TTS per
language, re-assembly). Localizations are YouTube's native
`videos.localizations` field: per-language **text** (title +
description) a viewer sees when their YouTube UI language matches,
while the video/audio itself is unchanged. Cheap to add (one more LLM
call + one more API call) and immediately useful for search/discovery
in non-English UIs even before dubbed audio exists.

## Decision

- `metadata_gen` gets a second LLM call (`_generate_localizations`,
  `prompts/metadata_gen/localization_v1.md`) that localizes (not
  literally translates - same "adapt idiom/culture" principle CLAUDE.md
  section 6 already states for dubbed-audio localization) the chosen
  title (`title_variants[0]`, matching what `uploader` actually uses)
  and description into `LOCALIZATION_LANGUAGES` - 18 codes spanning
  YouTube's largest non-English markets / `config/rpm-benchmarks.yaml`'s
  top-RPM geos: es, pt, hi, id, ja, ko, de, fr, it, ru, tr, ar, vi, th,
  pl, nl, zh-Hans, tl.
- **Best-effort, not a gate**: wrapped in try/except - a translation
  failure logs a warning and the video still reaches `PENDING_REVIEW`
  with `Video.localizations = None`, same fail-open philosophy as this
  session's other resilience fixes (asset_gen's relevance-check/download
  wrappers). Localizations are a nice-to-have layer on top of an
  already-complete video, not a correctness requirement.
- New `Video.localizations` JSON column (`{langCode: {title,
  description}}`, alembic 0016).
- `shared/youtube_client.py` gains `update_video_localizations()`
  (`videos.update(part=localizations)`, 50 quota units per YouTube's
  docs). `uploader` calls it right after the (also best-effort) thumbnail
  set, same tolerant try/except pattern - a failure here doesn't affect
  `UPLOADED` state, the video just ships with English-only metadata
  until retried.

## Consequences

- +1 LLM call per video (metadata_gen) and +50 quota units per upload
  (well inside the 10,000/day budget alongside `COST_VIDEOS_INSERT`'s
  1600).
- No dashboard UI for viewing/editing localizations was added - out of
  scope for this request (translate + attach only).
- If a specific language ends up mistranslated/wrong in practice, fix is
  a prompt change (`localization_v1.md`) or dropping that code from
  `LOCALIZATION_LANGUAGES`, not a schema change.
