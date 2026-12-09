# Spec 0013 — Topic discipline: narrowed niche, one concept once, concept-first titles, cited source

- Status: Shipped
- Mode: lite
- Plan: `specs/plans/0013-plan.md`
- Self-critique: done
- Source: owner request, 2026-12-09, after the Mind Patterns channel diagnosis (Studio export
  2026-07-26…2026-12-09; youtube-strategist report); split 1 of 3 — 0013 topic discipline,
  0014 format (length and hooks), 0015 publishing calendar and Short → long-form link; owner
  approved the split and every clarify recommendation on 2026-12-09.

## Intent
Mind Patterns earned 10.6 long-form watch hours in four and a half months: YouTube does not
recommend it (zero Home-feed views in 78 days), and its catalogue looks mass-produced — about 30
of 59 long-form videos repeat some 12 concepts, 35 titles share one "Why You X — Concept"
template, and some videos pin a concept on a situation it does not explain. That is the profile
YouTube's inauthentic-content policy demonetises. The owner wants the channel, before it is
un-paused, to make only videos that each explain a concept the channel has never covered, drawn
from a curated list of real, citable sources, inside a narrower niche — the psychology of money,
work and decisions — with titles that lead with the concept and a description that names its
source. Success: no new idea repeats a published concept, no video reaches review without its
source line, and no long-form title uses the old template. Not in this spec: video length and
hooks (0014), the publishing calendar and Short → long-form link (0015), a new channel, making old
videos private.

## Requirements
1. **Narrowed niche.** Mind Patterns ideas come only from these areas: decisions and cognitive
   biases; money; work and career; everyday relationships and attachment framed as everyday
   behaviour. Clinical topics — depression, anhedonia, anxiety disorders, trauma, and any other
   diagnosable mental-health condition — are never pitched. Sub-niches:
   - retired (no new idea uses them; their playlists and published videos are untouched):
     `depression_psychology`, `social_anxiety_psychology` (clinical), `school_failure_psychology`
     (outside the areas);
   - kept, each belonging to one area: work and career — `work_failure_psychology`,
     `procrastination_psychology`, `imposter_syndrome_psychology`, `burnout_psychology` (always
     framed as a work phenomenon, never as a diagnosis); everyday relationships —
     `breakup_heartbreak_psychology`, `loneliness_psychology`, `perfectionism_psychology`;
   - added: `money_psychology` (money) and `decision_psychology` (decisions and cognitive
     biases). The owner creates their playlists; until a sub-niche has one, its videos are simply
     not added to a playlist, and that is not an error.
   Every idea's sub-niche belongs to the same area as its concept.
2. **Curated concept list.** Every idea's concept is an entry of the channel's trusted concept
   list. Each entry names exactly one concept, under a name that can open a title, plus its
   aliases, the author, one concrete work and its year, and its area (requirement 1). A name or
   alias belongs to one entry only across the whole list. The list is extended with money, work
   and decision sources so that at least 60 concepts are unused when this spec ships. The current
   entries are reworked the same way: Cialdini's principles → decisions; Goleman → work and
   career; Berne → everyday relationships; Emotionally Focused Therapy is removed (a therapy
   method); "foundational attachment theory research" becomes concrete works (Bowlby 1969,
   *Attachment*; Ainsworth et al. 1978, *Patterns of Attachment*); a combined entry such as
   "anxious/avoidant/secure attachment styles" is split into one entry per concept. The list is
   content: the owner approves it before it is used — the approval is recorded in the plan; only
   real, verifiable works are listed.
3. **A concept is used once.** A concept counts as used for the channel when:
   - one of the channel's published videos (long-form or Short) covers it — every published video
     is mapped to its concept, or to "no listed concept", once at deploy and for every video
     imported later (this includes the videos the pipeline made before this spec, whose concept
     was written as free text); the mapping is written where the owner can read it, and an
     owner's correction of a mapping always wins over the automatic one; or
   - one of the channel's videos in the pipeline, in review, approved or uploaded carries it (a
     rejected video does not use its concept).
   Idea generation is offered only unused concepts. An idea that still names a used concept, or a
   concept not on the list, is refused before any script is written, and is retried at most once
   per trigger. After a second refusal in the same trigger the channel's idea generation waits for
   its next scheduled trigger — it does not start a replacement at once (spec 0011's "next starts
   at once" does not apply to a refused idea) — and the refusal is logged; no Telegram message. A
   Short shares its own long-form video's concept; that is not a repeat.
4. **Running low.** "Unused concepts" counts only the entries of the allowed areas (requirement
   1) that are not used (requirement 3). When fewer than 10 remain, the owner gets one Telegram
   alert per UTC day naming the number left; a restart does not send a second one that day. With
   none left, idea generation holds for the channel without spending a Claude request, and says
   so in its log.
5. **Concept-first long-form title.** Every long-form title variant starts with the concept's name
   (or a listed alias), then ": ", then the personal consequence for the viewer — e.g. "Sunk Cost
   Fallacy: Why You Stay in a Job You Hate". The match ignores letter case and allows one leading
   "The " before the name. A title in the "Why You … — Concept" template, or one that does not
   start with the concept, breaks the channel's metadata rules (spec 0008: one rewrite, then the
   video is rejected and replaced, spec 0011).
