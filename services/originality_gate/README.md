# originality_gate

Enforces CLAUDE.md section 2's Inauthentic Content Policy guardrail: no
script advances toward production unless it's meaningfully different from
the channel's recent output.

Picks the oldest `SCRIPTED` video with no `originality_score` yet, embeds
its script (`sentence-transformers/all-MiniLM-L6-v2`, CPU, no external API),
and compares it (cosine similarity) against the last 10 videos that already
passed this gate (state beyond `SCRIPTED`). The closest match's similarity
becomes `originality_score = (1 - max_similarity) * 100`.

- `max_similarity <= 0.55` (score >= 45) -> **pass**, state moves to
  `ORIGINALITY_PASSED`.
- Otherwise -> **blocked**: state stays `SCRIPTED`, but `originality_score`
  is now set so this query won't re-pick it up. It's stuck until a human
  clears it (reset `originality_score` to `NULL` for a re-check, or send it
  back through `script_gen` for a rewrite).

The threshold is a heuristic, not a CLAUDE.md-specified number — it was
calibrated against the actual similarity between the channel's first two
real scripts (different psychology concepts) rather than guessed blind; see
`docs/decisions/0005-originality-gate-embeddings.md`. Revisit once more real
scripts exist.

Every decision (pass or block) is logged as a `state_transitions` row with
the score, the closest-match video, and how many prior scripts it was
checked against — this is the audit trail CLAUDE.md section 2 asks for.

Runs as its own arq worker on the `originality_gate` queue; `scheduler`
enqueues `check_originality` after `script_gen`.

Run locally: `docker compose up originality_gate`
