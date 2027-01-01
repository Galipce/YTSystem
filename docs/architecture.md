# Architecture

> Filled at bootstrap (2026-12-06) from the code. Describes what exists; the target picture is at
> the end. Agents read this before planning.

## System overview

A pipeline of single-purpose Python 3.12 services, each an arq worker on its own redis queue,
sharing one Postgres database whose `videos.state` column is the pipeline's state machine
(`docs/domain.md`, BR-1). `scheduler` only enqueues (cron triggers, self-heal, stranded sweep) and
does no work itself (ADR 0002). A FastAPI + Jinja2 dashboard shows Phase 1 data, the pipeline, and
hosts the human review gate. Everything runs under `docker-compose` (one container per service,
`restart: unless-stopped`) on one VPS, deployed by Dokploy from `master`. Chosen for isolation and
independent retries per stage without a heavier orchestrator.

External dependencies, all behind adapters in `shared/`: YouTube Data + Analytics API, build.nvidia.com
(free NIM text/vision models + Magpie TTS), a free-claude-code proxy (Anthropic-compatible API to
free models), ElevenLabs (fallback TTS), Kie.ai (paid image generation), the Gemini API (paid thumbnail
focal images, ADR 0024), Wikimedia Commons (licensed photos), Pixabay (free stock),
VidPulse (sibling deployment on the same VPS: video quality score), Telegram (ops alerts).

## Modules / components and ownership

