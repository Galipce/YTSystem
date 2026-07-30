# ADR 0017: explicit anti-AI-tell prose style rules in script_gen

**Status:** Accepted
**Date:** 2026-07-30

## Context

Comparing our pipeline against a competitor tool (Sokrat, a YouTube-link
→ "algorithm-friendly Reels script" SaaS) surfaced a real gap: our own
marketing-adjacent goals ("algorithm-friendly," "sounds human, not
AI") were only half-built. The retention/algorithm side is genuinely
backed by real mechanisms (VidPulse's measured hook/retention scores,
`quality_gate`'s hard threshold, `performance_analyzer`'s real-analytics
feedback loop) - unlike Sokrat's unverified claim of the same. But the
"doesn't sound like AI" side had never been addressed anywhere in
`prompts/script_gen/v1.md` - nothing in the prompt told the model to
avoid the well-known sentence-level tells that make LLM prose
recognizable regardless of how good the ideas/structure are.

## Decision

- New "Prose style (non-negotiable)" section in `prompts/script_gen/v1.md`,
  placed before "Structure" since it's a cross-cutting constraint:
  - Aggressive sentence-length variance (bans the metronomic evenness
    that's the most recognizable AI-writing tell).
  - No clean, grammatically-matched rule-of-three lists.
  - An explicit ban list of the highest-frequency LLM tell words/phrases
    ("it's not just X, it's Y," "delve," "tapestry," "moreover," etc.).
  - No repeated sentence-opener patterns (three gerund-led sentences in a
    row, etc.).
  - Endings that land slightly off-balance rather than a symmetric,
    over-resolved wrap-up (reinforces the existing closing-energy rule
    from ADR 0015, now framed as both a pacing *and* a prose-authenticity
    issue).
  - Sparing use of short fragments as punctuation, not a repeated tic.
  - Second-person, one specific listener - not narrating at a crowd.

## Consequences

- No mechanical way to verify this is working yet (no AI-detection
  scoring in the pipeline) - the real test is qualitative, watching
  actual generated scripts, and eventually VidPulse's `hook`/`clarity`
  sub-scores and `score_notes` reasoning as a proxy signal over time.
- This is prompt-only - no code/schema change, so no test beyond the
  existing `test_system_prompt_includes_prompt_and_sources` (unaffected,
  still passes since it only checks for unrelated anchor strings).
- Sets up the next real step per the user's stated plan: once this
  in-house pipeline demonstrably produces good hooks/scripts, generalize
  it into a tool that takes *any* YouTube link (not just our own
  `idea_gen` briefs) - extract transcript, then run the equivalent of
  `asset_gen`'s scene-breakdown/shot-direction layer over it, which is
  exactly the production-planning step Sokrat's "Reels scenario" output
  skips entirely (confirmed by inspecting a real Sokrat output against
  its source video - it's a translated/rewritten transcript, no shot
  list, camera/lighting direction, or pacing beats).
