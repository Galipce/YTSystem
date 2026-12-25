# Spec 0029 — Mind Patterns long-form: 6 to 8 minutes (mini)

- Status: In progress
- Mode: lite
- Plan: `specs/plans/0029-plan.md`
- Self-critique: done
- Sensitive area: none
- Source: owner, chat 2026-12-25 ("Mind Patterns' long videos are around 3 minutes, let's increase them"; range approved the same day)
- Supersedes: 0014/AC-1 and 0014/AC-3 for Mind Patterns' numbers only; 0027/PB-2 and the Mind Patterns half of 0027/PB-3

## Intent
Mind Patterns' long-form videos last 3:40-4:22 (14 videos, 2026-12-10 to 2026-12-24) and the owner
wants them longer. The new length is 6 to 8 minutes. Without a target the writer stays near the
minimum (661-765 words in a 660-940 range), so the channel also gets a length to aim for. Its voice
reads 164-187 words a minute. The shorter format of spec 0014 was deliberate, but no data supports
either length yet: the December videos got 0-4 views in seven days. More length alone is not
expected to bring impressions.

## Changed behavior
- [ ] CB-1 — Mind Patterns accepts scripts of 1,100 to 1,400 words; 1,099 and 1,401 are sent back
  once with the reason.
- [ ] CB-2 — The first request for a Mind Patterns script names the range and a length to aim for
  (1,250 words), and a rewrite of a too-short script says how many words to add to reach it.
- [ ] CB-3 — A Mind Patterns video narrated between 5:24 and 8:48 passes the length check after
  assembly; 5:23 and 8:49 are rejected and replaced.
- [ ] CB-4 — Every accepted word count lands inside that check at the slowest and the fastest
  measured voice (164 and 187 words a minute).
- [ ] CB-5 — The script instructions state 6-8 minutes and say what the added length is made of (a
  deeper look at the real study, a second different situation, where the pattern stops holding),
  never filler, restatement or an invented study.

## Preserved behavior
- [ ] PB-1 — Delta Ledger keeps 1,300-2,300 words, its 1,800 target and 8:06-14:18.
- [ ] PB-2 — One rewrite at most; a second miss rejects and replaces the video (spec 0014, 0011).
- [ ] PB-3 — The opening, Shorts and Story Diamond rules of both channels are unchanged
  (specs 0014, 0024, 0028).

## Out of scope
- 8 minutes or more: one concept per video, and the risk of repetition grows with length.
- Videos already uploaded or approved: they keep their length.
- The measurement window (spec 0021): it starts on 2026-12-28; this is deployed before that day, so
  no restart. If the deploy is later than 2026-12-27, the owner decides about a restart first.
- YouTube Studio's offers to make a Short from a long video: not tied to this length.

## Definition of Done
- [ ] `scripts/check` green
- [ ] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [ ] Criterion ↔ evidence table complete for CB-* **and** PB-*
- [ ] Spec moved to `specs/done/` (immutable there)
