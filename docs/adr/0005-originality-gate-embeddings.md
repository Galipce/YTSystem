# ADR 0005: originality_gate uses local sentence-transformer embeddings

**Status:** Accepted
**Date:** 2026-07-24

## Context

CLAUDE.md section 2 requires an `originality_score` computed via embedding
similarity between a new script and the channel's recent scripts, with
below-threshold videos blocked from production. Of the three AI providers
already validated this session (Anthropic, ElevenLabs, Kie.ai), none offer
an embeddings endpoint — Anthropic's Claude API is generation-only.

## Decision

Use `sentence-transformers/all-MiniLM-L6-v2` running locally (CPU, no
external API, no 4th provider/key) inside the `originality_gate` worker.
Compare a new script's embedding (cosine similarity) against the last 10
videos that already passed the gate; reject if `max_similarity > 0.55`
(`originality_score = (1 - max_similarity) * 100`, so reject below 45).

The 0.55 threshold is a starting heuristic, not derived from CLAUDE.md —
it will be recalibrated once real max_similarity values accumulate across
more genuinely-different scripts (see `services/originality_gate/README.md`).

**First real data point** (2026-07-24): the channel's first two real
scripts — Kahneman/loss-aversion vs. Ainsworth/attachment, genuinely
different concepts — scored `max_similarity = 0.163`. That's far below
0.55, suggesting 0.55 has real margin rather than being a knife-edge; it
should mainly catch actual near-duplicates (synonym-swapped structure),
not merely same-niche scripts. Needs more data points, including a
deliberately-similar pair, to find where true near-duplicates land.

## Consequences

- No new API key/provider needed; adds one CPU-only ML dependency
  (`sentence-transformers` + `torch`) to one worker's Docker image.
- A blocked video stays in `SCRIPTED` with `originality_score` set
  (not `NULL`), so it won't loop back through the gate query — it needs a
  human or a `script_gen` rewrite to clear.
- Threshold will drift as more real scripts land; revisit this ADR once
  there's enough data to tell false-positives from real near-duplicates.
