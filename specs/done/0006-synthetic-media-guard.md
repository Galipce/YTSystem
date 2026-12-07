# Spec 0006 — AI disclosure that cannot silently switch off (mini)

- Status: Shipped
- Mode: lite
- Plan: `specs/plans/0006-plan.md`
- Self-critique: done
- Source: B-13 (`specs/backlog.md`; spec 0004, VERIFY round 1, gap 2)
- Design: none — no user interface
- Supersedes: none

## Intent
Every video this system makes has a synthetic voice, so YouTube's AI disclosure (BR-6) must be on for
every upload. Today metadata generation sets the disclosure flag and the uploader forwards it, but no
test fails if generation stops setting it, and a video whose flag is empty is uploaded as "not
synthetic". Before the channels are re-created, the disclosure must be impossible to lose silently:
a test guards the generation side, and both uploads — the long video and its Short — always declare
synthetic media. Deliberately not done: the dashboard's "AI-generated content" label, the database
column, and any other policy rule.

## Changed behavior
- [x] CB-1 — After a metadata generation run the video's disclosure flag is True, for each of the four
  provider combinations: text `legacy` or `claude_code` × narration `legacy` or `kokoro`. A run that
  stopped setting the flag fails a test.
- [x] CB-2 — The long-video upload declares synthetic media (`containsSyntheticMedia: true`) whatever
  the video's flag holds — True, False or empty.
- [x] CB-3 — The Short's upload declares synthetic media the same way, whatever the flag holds.

## Preserved behavior
- [x] PB-1 — Metadata generation still moves the video to human review (`PENDING_REVIEW`) with its
  titles, description, tags, chapters and Short texts exactly as today.
- [x] PB-2 — Every other upload field stays as today: privacy status, scheduled publish time,
  "made for kids" = false, title, description, tags, category and default language — for the long
  video and the Short.
- [x] PB-3 — The existing uploader and metadata tests stay green unchanged.

## Out of scope
- The dashboard label and the `contains_synthetic_media` column (kept as the record of generation).
- Refusing an upload whose flag is empty (decided against: it would strand videos and gain nothing
  for the policy — owner, clarify 1, 2026-12-07).
- Other BR rules, re-creating channels.
- Sensitive area: Policy guardrails & quality gates (`docs/domain.md`).
- Owner decisions (clarify, 2026-12-07): 1A always declare; 2 the Short too; 3 the four provider
  combinations. Self-critique: an explicit False is treated like empty (CB-2/CB-3 say "whatever the
  flag holds"); nothing else in the code writes the flag (checked: only metadata_gen writes it, the
  dashboard only reads it). Spec approved by Galip Badem, 2026-12-07.

## Definition of Done
- [x] `scripts/check` green
- [x] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [x] Criterion ↔ evidence table complete for CB-* **and** PB-* (UI: before/after screenshots, agent-captured, judged at SHIP)
- [x] Spec moved to `specs/done/` (immutable there)

## Scorecard (filled at ship)
| Metric | Value |
|---|---|
| Spec revisions | 0 |
| Fix rounds | 2 (fix-1 review r1 L-1, docs only; fix-2 VERIFY r1 GAP-1/GAP-2, tests + README) |
| Review findings: real / noise / deferred | 4 / 2 / 0 (+ VERIFY gaps 2 real) |
| Regressions introduced | 0 |
| Bugs escaped to production | 0 so far (pipeline not running) |