| Module | Single responsibility | Owns |
|---|---|---|
| `shared/` | Config, DB session + ORM models, queues, quota, every external adapter (`llm_client` + `llm_spend` (monthly Anthropic spend, `llm_spend_months`) + `llm_allowance` (daily Claude subscription requests and usage-limit pause, `llm_usage_days`, `llm_pauses`), `tts_client`, `kokoro_tts` (self-hosted Kokoro narration, spec 0004), `nvidia_client`, `nvidia_tts`, `kie_client`, `image_client` + `image_spend` (thumbnail focal images on Gemini, US$10 monthly cap, `image_spend_months`, spec 0023, ADR 0024), `commons_client` (licensed Wikimedia Commons photos of real people), `pixabay_client`, `youtube_client`, `vidpulse_client`, `notify`, `job_alert`) | The schema (with `alembic/`) and all outbound calls |
| `services/claude_text` | The only place the Claude Code CLI runs, on the owner's subscription (spec 0003, ADR 0023): one run at a time, daily allowance, usage-limit pause; a second key takes over while the first is refused (spec 0031); internal HTTP, no published port; no tools, except WebSearch alone for a `web_search` request (ADR 0025) | `CLAUDE_CODE_OAUTH_TOKEN`, optional `CLAUDE_CODE_OAUTH_TOKEN_2` |
| Metadata validation (`shared/youtube_metadata.py`, spec 0008) | YouTube's hard limits (titles ≤ 100, no `<` `>`, descriptions ≤ 5000 bytes as sent, tags ≤ 500 as YouTube counts) block; the channel prompt's rules warn. metadata_gen stores the result in `videos.metadata_validation` and sends a break back once; a result still blocked rejects the video (spec 0011) - warnings reach the review card; the uploader re-checks before any call and never uploads a blocked video | metadata_gen, uploader, dashboard |
| `scripts/audit_channel.py` (run in `channel_setup`) | Read-only channel checklist (spec 0008): 2 read calls — channel settings, the configured playlists — plus the imported titles measured against the limits | Nothing — run by hand |
| `channel_setup` (compose profile `tools`) | Channel setup (`scripts/bootstrap_channels.py`, spec 0007): per-channel keys from `.env`, one read-only verification, `--activate`; `--import-published` reads each verified channel's public page with yt-dlp into `published_videos` (history only — never claimed by a stage), which idea_gen lists as "already published"; after an import it maps the new rows to the channel's concept list (spec 0013, one Claude request at most) and, on a channel with actor rules, gives the new long-form rows their main actor (spec 0017: no request without a new row, one at most otherwise). `scripts/map_concepts.py` maps all published and pipeline videos (`--dry-run` writes nothing). `scripts/map_actors.py` maps every published long-form video (owner's `overrides` first, `--max-requests` 3 by default, `--show` prints the mapping with no request) | Nothing — run by hand |
| Topic discipline (`shared/concepts.py`, spec 0013) | A channel's trusted concept list (`config/channels/<slug>/concepts.yaml`), name/alias matching, "used once" (`published_videos.concept` + non-rejected `videos.concept_anchor`), the source line. A channel without the file has no topic rules | idea_gen, `shared/queue.py` (holds, running-low alert), metadata validation, uploader, map_concepts |
| Publishing calendar (`shared/calendar.py`, spec 0015) | A channel's long-form weekdays and hour and the Short's offset (`config/channels/<slug>/calendar.yaml`, New York time); the slot rules. A channel without the file keeps the daily slots | uploader (publish times, no Short before its long-form), `shared/queue.py` (scheduled-ahead hold) |
| Delta Ledger topic discipline (`shared/actors.py`, spec 0017) | A channel's actor rules (`config/channels/<slug>/actors.yaml`: the owner's `same_actor` groups and `overrides`), main-actor matching, the last-8 long-form window (pipeline videos not yet public, then `published_videos` by publish date; `published_videos.kind`, `.main_actor`), title helpers (actor within 4 words, 3-word opening, "quietly"), the "Sources:" block (`videos.sources`). A channel without the file has no actor rules | idea_gen, script_gen, metadata validation (`youtube_metadata.actor_breaks`), uploader, map_actors |
| Format rules (`shared/format_rules.py`, spec 0014) | A channel's long-form word and narrated-length range (`config/channels/<slug>/format.yaml`), the first-75-words opening rules, the Shorts' first sentence; the mark on scripts written under them (`videos.format_rules`). A channel without the file keeps the old length columns (B-23) | script_gen (checks, one rewrite, rejection), quality_gate (narrated length before VidPulse), assembler (Shorts on-screen text) |
| `vision_bench` (compose profile `tools`) | The vision benchmark (`scripts/vision_benchmark.py`, spec 0005): 20 cases from the owner's own videos via yt-dlp, asked through `claude_text`; results kept in `config/benchmarks/` (`shared/vision_benchmark.py`) gate quality_gate's coherence check | Nothing — run by hand |
| `kokoro` (compose service) | Kokoro-82M narration, Kokoro-FastAPI image pinned `v0.10.0`, 2 CPUs / 2 GB, internal only (spec 0004, ADR 0022) | Nothing — stateless |
| `scheduler/` | Cron triggers, self-heal, stranded sweep, daily token check | Nothing — enqueues only |
| `services/trend_collector` | Google Trends + YouTube trending/autocomplete per country | `trend_snapshots` |
| `services/platform_watcher` | YouTube blog / Creator Insider RSS + AI summary | `policy_updates` |
| `services/competitor_scout` | Competitor channel/video scan (yt-dlp, zero quota) | competitor insights |
| `services/niche_analyzer` | Niche scoring model (BR-11) | `niche_scores` |
| `services/report_builder` | Weekly bulletin | `data/bulletins/` |
| `services/idea_gen` | Daily brief per channel (sub-niche rotation, trends, lessons) | `IDEA` videos |
| `services/script_gen` | Narration script from a brief | `SCRIPTED` |
| Fact check (`services/script_gen/facts.py`, rules in `shared/fact_check.py`, spec 0030) | Job `check_facts` on the script_gen worker between originality_gate and asset_gen (BR-26): web-search check, one correction applied by code, re-check. `fact_check.narration_ready()` is asset_gen's claim, so nothing unchecked is recorded | `videos.fact_check`; back to `SCRIPTED` or `REJECTED` |
| `services/originality_gate` | Embedding similarity gate (BR-2) | `ORIGINALITY_PASSED` / originality score |
| `services/asset_gen` | Scene split, stock/AI visuals, TTS narration | `ASSETS_READY`, the manifest |
| Drawn scenes (`services/asset_gen/drawn.py`, rules in `shared/scene_code.py`, spec 0032, ADR 0026) | On a channel with `config/channels/<slug>/scenes.yaml`: picks the slices, has Claude write each as HTML/SVG/GSAP (`purpose="scene"`, `CLAUDE_SCENE_MODEL`), checks code and numbers, renders, has the stills looked at, one rewrite; any failure = stock (BR-27). Stops at `CLAUDE_SCENE_REQUEST_CEILING` requests a day, so the other stages keep a reserve | Clips `drawn_<hash>.mp4`, manifest source `code` |
| `services/scene_render` | Turns one scene's code into a clip and three stills (HyperFrames + headless Chrome, both pinned). Runs code Claude wrote: no secret, no port, no volume, read-only, on the internal network `scenes` that only `asset_gen` shares; one render at a time, 2 CPUs / 1 GB | Nothing - stateless |
| `services/assembler` | ffmpeg assembly, hook text, CTA overlay, Shorts cut | `ASSEMBLED`, rendered files |
| `services/thumbnail_gen` | Spec 0025 (on spec 0023): ONE thumbnail per long-form video from the idea's thumbnail concept, in the channel's next design - five per channel in `look.yaml` (three layouts + two experiments), rotating by slot (`shared/thumbnail_concept.py` rules + honesty check, `shared/thumbnail_render.py` composition, fallback compositions); 0023 videos keep their three variants; a video without a concept keeps one thumbnail | `thumbnail_variants`, `thumbnail_selected`, `thumbnail_path` |
| `services/quality_gate` | VidPulse score + edit coherence (BR-3) | quality fields, `REJECTED` |
| `services/metadata_gen` | Titles (A/B), description, tags, chapters, localizations | `PENDING_REVIEW` |
| `services/uploader` | Resumable unlisted upload + thumbnail (BR-5, BR-6) | `UPLOADED`, `youtube_video_id` |
| `services/analytics_collector` | Analytics pulls at +48h / +7d (BR-10) | `video_analytics` |
| `services/performance_analyzer` | Classifies performance, writes lessons | `performance_lessons`, `ANALYZED` |
| Search demand, title rules (`shared/search_demand.py`, `shared/title_rules.py`, spec 0024) | Whether an idea's search term is in YouTube's free search suggestions (no paid tool); the term-first title, the two refused templates and the last-10 same-shape rule, enforced through `shared/youtube_metadata.search_breaks` at metadata_gen and again at upload | `videos.search_term`, `videos.search_demand` |
| Audio-language backfill (`shared/audio_backfill.py`, spec 0024) | Daily at 11:00 UTC (scheduler): English audio language on every older upload without one - the live snippet resent unchanged, 100 per channel per Pacific day, never below 7,000 Data API units (a full day of uploads) | redis day counter only |
| Channel changes (`shared/channel_changes.py`, `/channel-changes`, spec 0024) | The exact playlist and keyword list per channel from live reads; nothing is written to YouTube until the owner approves it; the scheduler's 11:30 UTC job applies an approved list within the 7,000-unit floor and resumes the next day; an item YouTube refuses for itself (deleted since the build) is skipped with its reason, and a stopped run or a refused item sends one Telegram line. `scripts/channel_readback.py` reads the live result back (read-only) | `channel_change_proposals`, `sub_niche_playlists` (read by the uploader before the yaml) |
| Distribution measurement (`shared/measurement.py`, `shared/studio_export.py`, `shared/scorecard.py`, spec 0021) | The eight-week window (spec 0021: 2026-12-14 to 2027-02-07; restarted by spec 0024 and again by spec 0028, each on the first Monday after its deploy, `measurement_windows`), thresholds and week-8 decision rule (frozen in code, no edit route); the 30-second retention line per long-form video (spec 0024); the owner's weekly Studio "Content" export (the only source of thumbnail impressions and click-through - the Analytics API rejects them); the weekly scorecard and the week-8 report: daily at 06:00 UTC the scheduler sends the last completed week once to Telegram, `/scorecard` shows the stored payload and takes the upload. Read-only toward YouTube | `studio_exports`, `studio_video_stats`, `scorecard_sends` (keyed by window), `measurement_windows` |
| `dashboard/` | What waits for the owner (`home.py`, spec 0034), pipeline view, review gate, the Phase 1 charts on `/research`, manual VidPulse analysis, YouTube connection renewal (spec 0026, Google side in `shared/youtube_oauth.py`) | Review decisions, a channel's renewed refresh token |

