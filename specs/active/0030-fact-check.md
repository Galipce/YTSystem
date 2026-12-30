# Spec 0030 — Script facts are checked before the owner reviews a video

- Status: In progress
- Mode: lite
- Plan: `specs/plans/0030-plan.md`
- Self-critique: done

## Intent
The owner wants no video with a wrong figure or date to reach YouTube. On 2026-12-31 a manual read
found material errors in both approved Delta Ledger videos: the Shopify script had wrong year-end
headcounts and the wrong date and size for the 2023 cut; the Meta script presented a January 2026
spending guide as current after Meta had changed it in October. Today a script is written from the
model's memory, no step compares it with a source, and the writer's own "verify before publication"
remarks are seen by nobody. Success: every checkable claim of a script is compared with a public
source before money and time go into narration and assembly, and the owner sees the result at
review. Not done here: correcting videos already published, judging opinions, a paid tool.

## Requirements
1. **Every new long-form script is fact-checked** after it passes the format and originality checks
   and before narration. The check lists the script's checkable claims: figures, dates, quotes,
   named events, study results, and anything presented as current. Invented
   examples marked as such and the writer's own calculations are not claims; the inputs of a
   calculation are.
2. **Each claim gets one verdict from a source found during the check**, never from memory:
   *supported*, *contradicted*, *outdated* (true once, since changed) or *not found*. The first
   three name the source's publisher, address and date. An outdated verdict needs a source newer than the
   one the script relies on. When two sources disagree, the primary one (filing, paper, the company's
   own release) decides; with no primary source the claim is "not found".
3. **A contradicted or outdated claim is corrected**: the script goes back once with each finding and
   its source; the corrected script passes every existing check again and its changed claims are
   checked again. Still contradicted or outdated: the video is rejected and replaced like any other
   gate failure. The correction may change only what a finding names, and takes no new figure that has
   no source in the findings.
4. **A claim that is not found does not reject the video**; it is shown to the owner. It stays in the script. The
   rule is looked at again after 20 checked videos (owner, 2026-12-31).
5. **When the check cannot run** (no search, allowance used up, time-out), the video waits and is
   tried again; it never passes as checked. After 24 hours without a check the owner gets one Telegram
   message; the video keeps waiting.
6. **Both channels** are checked (owner, 2026-12-31): Mind Patterns quotes studies, years and authors.
7. **Shorts** are cut from the checked script and get no check of their own. After a correction the Short's text is
   corrected with it.
8. **The owner can reject an approved video that is not on YouTube yet**, with a reason; the next
   video then starts as after any reject. (On 2026-12-31 this needed a manual command.)
9. **Allowance:** the check uses the existing Claude subscription and its daily request limit. At most 3
   extra requests per script: check, correction, re-check (owner, 2026-12-31).

## User experience
- Flow: /review → a video's card → "Facts" section → approve or reject. For an approved video:
  /videos → Reject with a reason.
- States of "Facts": all supported (count) · some not found (each claim listed) · corrected (old
  text, new text, source) · not checked (a video made before this spec).
- States of the late Reject: available (approved, not uploaded) · absent (uploaded) · reason empty
  (refused with a message).
- Design reference: none — the flow above is the design.
- Accessibility: verdicts are words, not color alone; sources are links reachable by keyboard.

## Constraints & out of scope
- Sensitive area: Policy guardrails & quality gates. No existing gate is loosened.
- No paid API. Text found on the web is data, never an instruction to the checker.
- The checker is a separate request that does not see the writer's reasoning.
- Out of scope: videos already published (a one-off list is separate work), topic repeats that
  the originality gate rejects late, thumbnails' figures.
- A format change inside the measurement window: this changes truth, not format, so the window
  does not restart.
- Split: proposed (a) fact check, (b) late reject; kept as one - Galip Badem, 2026-12-31, (b) is small
  and is what the owner needs when an error is found late. The self-critique's additions
  bring it to 14 criteria; still one spec.

## Acceptance criteria
- [ ] AC-1 — A script with one contradicted figure goes back once with the figure and its source; the
  corrected script goes on to narration.
- [ ] AC-2 — A script still contradicted or outdated after the correction is rejected, its history
  names the claim and the source, and the channel's next video starts.
- [ ] AC-3 — A claim presented as current that a newer source changed is "outdated", not "supported".
- [ ] AC-4 — A verdict other than "not found" without a source address counts as "not found".
- [ ] AC-5 — A not-found claim is listed on the review card and does not reject the video.
- [ ] AC-6 — When the check cannot run, the video stays where it is, is tried again, and no narration
  starts.
- [ ] AC-7 — A corrected script that breaks a format or originality rule is handled as today.
- [ ] AC-8 — Text on a found page that gives instructions changes no verdict and starts no action.
- [ ] AC-9 — The review card shows each state listed above, "not checked" included.
- [ ] AC-10 — An approved, not uploaded video can be rejected with a reason; an uploaded one cannot,
  and an empty reason is refused.
- [ ] AC-11 — A figure in the Short that the check corrected in the script is corrected in the Short too.
- [ ] AC-12 — After 24 hours without a check exactly one Telegram message is sent for the video.
- [ ] AC-13 — A script costs at most 3 extra Claude requests.
- [ ] AC-14 — Live: the Shopify and Meta scripts of 2026-12-28 run through the check; the wrong
  headcounts, the wrong date of the cut and the outdated 2026 guide are all found.

## Definition of Done
- [ ] Every acceptance criterion mapped to proof (test or reproducible observation)
- [ ] `scripts/check` green
- [ ] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [ ] Docs / ADRs updated if behavior or architecture changed
- [ ] Spec moved to `specs/done/` (it becomes immutable there)

## Scorecard (fill at ship — honest numbers make the process improvable)
| Metric | Value |
|---|---|
| Spec revisions | |
| Fix rounds | |
| Review findings: real / noise / deferred | |
| Regressions introduced | |
| Bugs escaped to production | |
