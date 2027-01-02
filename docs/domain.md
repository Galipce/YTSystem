# Domain

> Filled at bootstrap (2026-12-06) from the code and the former CLAUDE.md project constitution.
> The shared language between the owner, the code and agents. If a term isn't here, expect the AI
> to invent its own meaning for it.

## Product & goal

YTSystem is a continuously running, data-driven system that operates faceless YouTube channels end
to end: **Phase 1 — Intelligence** (trends, platform/policy watch, competitors, niche scoring,
weekly bulletin, dashboard) and **Phase 2 — Production pipeline** (idea → script → originality gate
→ assets → assembly → thumbnail → quality gate → metadata → human review → upload → analytics →
feedback loop). End goal: monetizable, policy-compliant, multilingual, profitable and sustainable
channels.

**Governing goal (owner, 2026-12-06) — every content decision is judged by it:** content that
(1) passes YouTube's AI / inauthentic-content rules so the channel is **accepted into YPP and stays
monetized**, (2) **actually earns**, and (3) is **watched in high-CPM countries** (US, CA, UK, AU and
similar), at the lowest possible cost. One idea or several in parallel; a format (e.g. an AI series)
is a means, not the goal.

**Priorities (owner, 2026-12-06):**
1. **Keep managing the active channels** (Mind Patterns, Delta Ledger — `channels` table), judged by
   the governing goal.
2. **Find and launch the content idea(s) that best meet the governing goal**; an AI series channel
   is one candidate (`data/strategy_report_2026-12-06.md`), not a given.

**Target production approach (owner, 2026-12-06):** make videos using Claude skills — video-editing
skills and YouTube skills — wherever they fit, at the lowest possible cost. Which skills, and where
they replace or join pipeline stages, is decided per spec (cost principle below applies).

**Cost principle (owner, 2026-12-06):** every component looks for the zero-cost option first — free
tiers, local/open-source models, free stock. A paid component is allowed only with an ADR stating
why no free option is good enough and a monthly cap. Paid today: thumbnail focal images on Gemini
(ADR 0024, US$10/month cap, `image_spend_months`; at most one image per video since spec 0025), Kie.ai images (credits; key empty by the owner's
choice since spec 0009) and the VPS. Cost never justifies weakening a policy guardrail or a quality gate (invariants below).

The current system is the **base**, not the end state: it is to be learned first, then moved to a
better place, one spec at a time.

## Ubiquitous language

| Term | Meaning | Notes / not to be confused with |
|---|---|---|
| Channel | A row in `channels`: one YouTube channel with its own credentials, niche, voice, script length, accent color. `status` = `active` / `paused` / `placeholder`. | Not the YouTube channel itself — its config in our DB. |
| Paused channel | `status != active`: spends no pipeline capacity at any stage. | |
| Niche / sub-niche | Niche = the channel's subject area (e.g. `psychology_behavior_daily`); sub-niches = rotating long-tail buckets in `config/channels/<slug>/sub_niches.yaml`. | |
| Niche score | 0–100 score from the Phase 1 scoring model (below). | |
| Brief / idea | `idea_gen` output: topic, angle (thesis), sub-niche, hook. | |
| Script | Full narration from a brief (`script_gen`), with `unique_angle`. | |
| Originality score | Cosine similarity of a script's embedding vs the channel's last N passed scripts (`originality_gate`). | |
| Scene / manifest | `asset_gen`'s breakdown of a script into scenes, each with narration + a visual (stock or AI); the manifest records it. | |
| Re-source | Replacing the visuals of named scenes (e.g. after a coherence verdict) without redoing the video. | |
| AI visual ratio | Fraction of runtime that is unedited AI-generated (non-stock) visuals. | |
| Pulse score | VidPulse's 0–100 quality score of an assembled video (sibling deployment). | |
| Quality gate | `quality_gate`: VidPulse pulse score + edit-coherence checks on the assembled video. | Not the originality gate. |
| Coherence verdict | Vision-model judgment whether the cut hangs together; can name scenes to re-source. | |
| Shorts cut | Vertical short derived from a long video; optional — its failure never destroys the long video. | |
| In-flight target | How many videos a channel keeps in production at once: one (BR-20, spec 0011). | |
| Stranded sweep / self-heal | Scheduler jobs that re-trigger videos stuck in a state. | |
| Performance lesson | `performance_analyzer`'s structured classification of why a video under/overperformed, fed back into `idea_gen`. | |
| Review gate | Dashboard `/review`: the human approve/reject (+ reason) before upload. | |

## Business rules