Not built: `publisher` (unlisted → public at geo prime time); until then the owner publishes by hand.

## Communication rules

- Services talk **only** through Postgres state and by enqueueing a job on another service's redis
  queue (by queue name, `shared/queue.py`). No service calls another service's code.
- A stage moves a video forward by writing its state (and a `state_transitions` row); on failure the
  video stays where it is.
- Every outbound call (LLM, TTS, image, stock, YouTube, VidPulse, Telegram) goes through its adapter
  in `shared/`. Model/provider choice is configuration (`shared/config.py`, `channels` columns), so a
  model change is a one-line config change.

## Forbidden dependencies (make them testable)

- **FD-1** `services/<a>` never imports `services/<b>`.
- **FD-2** `shared/` never imports `services/`, `dashboard/` or `scheduler/`.
- **FD-3** No service or dashboard code calls an external API or SDK directly — only through a
  `shared/` adapter.
- **Known exception (2026-12-06):** `dashboard/app/main.py:15` imports
  `services.uploader.generator` for the manual upload trigger. Recorded in `specs/backlog.md` to be
  replaced by enqueueing on the uploader's queue; no new exception may be added.

## Deliberately out of scope

- Release/deploy automation beyond Dokploy's git-triggered redeploy (ANEW scope boundary).
- Automatic unlisted → public promotion until the first-10-videos review (BR-5) is revisited.
- Paid infrastructure (managed DB, object storage, GPU hosting) — cost principle, `docs/domain.md`.

## Target picture (from the original project constitution)

Phase 1 adds `ai_model_scout` (tracks state-of-the-art and cost of generation models, updates model
config). Phase 2 completes `publisher` and multi-language audio tracks. Planned repo shape:
`services/<name>/` per agent, `dashboard/`, `shared/`, `config/`, `prompts/`, `data/`, `docs/`, `tests/`.
Historical milestones M0–M4 are recorded in `docs/current-state.md`; new work is planned as specs.
