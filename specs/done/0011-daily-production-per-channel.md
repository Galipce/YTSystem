# Spec 0011 — Daily production per channel: one video at a time, replaced on failure

- Status: Shipped
- Mode: lite
- Plan: `specs/plans/0011-plan.md`
- Self-critique: done
- Source: owner request, 2026-12-08 (after the spec 0008 pilot used the whole daily Claude allowance);
  triage CHANGE, split from concept de-duplication (spec 0012) — owner approved 2026-12-08
- Supersedes: 0008/AC-3, only its "a second break leaves the video in review marked blocked" part
  (requirement 5 below); 0008's limits, retry, warnings and the uploader's own check are unchanged.

## Intent
The owner wants each channel to produce at the pace it publishes, without wasting the daily Claude
allowance or leaving videos queued for hours. Today a channel keeps up to five videos in production at
once. On 2026-12-08 five ideas were created in the same minute and then waited 8–10 hours at the
asset stage. An originality reject rewrites the same idea twice, 70 minutes apart, before giving up.
New ideas also wait for a six-hourly schedule. Success means:
- each channel builds one video at a time;
- the next video starts as soon as the previous one reaches review or is dropped;
- a video that fails a gate is dropped and replaced at once;
- no channel brings more than two videos a day to review, or leaves more than two waiting for the owner.

The gates themselves are not loosened. Originality, quality, metadata validation and the owner's
review decide exactly as before; only what happens after a failure changes. Not done here: avoiding
repeated concepts in ideas (spec 0012), uploading or publishing, and changing any gate's threshold.

## Requirements
1. **One at a time.** An active channel has at most one video in production, at any stage from idea
   to a finished cut waiting for its thumbnail, score and metadata. No path may start a second one:
   the schedule, a freed slot, self-healing, or reviving a rejected video. A paused or placeholder
   channel has none, as today.
2. **Next one at once.** When a channel's video reaches review or is dropped (requirement 5), that
   channel's next video starts at once, without waiting for any schedule, unless requirement 3 or 4
   holds it. When a hold ends because a new UTC day starts, a video is uploaded or the owner rejects
   one, the next video starts within ten minutes.
3. **Daily limit.** A channel brings at most 2 videos to review per UTC day. A video counts on the
   UTC day it reaches review. A video dropped by a gate does not count. Once a channel has reached 2,
   it starts nothing new until 00:00 UTC.
4. **Waiting limit.** When a channel has 2 or more videos waiting for the owner (in review, or
   approved and not yet uploaded), it starts nothing new until one of them is uploaded or rejected.
5. **Dropped on a gate failure, replaced.** The video is rejected, with the gate and its reason in
   the video's history, and the channel's next video starts (requirements 2–4) when:
   - its originality check fails: no rewrite of the same idea;
   - its quality score is under the threshold;
   - its metadata still breaks a YouTube hard limit after its one regeneration: it no longer goes to
     review as blocked;
   - the owner rejects it at review.
6. **Temporary failures are not gate failures.** A Claude time-out, an exhausted daily allowance, an
   unreachable stock, voice or scoring service, or a restart keeps the same video in production; it is
   retried as today, and its work done so far is kept.
7. **Visible holds.** When a channel does not start a video because of requirement 3 or 4, the
   scheduler's log says which channel and which limit, once per check.

## User experience
none — no user interface. The owner sees the effect on the review page: at most two new videos per
channel a day, never more than two waiting. A rejected video's history (dashboard video page) names
the gate and the reason. The Reject button keeps its place and wording.

## Constraints & out of scope
- Sensitive area: Policy guardrails & quality gates (`docs/domain.md`). No gate threshold, scoring
  or validation rule changes. A blocked video is still never uploaded (0008 AC-5 unchanged).
- Out of scope: avoiding repeated concepts (spec 0012); uploading and publishing (they stay the
  owner's manual step); the coherence check (off since spec 0005); the daily Claude allowance value;
  the asset stage's single job (spec 0010).
- Transition: videos already in production at deploy finish as they are, with no new start until
  the channel's count is back under one. Videos already waiting for the owner count toward the
  waiting limit at once. On the home server, Mind Patterns had one approved and one in review on
  2026-12-08, so it is held until one of them is uploaded or rejected.
- B-20 (queued-video stale alerts): requirement 1 keeps the asset queue at one video per channel.
  Whether B-20's alerts go away is checked live after deploy, not by this spec's tests.
- Owner decisions (clarify, 2026-12-08, every recommendation taken):
  - waiting limit 2;
  - originality failure means a new idea, with no rewrite;
  - metadata blocked means rejected automatically, plus a replacement;
  - when the owner rejects a video after the day's 2 have already reached review, the replacement
    waits for the next UTC day;
  - temporary failures keep the same video;
  - the daily count is taken at review;
  - the day boundary is UTC.

## Acceptance criteria
- [x] AC-1 — With one video in production for a channel, no trigger starts another for it: the
  schedule, a video reaching review, a gate rejection, self-heal, or revival of a rejected video.
  Another active channel is not held by it.
- [x] AC-2 — When a channel's video reaches review with room under both limits, exactly one new idea
  is queued for that channel in the same step, with no schedule wait.
- [x] AC-3 — Daily limit at its boundary: with 1 video already in review that UTC day, the next video
  starts; with 2, none starts until 00:00 UTC, and the first check after it starts one. Videos dropped
  by a gate do not count.
- [x] AC-4 — Waiting limit at its boundary: with 1 video waiting for the owner (in review or approved
  and not uploaded), the next starts; with 2, none starts. After one is uploaded or rejected, the next
  starts within one scheduler check.
- [x] AC-5 — An originality failure rejects the video at once, with the score in its history, and
  queues a new idea for the same channel. Nothing rewrites the old idea's script any more.
- [x] AC-6 — A quality score under the threshold rejects the video, as today, and starts the
  channel's next video under the limits.
- [x] AC-7 — Metadata that still breaks a hard limit after its one regeneration rejects the video,
  with field and limit named in its history; the video never reaches review. A video with warnings
  only still reaches review.
- [x] AC-8 — The owner's Reject at review starts the channel's next video under the limits. When the
  day's 2 have already reached review, it starts at 00:00 UTC.
- [x] AC-9 — A temporary failure (Claude time-out, allowance exhausted, service unreachable) leaves
  the video in its stage and starts no replacement; self-heal retries it as before.
- [x] AC-10 — A held channel is named with its limit (daily or waiting) in the scheduler log at each
  check.

## Definition of Done
- [x] Every acceptance criterion mapped to proof (test or reproducible observation)
- [x] `scripts/check` green
- [x] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [x] Docs / ADRs updated if behavior or architecture changed
- [x] Spec moved to `specs/done/` (it becomes immutable there)

## Scorecard (fill at ship — honest numbers make the process improvable)
| Metric | Value |
|---|---|
| Spec revisions | 0 (plan amendments A-1 test stub, A-2 model comment; M-1 fixed with option (b)) |
| Fix rounds | 3 (fix-1 review r1 M-1..M-4 L-1 L-2; fix-2 review r2 I-2, docs; fix-3 VERIFY r1 F-1, test) |
| Review findings: real / noise / deferred | 8 / 5 / 0 (+ VERIFY: 1 real, 1 noise) |
| Regressions introduced | 0 |
| Bugs escaped to production | 0 so far |