- **BR-1 Video state machine:** `IDEA → SCRIPTED → ORIGINALITY_PASSED → ASSETS_READY → ASSEMBLED →
  METADATA_READY → PENDING_REVIEW → APPROVED → UPLOADED → PUBLISHED → ANALYZED` (plus `REJECTED`).
  Every transition is logged (`state_transitions`); every state can be retried.
  Two steps back exist: `ORIGINALITY_PASSED → SCRIPTED` when the fact check corrected the script (BR-26),
  and `APPROVED → REJECTED` while nothing of the video is on YouTube (BR-4).
- **BR-2 Originality gate:** a script below the originality threshold cannot leave production: it goes
  to `REJECTED` (score in its history) and the channel's next video starts under BR-20 - it never
  advances silently (spec 0011; before it, the script stayed `SCRIPTED` and was rewritten).
- **BR-3 Quality gate:** a video whose pulse score is below `settings.vidpulse_score_threshold`
  (`shared/config.py`; 70.0 since ADR 0015) goes to `REJECTED`, like a human rejection.
- **BR-4 Human review:** for the first 90 days every video needs one-click human approval
  (reject requires a reason). Automation is increased gradually once metrics and policy confidence settle.
  An approved video can still be rejected, with a reason, until its upload starts; only an approved
  video is uploaded, and its Short also after the long-form is (spec 0030).
