# Spec 0009 — Thumbnail from the video's own footage when Kie.ai is unavailable (mini)

- Status: In progress
- Mode: lite
- Plan: `specs/plans/0009-plan.md`
- Self-critique: done
- Source: owner request, 2026-12-08 — spec 0008 pilot: `KIE_API_KEY` is empty on the home server
  (owner declines Kie.ai credits for now), thumbnail_gen has no other image source, so every video
  stops at `ASSEMBLED` with no thumbnail and never reaches review.
- Design: none (the text box, font, accent colour and layout are unchanged)
- Supersedes: none (thumbnail_gen has no shipped spec)

## Intent
The owner wants the pipeline to run at zero cost. Today a thumbnail exists only if Kie.ai draws its
background, so with no Kie.ai key no video gets past `ASSEMBLED`. With this change, when Kie.ai is
not configured or fails, thumbnail_gen takes a frame from the video's own licensed stock footage as
the background and burns in the same text box as today. The thumbnail may be less striking than a
generated image; CTR is judged in the weekly report reviews. A second, better source (Gemini image
on the owner's Google Developer Program credits) is a separate decision.

## Changed behavior
- [ ] CB-1 — With `KIE_API_KEY` empty, thumbnail_gen makes no Kie.ai call and builds the thumbnail
  from one frame of the video's first scene whose visual is a video file (`scene_N.mp4` in
  `assets_manifest.scenes`), taken at the middle of that clip; a still-image scene (`.png`/`.jpg`)
  earlier in the list is used as-is instead.
- [ ] CB-2 — With a key set but Kie.ai failing (any error from the request, the task or the image
  download), thumbnail_gen builds the thumbnail the same way as CB-1 instead of failing the job.
- [ ] CB-3 — The fallback thumbnail goes through the same `burn_text` (1280×720, the LLM's
  `thumbnail_text`, bottom-left box in the channel accent colour), is written to the same
  `<video_id>/thumbnail.jpg`, and the video's history records the source, e.g.
  `thumbnail_gen: text='…' source=frame scene_0.mp4 (kie: not configured)`.
- [ ] CB-4 — If no scene has a usable visual (missing manifest, missing file, unreadable frame),
  the job fails with a clear error naming the video and the reason; nothing is written and the
  video stays `ASSEMBLED` (as today when Kie.ai fails).

## Preserved behavior
- [ ] PB-1 — With a key set and Kie.ai answering, the thumbnail is built exactly as today: one
  Kie.ai image (16:9, 1K) as background, same `burn_text`, same path, same chained
  `generate_metadata` enqueue; the history line keeps today's `thumbnail_gen: text=…` start.
- [ ] PB-2 — `burn_text` output is unchanged for the same input image and text (layout, font sizes,
  box position clear of YouTube's duration badge, B-1 two-line wrap).
- [ ] PB-3 — The claim (`ASSEMBLED`, `thumbnail_path IS NULL`), the claim release, and the state
  (`ASSEMBLED` → `ASSEMBLED`) are unchanged; metadata_gen still waits for both thumbnail and
  quality score.

## Out of scope
- Choosing the "best" frame (sharpness, faces, contrast scoring) — first usable scene, middle frame.
- Gemini / Vertex AI image generation (separate decision after the owner checks their credits).
- asset_gen's Shorts images (already fall back to the long-form clip).
- Thumbnail A/B pairs, B-9 (very long text).

## Definition of Done
- [ ] `scripts/check` green
- [ ] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [ ] Criterion ↔ evidence table complete for CB-* **and** PB-* (UI: before/after screenshots, agent-captured, judged at SHIP)
- [ ] Spec moved to `specs/done/` (immutable there)