6. **Shorts title.** The Shorts title may open with a hook instead of the concept; it still may not
   copy the long-form title (unchanged rule).
7. **Source line.** Every video's description carries one line `Source: <author> (<year>),
   <work>`, copied verbatim from the concept's list entry (several authors exactly as the entry
   writes them) and added by the system — never written by the model. The Short's description
   carries the same line, and so does every translated description, in English and unchanged. A
   video whose description (long-form, Short, or a translation) lacks it, or carries a source that
   is not its concept's entry, breaks the channel's metadata rules: it does not reach review and is
   never uploaded.

## User experience
none — no user interface. The owner sees the effect in the review queue (titles, description,
source line), in Telegram (the running-low alert) and in the logs (refusals, holds).

## Constraints & out of scope
- Sensitive area: Policy guardrails & quality gates (`docs/domain.md`) — this spec only tightens
  them; the metadata rules and the review gate are never loosened.
- Claude allowance: the concept check costs no Claude request; a refused idea costs at most the
  one request that produced it, plus one retry. Mapping published videos to concepts may use
  Claude: about 3–4 requests once at deploy (122 videos, in batches) and at most one request per
  later import run.
- Delta Ledger is unchanged (it is a placeholder; its own list and rules come with its own spec).
- Videos already in review or approved keep their current metadata; the owner decides them at
  review. The new rules apply to every metadata run after deploy. A Mind Patterns video still
  before review at deploy is mapped like a published one; if its concept is not on the list, it is
  rejected and replaced (spec 0011).
- Out of scope: length, the first 30 seconds and the Shorts hook (0014); publish days, Shorts →
  long-form link (0015); thumbnails; un-pausing the channel (owner, after 0014 ships); old videos.
- Split: proposed and approved — 0013 → 0014 → 0015 (owner, 2026-12-09).

## Acceptance criteria
- [x] AC-1 — Idea generation for Mind Patterns is offered only concepts from the trusted list that
  are unused (requirement 3); a concept from a retired or clinical area is never offered; a
  retired sub-niche (`depression_psychology`, `social_anxiety_psychology`,
  `school_failure_psychology`) is never chosen; the chosen sub-niche is in the concept's area; a
  sub-niche without a playlist produces a video that is not added to any playlist, without error.
- [x] AC-2 — An idea naming a used concept, or a concept not on the list, is refused before any
  script request; the refusal is logged with the concept and the reason; one retry at most per
  trigger; after the second refusal no replacement starts until the next scheduled trigger and no
  Telegram message is sent.
- [x] AC-3 — A concept is used when a published video of the channel (long-form or Short) is mapped
  to it, or when a non-rejected video of the channel carries it; a rejected video frees its
  concept. Aliases count as the concept.
- [x] AC-4 — Every published video of the channel, including those imported later and the ones the
  pipeline made with a free-text concept, has a concept mapping or "no listed concept"; at deploy
  all 122 are mapped and the owner has seen the mapping; an owner's correction overrides the
  automatic mapping and survives a later import.
- [x] AC-5 — With 9 unused concepts left the owner gets one Telegram alert that UTC day (not a
  second, not after a restart); with 10 none; with 0 idea generation holds without a Claude
  request and logs the hold. Entries of retired areas never count as unused.
- [x] AC-6 — The trusted list holds at least 60 unused concepts at ship, each with exactly one
  concept, aliases, author, one concrete work, year and area; no name or alias appears in two
  entries; Emotionally Focused Therapy is absent; the owner's approval is recorded in the plan.
- [x] AC-7 — A long-form title variant "Sunk Cost Fallacy: Why You Stay in a Job You Hate" passes,
  and so do "sunk cost fallacy: …" and "The Sunk Cost Fallacy: …"; "Why You Stay in a Job You
  Hate — Sunk Cost Fallacy", "Why You Stay in a Job You Hate" and "Sunk Cost Fallacy - Why …"
  (no ": ") break the metadata rules.
- [x] AC-8 — A Shorts title that opens with a hook and does not start with the concept passes.
- [x] AC-9 — A description with the exact source line of the video's concept passes; a missing
  line, or a source that is not the concept's list entry — in the long-form description, the
  Short's description or any translated description — breaks the metadata rules and the video
  neither reaches review nor uploads. The line comes from the list even when the model wrote a
  different one.
- [x] AC-10 — At deploy, a Mind Patterns video before review whose concept is on the list keeps
  going; one whose concept is not on the list is rejected and replaced.

## Definition of Done
- [x] Every acceptance criterion mapped to proof (test or reproducible observation)
- [x] `scripts/check` green
- [x] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [x] Docs / ADRs updated if behavior or architecture changed
- [x] Spec moved to `specs/done/` (it becomes immutable there)

## Scorecard (fill at ship — honest numbers make the process improvable)
| Metric | Value |
|---|---|
| Spec revisions | 0 (no change after approval) |
| Fix rounds | 3 (fix-1, fix-2 from review; fix-3 from VERIFY, test only) |
| Review findings: real / noise / deferred | 17 / 1 / 1 (review rounds 1-2: 16 real, L-6 → B-22; VERIFY: F-1 real, F-2 noise; N-1 found by the Developer) |
| Regressions introduced | 0 known (N-1, images without config/channels, caught in fix round 1 before merge) |
| Bugs escaped to production | 0 so far (not deployed at ship) |