- **BR-5 Private, scheduled upload:** `uploader` uploads `privacyStatus: private` with a scheduled
  `publishAt` (YouTube makes it public at that time) - a channel with a publishing calendar takes
  its calendar slots (BR-23; since spec 0022 both channels' calendars are daily), any other channel
  one long-form and one Short a day. Every video passes
  human review first (BR-4).
  Each channel has its own Google Cloud OAuth client with the consent screen **In production**
  (unverified, personal use — spec 0007, 2026-12-07), so its access does not expire weekly; the daily
  token check alerts if it is ever revoked.
- **BR-6 AI disclosure:** videos with synthetic voice/visuals/realistic AI scenes are uploaded with
  `status.containsSyntheticMedia = true`.
- **BR-7 Quota:** every YouTube Data API call goes through `shared/quota.py` (10,000 units/day per
  channel), cache-first.
- **BR-8 Prompts:** prompts are never embedded in code; they live versioned in
  `prompts/<service>/vN.md` and code names the active version explicitly.
- **BR-9 Paused channels** spend no pipeline capacity at any stage.
- **BR-10 Analytics:** analytics are pulled at publish/upload + 48h and + 7d (CTR, average view
  duration/percentage, retention curve, traffic sources, subscriber gain); `performance_analyzer`
  classifies the cause (hook / thumbnail / topic / retention_pacing / …) and writes a lesson for `idea_gen`.
- **BR-11 Niche scoring (0–100):** demand 25 · competition weakness 20 · RPM/geo value 20 ·
  producibility 15 · policy risk (inverse) 10 · multi-language scalability 10. Score ≥ 70 → pilot
  channel (10-video experiment) → revise with real metrics. **Superseded by ADR 0021 (2026-12-07):**
  gates (AI-made & earning, high-CPM audience, policy fit) → measured evidence → 4-video pilot; the
  weighted score is informational until `niche_analyzer` is rebuilt. Plan: `docs/roadmap.md`.
- **BR-12 Metadata:** title ≤ 60 chars, keyword first; description's first two lines matter most;
  chapters from real ffprobe timestamps (the LLM never invents timestamps); natural writing in the
  target language; A/B title/thumbnail pairs for YouTube "Test & Compare".
- **BR-13 Thumbnail:** 1280×720, readable on mobile, ≤ 3 words, face/emotion or strong contrast;
  consistent channel identity but different frame to frame.
- **BR-14 Multi-language:** first, multiple audio tracks on one video (all views accrue in one
  place); second, a separate per-country channel only where cultural adaptation is needed.
  Localization, not translation (examples, currency, references adapted).
- **BR-15 Geo timing:** per-country prime-time table in `config/geo-schedule.yaml`, updated from
  real Analytics audience hours. Long-form optimized for CTV, Shorts for mobile.

- **BR-16 Script structure:** every brief gets a thesis, a narrative arc and a hook; retention-led
  structure (open loops, pattern interrupts); target ≥ 70% retention over the first 15 seconds.
- **BR-17 Assembly variation:** assembly templates are parametric and vary per video; they never
  repeat one-to-one (invariant 2c).
- **BR-18 Intelligence sources, in priority order:** (1) official YouTube sources — Creator
  Insider, YouTube Official Blog, Help Center policy changelogs, Neal Mohan's letters/talks →
  `platform_watcher` keeps an algorithm/policy change log; (2) YouTube Data API v3 + Analytics API
  (per-country trending, search, competitor stats, own metrics); (3) Google Trends (6 and 12 months,
  per country/category, rising queries first); (4) secondary: Reddit/X signals and public
  vidIQ/SocialBlade-style data, within each source's terms of service.
- **BR-19 Intelligence outputs:** a weekly bulletin (trend changes, niche scores, competitor moves,
  platform/policy news, recommended actions) and a live dashboard (niche scores, channel metrics,
  pipeline status, revenue).
- **BR-20 Production pace (spec 0011):** per active channel, one video in production at a time
  (idea → finished cut); the next starts as soon as one reaches review or is dropped. At most 2 videos
  per channel reach review per UTC day, and nothing new starts while 2 wait for the owner (in review,
  or approved and not uploaded; an approved video whose metadata is blocked never uploads, so it does
  not count). A gate failure — originality, quality score, metadata still breaking
  a YouTube hard limit, or the owner's reject — drops the video and starts a replacement under those
  limits; a temporary failure (time-out, allowance, unreachable service) keeps the same video and
  retries it. Limits: `PRODUCTION_IN_FLIGHT_LIMIT`, `DAILY_REVIEW_LIMIT`, `WAITING_REVIEW_LIMIT`; on a
  calendar channel also `SCHEDULED_AHEAD_LIMIT` (BR-23).
- **BR-21 Topic discipline (spec 0013), for a channel with a trusted concept list
  (`config/channels/<slug>/concepts.yaml`; Mind Patterns and, by BR-28, Line Item):** every video explains one listed
  concept, and a concept is used once — by a published video (long-form or Short, mapped once by
  `scripts/map_concepts.py`; the owner's corrections win) or by a video not rejected. Idea generation
  is offered only unused concepts of the allowed areas (decisions, money, work, everyday relationships
  — never a clinical topic); a used or unlisted idea is refused before any script, retried once, then
  the channel waits for the next idea cron slot. Fewer than 10 unused → one Telegram alert per UTC
  day; none → no idea, no Claude request. Every long-form title starts "<concept>: …"; every
  description (long-form, Short, each translation) carries `Source: <author> (<year>), <work>` from
  the list, added by the system; a break gets one rewrite, then the video is rejected and never
  uploads.
- **BR-22 Format rules (spec 0014), for a channel with `config/channels/<slug>/format.yaml`
  (Mind Patterns 1,100–1,400 words / 6–8 min, aiming for about 1,250 words, spec 0029; Delta Ledger 1,300–2,300 / 9–13 min, never under 8, aiming for about 1,800 words, spec 0027):** checked by
  code, no Claude request. The long-form script stays inside its word range; its first 75 words (the
  first 30 seconds) hold no greeting or preamble, a first sentence of at most 20 words, and the
  subject (Mind Patterns: the concept or an alias; Delta Ledger: the idea's main actor); the Short's
  first sentence has at most 8 words and no filler opener, and it is the on-screen text from frame 0.
  Any break gets one rewrite (all reasons together, on top of the previous script), then the video is rejected and replaced. A script also carries the Story Diamond (spec 0028): the
  answer names the sentence for value, emotion, curiosity and proof, code finds each in the script
  (curiosity within the first 75 words), and the history line says what is missing - never a rewrite
  or a rejection by itself. The
  assembled video's length may stray at most 10% outside the range, checked before VidPulse. The
  first like/subscribe popup starts at 40% of the video, never before 0:30. Only scripts carrying
  the mark (`videos.format_rules`) are checked.
- **BR-23 Publishing calendar (spec 0015), for a channel with `config/channels/<slug>/calendar.yaml`
  (since spec 0022, owner 2026-12-12: every day one long-form and one Short; Line Item, a pilot: Tuesday and Friday, 15:MM and 16:MM; Mind Patterns' Short
  18:MM and long-form 19:MM, Delta Ledger's 11:MM and 12:MM New York time, MM the day's minute
  0-45 (spec 0019) shared by the Short and its long-form, so the Short comes out the same day
  exactly one hour before its long-form):** a long-form upload takes the first calendar slot after
  the furthest one already taken and after now - a missed day stays empty - and only a day whose
  Short slot is at least the lead time plus 15 minutes ahead (spec 0022), so the Short, uploaded
  right after its long-form by the dashboard button, still lands on the same day before it. For that
  hour the Short's "Full video" link opens a still-private long-form; the owner accepted this as the
  cost of the Short-first order (spec 0022, review r1, M-1).
  The Short's hour is `shorts_hour` (default: the long-form hour) on the long-form's day plus
  `shorts_offset_days`; a late Short takes the next Short day far enough ahead. A Short is never
  sent to YouTube before its own long-form is uploaded. Nothing new starts while 3 long-form
  videos are on YouTube with a publish time still ahead (`SCHEDULED_AHEAD_LIMIT`). Every slot, on a calendar channel or a daily one, is at
  least `PUBLISH_LEAD_MINUTES` (60, range 0-1440) after the moment it is picked (spec 0016), so an
  upload never lands on a slot so close that YouTube publishes it at once. YouTube's "Related
  video" on a Short cannot be set through the API: every Short uploaded since deploy gets one
  Telegram reminder once it and its long-form are both public and stays on the dashboard's `/related-videos` list until
  the owner marks it set. The Short's description still ends with "Full video: <long-form
  address>" (on Delta Ledger followed by its "Sources:" block, BR-24).
- **BR-24 Delta Ledger topic discipline (spec 0017), for a channel with
  `config/channels/<slug>/actors.yaml` (today Delta Ledger):** every idea names one main actor;
  names match after case, punctuation, a leading "The" and one trailing corporate suffix (Inc, Corp,
  Corporation, Co, Company, Ltd, LLC, PLC, Group, Holdings) are ignored, plus the owner's
  `same_actor` groups. An idea repeating the main actor of the channel's last 8 long-form videos —
  newest first: in production, review, approved or scheduled, then published by publish date; a
  rejected video never counts, a Short shares its long-form's actor, "no single actor" never counts —
  is refused before any script, retried once, then the channel waits for the next idea cron slot
  (logged, no Telegram). Published long-form videos get their main actor once
  (`scripts/map_actors.py`: owner's `overrides` win, then the pipeline's own, then Claude — at most
  3 requests at deploy, at most 1 per later import, none when nothing new came in). Every long-form
  title variant names the main actor within its first 4 words, no title or Shorts title says
  "quietly", and no variant opens with the same 3 words as one of the last 15 long-form titles. Every
  script lists at least 3 distinct named sources ("publisher, document"; fewer is a format break);
  the system — never the metadata model — ends every description (long-form, Short, each
  translation, in English) with exactly that "Sources:" block, after the chapters and links. A break
  gets one rewrite, then the video is rejected and replaced; the uploader re-checks the actor,
  "quietly" and the block (not the 15-title window). The owner checks the sources themselves at
  review, where the description shows the block.
- **BR-25 Search-first topics, titles and openings (spec 0024), every channel (Line Item like Mind Patterns):** every long-form
  idea names one search term (Delta Ledger: a company, product or event name of at most 5 words;
  Mind Patterns: the chosen concept's name or alias). The term counts as searched when one of
  YouTube's free search suggestions for it equals it or starts with it (case ignored); each idea
  whose term is not searched is one attempt, after 3 the first attempt's idea is used and the review
  card says "no search demand found"; a suggestion source that does not answer counts no attempt
  and the card says "search demand not checked". Production never stops for this. Both long-form
  title variants start with the term word for word (case ignored), never match "Why … Quietly …"
  or "<Name> Said/Says … . What/Did/Do/Does …?", and never share their first three words after
  the term with one of the channel's last 10 long-form titles; for such a video this replaces
  BR-21's "<concept>: …" and BR-24's actor-in-first-4-words and 15-title rules ("quietly" stays
  banned); a video made before 0024 (no term) keeps them. On top of BR-22's opening: no script opens
  with background ("In <year>", "Back in", "For decades", "To understand", "Let's start with");
  Delta Ledger's first sentence holds a number (digits or a number/ratio word); Mind Patterns names
  its concept within the first 40 words. Every upload, long-form and Short, declares English as
  its audio language; a daily backfill sets it on older videos without one (live snippet resent
  unchanged, at most 100 per channel per day, never below 7,000 quota units, a full day of uploads). Playlist and keyword
  changes (a public playlist per non-retired sub-niche, retired playlists private, keywords without
  clinical terms within 500 characters) reach YouTube only after the owner approves the exact
  list on `/channel-changes`. The spec 0021 window restarted on the first Monday after the deploy
  (`measurement_windows`), and again after spec 0028's deploy (the latest `start` counts); the scorecard states the restart and shows each long-form video's share
  still watching at 30 seconds and the channel median.
- **BR-27 Drawn scenes (spec 0032), for a channel with `config/channels/<slug>/scenes.yaml`:** at most
  `max_scenes` scenes of a video, never the first or the last, are drawn with code Claude writes for that slice alone - there is no library
  of ready layouts. A number on screen must be in the checked script, shares in words included; the stills are looked at before
  the clip is kept; one rewrite, then stock. They count as AI-made media for BR-6, not in `ai_visual_ratio`.
- **BR-28 Line Item (spec 0033)** explains one line of one US household document per video and never advises: nothing to buy, sell, sign
  or claim, no promised saving, no company called good or bad. Rules and figures come from the law or the agency that sets them, a
  yearly figure is said with its year, amounts are written in digits, examples are invented and said to be. Each listed line names its law or
  publication; the system closes every description with that source and the no-advice note. 1,100-1,400 words, 6-8 minutes. The
  channel is a pilot: 4 videos, at most 2 a week, then the thresholds of `docs/roadmap.md`.
- **BR-29 Planned ideas (spec 0035), for a channel with `config/channels/<slug>/planned_ideas.yaml`:** the first listed idea that
  was never tried is made next, whatever its search demand; each is tried once. One that BR-21 or BR-24 forbids today keeps its turn; one refused twice is tried
  again at the next idea job, after a free idea in this one. With none left the channel chooses freely.
- **BR-26 Fact check (spec 0030), every channel:** after the originality gate and before narration every
  script (with its Short, the title drawn on screen and the closing line) is checked by a separate request that searches the web. Each figure, date, quote,
  named event, study result and claim presented as current is "supported", "contradicted", "outdated" or
  "not found"; a verdict without an address the search returned counts as "not found". Contradicted and
  outdated claims are corrected once - only the sentences the findings name, with figures from the finding -
  then the script passes the format rules and the originality gate again, and the changed sentences with all
  that rests on them are checked again; still wrong, not correctable or no result within 3 answered requests
  = `REJECTED` and replaced (BR-20). "Not found" is listed on
  the review card and stops nothing. At most 3 answered requests per script. A check that cannot run waits
  (30 minutes, 1, 2, then every 4 hours), sends one Telegram message after 24 hours and never lets the
  script through unchecked.

**Definition of Done for a video:** originality threshold passed · AI disclosure set correctly ·
metadata SEO checklist complete · thumbnail checked in mobile preview · scheduled to the right geo
prime time · 48h and 7d analytics jobs queued.

## Key domain invariants — YouTube policy guardrails (non-negotiable)

These outrank every design decision, cost saving and feature. Violating them defeats the system's
reason to exist.

1. **Inauthentic content policy** (renamed from "repetitious content" on 2025-07-15): mass-produced,
   template-derived, near-identical-from-video-to-video content cannot earn in YPP. Enforcement is
   per channel: upload frequency, format similarity and lack of editing/commentary are risk signals.
2. **Therefore the originality engine is mandatory:** every video has (a) its own angle/thesis,
   (b) real variation at script level — swapping only names/titles is forbidden — and (c) visual
   language, pacing and structure that differ per video. Videos below the `originality_score`
   threshold cannot leave production (embedding similarity vs the channel's last N scripts).
3. **AI disclosure** is mandatory for synthetic voice/visuals/realistic AI scenes (BR-6).
4. **No reused content:** never read out or compile other people's material. All scripts are
   original; all visuals are generated or licensed.
5. **Upload cadence** is human-like and fits the niche. 20 videos a day is a risk signal. Quality over volume.
6. **Never:** misleading clickbait thumbnails/titles, sub4sub, view botting, copyrighted
   music/clips, scraped-text reading channels.
7. When a platform/policy detail is unknown: don't invent it — verify it on the web or record it in
   `docs/open-questions.md`.

## Sensitive areas

A spec that touches one names it in Constraints (`Sensitive area: <name>`; a mini-spec in its
`- Sensitive area:` header line). There the clarify gate is asked in lite too, every gate stays
the human's (no `Approvals: auto`), every fix round but a documents-only one is re-reviewed, and
every criterion is proven red by one deliberate break (`workflows/README.md`, Modes).

- **YouTube credentials & upload** — `shared/youtube_client.py`, `services/uploader/`, the
  `channels` credential columns: OAuth tokens, privacy status, synthetic-media flag.
- **Policy guardrails & quality gates** — `originality_gate`, `quality_gate`, the review gate, the
  invariants above: never loosened for cost or speed.
- **Quota** — `shared/quota.py`.
- **Deploy** — merge to `master` redeploys production (Dokploy), which wipes `.env` (`docs/conventions.md`, Known traps).
