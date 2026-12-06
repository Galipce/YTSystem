# ADR 0015: production improvements from real VidPulse findings + quality_gate threshold revision

**Status:** Accepted
**Date:** 2026-07-28

## Context

ADR 0013 set `quality_gate`'s threshold at 65.0 as "a heuristic... revisit
once more real scores accumulate." By 2026-07-28, 4 real Pulse Score
analyses exist: our own loss-aversion video (80.1) and three reference
videos the user tested manually via the dashboard's `/vidpulse` page
(86.8, 85.1, 72.2). Separately, the user asked to actually implement the
asset_gen/script_gen/assembler production fixes the original 80.1
analysis recommended, which had only been listed as a punch-list item,
never built.

## Decision

### Threshold revision

- `vidpulse_score_threshold`: 65.0 → **70.0**, aligned with CLAUDE.md
  section 5.2's own established ≥70 pilot-quality convention (already
  used for `niche_analyzer`'s pass/fail bar) rather than an independent
  number. All 4 real samples (72.2-86.8) still clear it.
- New `vidpulse_hook_score_floor` (55.0): a **second, independent** gate
  on `hook_score` specifically. Hook is only 30% of the Pulse Score
  composite, so a weak hook could in principle hide behind strong
  retention/rhythm/audio/SEO and still clear the aggregate bar - but hook
  is CLAUDE.md's single most emphasized retention lever. Real observed
  `hook_score` across the 4 samples was 62-72; 55 sits below that range
  with margin, so it only catches a genuinely weak hook, not normal
  variation.
- `quality_gate` now fails a video if *either* check fails, and records
  which one in the state-transition reason.

### Production improvements (from the real 80.1 analysis's findings)

- **LUFS normalization** (`services/assembler/renderer.py`): the real
  analysis measured this channel's audio at **-22.91 LUFS** integrated -
  notably quieter than a competitive YouTube target. Added
  `_normalize_loudness` (single-pass ffmpeg `loudnorm`, target -14 LUFS /
  -1 dBTP / 11 LRA) applied to both the final long-form video and the
  Shorts clip, after concat/CTA overlay.
- **Abstract-moment visual rule** (`prompts/asset_gen/v1.md`): the
  analysis flagged a real retention-risk region where narration shifted
  from a concrete setup into abstract framing "over an unchanging
  visual." Added an explicit rule: that shift must itself start a new
  scene with a visibly different image.
- **Distinct-visual-per-example rule** (`prompts/asset_gen/v1.md`): the
  analysis flagged a run of listed real-world examples sharing one
  illustration as reading like "monotony." Added a rule: each listed
  example gets its own distinct `image_prompt`.
- **Closing-energy-visual rule** (`prompts/asset_gen/v1.md` +
  `prompts/script_gen/v1.md`): the analysis flagged the closing moments
  as "losing energy before the final line." Added rules on both sides:
  the final scene needs its own strong, purposeful image, and the
  script's final line needs to land as a genuine high point, not a
  trailing summary.
- **Callback-compression rule** (`prompts/script_gen/v1.md`): the
  analysis flagged a callback that "re-treads the opening math" as the
  single highest-risk moment late in the video. Added a rule: a callback
  must compress into one sentence leading with a new detail/punchline,
  never fully re-explain the earlier setup.

All five are grounded directly in quoted findings from the real analysis
(see the analysis's `llm_report_json`, video `6ee8eeac-...`/analysis
`6ce86a2a-...`) - none are invented or generic best-practice guesses.

## Consequences

- These prompt/pipeline changes affect the *next* video assembled from
  here on - no existing video is retroactively reprocessed.
- The hook floor is a genuinely new failure mode: a video could now be
  rejected on hook alone even with an otherwise strong aggregate score.
  Worth watching once more real videos clear `quality_gate` - if the hook
  floor turns out to reject videos that are actually fine, it's the
  easier of the two numbers to loosen (single sub-score, not the
  composite weighting).
- Still only one same-pipeline real sample (80.1) exists; the 3 reference
  scores are from videos this pipeline didn't produce. Revisit again once
  several *of this channel's own* videos have real Pulse Scores.
