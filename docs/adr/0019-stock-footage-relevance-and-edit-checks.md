# ADR 0019: Stock footage sourcing + relevance/edit validation, script substance floor

**Status:** Accepted
**Date:** 2026-08-04

## Context

Session research (web search, see chat transcript) confirmed YouTube's
2026 "Inauthentic Content Policy" enforcement is real and specific: a new
detector (S-CTS) terminated 130K channels/50K clusters over 6 months by
identifying templated, scripted-narrative patterns and non-human
publishing cadence - not by penalizing AI use itself. Multiple
independent 2026 creator-guide sources converge on the same two concrete
markers of what gets flagged: (1) videos where more than roughly half the
runtime is unedited AI-generated/stock visuals with no original
commentary ("AI-narrated slideshow"), and (2) zero-human-editorial-
decision pipelines (script→TTS→assembly→upload with nothing in between).

Our pipeline, as of this session's start, was exactly this shape:
`asset_gen` generated **100% Kie.ai AI images** per scene, `script_gen`
produced fact-narration without a required distinct angle, and the only
human touch was a one-click PENDING_REVIEW approve/reject. Independently
of the policy risk, this session also found and fixed a real production
bug (arq's default 300s job timeout silently killing every `asset_gen`
run) - the pipeline had produced almost no output at all, so this
redesign lands before real volume exists, not as a retrofit.

## Decision

- **Stock-first visual sourcing** (`asset_gen`): each scene tries a real
  royalty-free Pixabay video, then image, before falling back to Kie.ai
  AI generation. A new vision-LLM relevance check (Claude, via a new
  `LLMClient.generate_json_vision`) validates each stock candidate
  against the scene's narration before it's accepted - a topically
  loose "stock footage" match doesn't pass. `config/models.yaml`'s
  `stock_footage`/`content_relevance_check` entries record the choice.
- **Assembler computes `Video.ai_visual_ratio`** (share of runtime that's
  still AI-generated, not stock) since it already knows every scene's
  exact rendered duration - the natural place, avoiding a second
  duration-computation pass elsewhere.
- **`quality_gate` gains two more gate dimensions** alongside the
  existing VidPulse Pulse Score/hook-score bars: an `ai_visual_ratio_max`
  ceiling (default 0.5, a heuristic from this session's research, not an
  official YouTube number - see `shared/config.py`), and an
  edit-coherence vision-LLM check over ~8 frames assembler samples from
  the finished cut (does the edit hang together, or read as generic/
  mismatched/templated).
- **`script_gen` requires a committed `unique_angle`** (comparison,
  counter-intuitive contrast, or concrete practical takeaway) as a
  required schema field written *before* the script itself, not just a
  prose suggestion - forces genuine substance structurally.
- Architecture: no new microservices or `VideoState` values. The
  relevance check is embedded in `asset_gen`'s existing per-scene loop
  (explicit user decision this session - it's a synchronous per-candidate
  decision, not a pipeline-stage boundary; splitting it into its own
  queue/service would add round-trip complexity for no benefit). The
  edit-coherence check extends `quality_gate`'s existing job rather than
  becoming a new stage, since it's one more dimension of "does this
  ASSEMBLED video pass," not a new state transition.

## Consequences

- `asset_gen` now makes up to `2 x 3` extra vision-LLM calls per scene
  (video candidates, then image candidates, up to 3 each) before falling
  back to AI generation - real added latency and Anthropic API cost per
  video, on top of the increased `job_timeout=5700` this session already
  set for exactly this kind of longer-running job.
- Real stock footage means real per-scene provenance (`pixabay_id`,
  `page_url` in `assets_manifest`) worth keeping even though Pixabay's
  Content License doesn't strictly require attribution - cheap insurance,
  and resolves the open question below either way if it's ever needed.
- **Explicitly out of scope**: `originality_gate` still only checks raw
  script-text embedding similarity, not structural/format similarity
  (scene count, pacing skeleton, narrative shape) - a real gap surfaced
  by the same research (S-CTS specifically targets templated *structure*,
  not just repeated wording), but scoped out of this change; worth a
  follow-up ADR.
- **Explicitly untouched**: `PRIVACY_STATUS = "unlisted"` in
  `services/uploader/generator.py` (existing explicit user direction),
  and phone verification / OAuth publishing status (deferred by the user
  this session, unrelated to this change).

## Open question

Pixabay's Content License page states no attribution is legally
required for commercial use; at least one third-party API-integration
guide claims the API *Terms of Use* separately expect attribution next
to displayed images. Not resolved here - see `docs/open-questions.md`.
