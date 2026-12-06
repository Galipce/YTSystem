# ADR 0006: Still-image + ffmpeg pan/zoom assembly, no motion-video model

**Status:** Accepted
**Date:** 2026-07-24

## Context

User asked to actually see and watch a produced video, not just script text.
`config/models.yaml`'s `video_generation` is intentionally empty — the
chosen visual style for `psychology_behavior_daily` is still-image +
pan/zoom (Psych2Go/Kurzgesagt-style), not generated motion clips, so no
new video-generation provider/key is needed for this.

## Decision

- **asset_gen**: asks Claude to split a script into 4-8 scenes (verbatim
  narration slice + an image prompt each — concatenating all slices must
  reproduce the script exactly, so `assembler` never has to re-derive
  timing from text). One Kie.ai image (16:9) + one ElevenLabs narration
  clip (voice_id in `config/models.yaml`) per scene, plus a dedicated 9:16
  image/clip pair for the `shorts_segment`. Files land under
  `data/media/<video_id>/`; `assets_manifest` (new JSON column) records
  the mapping.
- **assembler**: ffmpeg `zoompan` filter turns each scene image into a
  clip matching its own audio's duration (Ken-Burns pan/zoom, not a
  static image), concatenated (concat demuxer) into `video.mp4`; the
  Shorts image/audio pair renders directly as `shorts.mp4`. New
  `video_path`/`shorts_video_path` columns record the results.
- The existing `report_data` docker volume (previously bulletin-only) is
  now mounted into `asset_gen`, `assembler`, and `dashboard` too, so media
  files are visible across all three without a second named volume.
- Dashboard gets a `/videos` page (+ `/api/videos`) serving these files
  under a new `/media` static mount, for human viewing/review ahead of
  the not-yet-built approve/reject gate.

## Consequences

- No new AI provider/key added (image+TTS+LLM already validated); `pip`
  footprint for these two services stays light (ffmpeg comes from `apt`
  in `assembler`'s Dockerfile only).
- Per-scene image/audio generation cost scales with scene count (~5-8
  Kie.ai calls + ElevenLabs calls per video) — acceptable at daily-video
  volume, revisit if/when Shorts get produced separately from long-form.
- If a run fails partway (e.g. one Kie.ai task times out), the video
  stays in its current state and the whole step retries next run — no
  partial-completion tracking within a single asset_gen/assembler pass
  for this MVP.
