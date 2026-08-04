# Current State

> Generated/maintained per CLAUDE.md §3/§9. This file is kept current as the system grows — see the bottom sections for the original M0/M1 bootstrap history (still accurate as a record, just no longer the frontier).

## Snapshot (2026-07-27/28)

**Both Phase 1 (Intelligence) and Phase 2 (Production Pipeline) are built end-to-end and deployed live.** A real YouTube channel exists and has taken its first real upload. This section is the authoritative "what exists right now" reference — treat the M0/M1 sections below as history, not current fact where they conflict with this one.

### The channel

**"Mind Patterns"**, handle `@mindpatternspsych`, channel ID `UC8XXdy9yjD9D41shuDTrhPQ`. Niche: `psychology_behavior_daily` / US (see "Pilot niche decided" below for how this was chosen). Branding (profile picture, banner, watermark) and channel description/tags are live, generated from `config/sub_niches.yaml`'s 10 long-tail buckets.

**Known real-world account limitations (not code bugs):**
- OAuth consent screen is still in Google's "Testing" publishing status → refresh tokens expire in ~7 days. Explicitly deferred by the user ("publishing'i en sona bırak", reconfirmed 2026-08-04 - verification is enough hassle that the user would rather re-mint manually) — re-mint via `config/get_youtube_token.py` if `uploader`/`analytics_collector` start failing with `invalid_grant`.
- The channel is **not phone-verified** yet → `thumbnails.set` returns a real 403 ("doesn't have permissions to upload and set custom video thumbnails") until the user completes YouTube's phone verification (youtube.com/verify). `uploader` tolerates this: the video still uploads and the DB still records it correctly, just without a custom thumbnail (YouTube shows an auto-generated one meanwhile).
- **Publish-to-public is a deliberate manual step for the first 10 videos (user decision, 2026-08-04):** `uploader` always uploads `privacyStatus: unlisted` (per its own docstring - unaffected by phone verification, which only blocks the thumbnail call, not the privacy field). Rather than automating the unlisted→public flip, the channel owner reviews each `APPROVED`+uploaded video directly in YouTube Studio and flips it to public themselves. Revisit whether to automate this after the first 10.

### The pipeline (Phase 2), full state machine

`IDEA → SCRIPTED → ORIGINALITY_PASSED → ASSETS_READY → ASSEMBLED → (thumbnail_gen + quality_gate, parallel) → METADATA_READY-equivalent → PENDING_REVIEW → APPROVED/REJECTED → UPLOADED → PUBLISHED → ANALYZED`

| Stage | Service | What it does |
|---|---|---|
| Idea | `idea_gen` | One brief/day: sub-niche rotation (`config/sub_niches.yaml`), trusted-concept grounding (`config/psychology_sources.yaml`), reads recent trend/policy signals **and recent `performance_analyzer` lessons** (closes the feedback loop). |
| Script | `script_gen` | Full narration script from the brief; retention-focused hook + real-life-scenario-but-fictional examples. |
| Originality gate | `originality_gate` | Embeds the script (sentence-transformers, local), rejects if too similar (cosine) to the channel's last N passed scripts. Blocks in place (stays `SCRIPTED`) rather than silently advancing. |
| Assets | `asset_gen` | Scene breakdown, Kie.ai images, ElevenLabs TTS. |
| Assemble | `assembler` | ffmpeg zoompan assembly, on-screen hook text, CTA chroma-key overlay (`assets/cta.mp4`, 10s-18s window, not appended). |
| Thumbnail | `thumbnail_gen` | Kie.ai image + Pillow-burned 1-3 word bold text. |
| **Quality gate** | `quality_gate` | **Hard rule**: submits the real assembled video to VidPulse (sibling deployment), waits for a real Pulse Score (up to ~90 min), and only lets the video continue if `pulse_score >= 65.0`. Failing videos go straight to `REJECTED` — same as a human review rejection. |
| Metadata | `metadata_gen` | A/B title variants, description, tags, real ffprobe-derived chapter timestamps (LLM never invents timestamps). Only picks up videos that already cleared `quality_gate` and have a thumbnail. Sets state to `PENDING_REVIEW`. |
| **Human review** | dashboard `/review` | One-click approve/reject+reason. First 90 days, every video needs this. |
| Upload | `uploader` | Real resumable upload via YouTube Data API, `privacyStatus` always `"unlisted"` — nothing goes public automatically. Sets `youtube_video_id` + `uploaded_at`, commits before attempting the (best-effort) custom thumbnail so a thumbnail failure never desyncs the DB from reality. |
| Analytics | `analytics_collector` | Real YouTube Analytics API pulls at `uploaded_at + 48h` and `+7d`: views, CTR, average view duration/percentage, retention curve, traffic sources, subscriber gain. |
| Performance | `performance_analyzer` | One Claude call over the real `+7d` numbers classifies why a video under/overperformed (`hook`/`thumbnail`/`topic`/`retention_pacing`/`no_significant_issue`/`insufficient_data`), writes a `PerformanceLesson`, moves state to `ANALYZED`. |

**Not yet built:** `publisher` (the unlisted→public promotion step, geo-aware timing per CLAUDE.md §5.3) — the last unbuilt Phase 2 roadmap piece. Until it exists, a human flips a video to public manually in YouTube Studio.

**Real test performed (2026-07-27):** `6ee8eeac-3ff3-42ba-a555-afcdc5919078` ("Why Losing $20 Hurts More Than Finding $20 Feels Good") was uploaded for real — `youtube_video_id=BtYJfWOGzSY`, unlisted, live on the channel. This predates `quality_gate` (built same day) so it didn't go through that gate; every video assembled from here on will.

### VidPulse integration

[VidPulse](https://github.com/Galipce/VidPulse) is a **separate sibling repo/deployment** on the same VPS (`docker.galipbadem.com:8001`, plain `docker compose -p vidpulse`, not Dokploy-managed) — a real video-analysis tool (ffmpeg + faster-whisper ASR + PySceneDetect + one Claude vision call → a 0-100 Pulse Score + timestamped findings). Two integration points from this repo, both through `shared/vidpulse_client.py`:

1. **Automated gate** (`quality_gate`, above) — enforced, no video bypasses it.
2. **Manual/ad-hoc analysis** — dashboard `/vidpulse`: paste a YouTube link or upload a file, VidPulse analyzes it for real, and the result is translated into a Turkish summary (one Claude call, `prompts/vidpulse_dashboard/v1.md`) and shown on the page (with a link out to VidPulse's own full English report).

### Phase 1 (Intelligence) — unchanged in shape since M1, one addition

`trend_collector` / `platform_watcher` / `niche_analyzer` / `report_builder` still run as described in the M1 section below. **New:** `platform_watcher` now runs one real Claude call per newly-collected policy/blog entry, producing a Turkish summary + relevance rating (`high`/`medium`/`low`) — closes the "no AI summarization" gap noted in `docs/open-questions.md`.

### Dashboard

FastAPI + Jinja2, all pages now have a `viewport` meta tag and fluid (`minmax(min(Npx,100%),1fr)`) grid layouts — usable on a phone, not just desktop. Pages: `/` (Phase 1 charts/tables), `/videos` (pipeline videos + playable output), `/review` (human review gate), `/vidpulse` (manual VidPulse analysis, Turkish results). VidPulse's own `/` (upload) and report pages got the same responsive treatment in its own repo.

### Full service list (`docker-compose.yml`, this repo)

`postgres`, `redis`, `dashboard`, `worker` (legacy noop), `scheduler` (cron triggers, no work itself), `trend_collector`, `platform_watcher`, `niche_analyzer`, `report_builder`, `idea_gen`, `script_gen`, `originality_gate`, `asset_gen`, `assembler`, `thumbnail_gen`, `quality_gate`, `metadata_gen`, `uploader`, `analytics_collector`, `performance_analyzer` — 20 containers, all healthy as of the last deploy.

### Known operational gotchas (process, not code)

- **Dokploy wipes `.env` on every git-triggered redeploy**, resetting it to an internal 11-line default and dropping all 6 secrets (`YOUTUBE_CLIENT_ID/SECRET/REFRESH_TOKEN`, `ANTHROPIC_API_KEY`, `ELEVENLABS_API_KEY`, `KIE_API_KEY`). Always check `wc -l .env` after a deploy (18-19 lines = healthy, 11 = wiped) and restore before rebuilding.
- The local dev `.env` on the Windows machine used for this project has **local-only values** for `POSTGRES_HOST` (`localhost`) and `REDIS_URL` (`redis://localhost:6379/0`) that are wrong for the VPS's Docker network (must be `postgres`/`redis://redis:6379/0` there) — if `.env` is ever restored on the VPS from that local copy, fix those two lines immediately after (`sed -i 's|^POSTGRES_HOST=.*|POSTGRES_HOST=postgres|; s|^REDIS_URL=.*|REDIS_URL=redis://redis:6379/0|' .env`) before rebuilding/recreating.
- A full-stack `--force-recreate` can recreate the `postgres` **container** (not the volume — data is safe) if `.env`'s Postgres vars differ from what's currently running; if a genuine password mismatch happens, it can be fixed without data loss via `docker exec <postgres> psql -U ytsystem -d ytsystem -c "ALTER USER ytsystem WITH PASSWORD '<value now in .env>';"` (works passwordless from inside the container).
- Always pass the correct compose project name explicitly (`-p ytsystem-ytsystem-dzhghz` here, `-p vidpulse` for VidPulse) when running `docker compose` manually — omitting `-p` lets Compose default to the directory's basename (`code` for both repos on this VPS), which can create a **second, colliding stack** with fresh empty volumes instead of touching the real one.

## Pilot niche decided (M1)

**`psychology_behavior_daily` / US** (score 74.9, clears the CLAUDE.md §5.2 ≥70 pilot threshold in all 6 scored countries, 71.4-75.2). Daily psychology/human-behavior explainer format (cognitive biases, relationships, social dynamics), AI voiceover + AI-generated visuals, no on-camera talent. See ADR 0002-0004 for the full scoring history (started at 8 static evergreen topics, none cleared 70; redesigned to trend-reactive daily-format categories across 6 top-RPM English countries; broadened to 6 categories; psychology won decisively).

## M1 scaffold (Phase 1 Intelligence)

| Service | Cron cadence | Writes | Notes |
|---|---|---|---|
| `services/trend_collector` | daily 03:00 | `trend_snapshots` | Google Trends (`pytrends`) + YouTube `mostPopular`. pytrends is rate-limited from this VPS's IP (429s) — YouTube half works, Trends half falls back to a search-volume proxy (see `docs/open-questions.md` #4). |
| `services/platform_watcher` | 03:15/15:15 | `policy_updates` | YouTube Official Blog RSS + Creator Insider channel RSS + one real Claude call per new entry (Turkish summary + relevance). |
| `services/niche_analyzer` | daily 04:00 | `niche_scores` | CLAUDE.md §5.2 weighted scoring model, 6 categories × 6 countries. |
| `services/report_builder` | weekly Mon 05:00 | `data/bulletins/<ISO-week>.md` | Weekly bulletin per CLAUDE.md §5.4, now includes AI-summarized policy updates. |

`shared/youtube_client.py`: OAuth-based Data API v3 wrapper (quota-gated via `shared/quota.py`) **plus** a YouTube Analytics API surface (`get_video_analytics`, separate quota system, used by `analytics_collector`). `config/rpm-benchmarks.yaml` + `config/niches.yaml` ground the Phase 1 scoring model.

## M0 scaffold (bootstrap)

Base infra: `postgres` (state+metrics), `redis` (arq queue+cache), `dashboard` (FastAPI), `worker` (legacy noop), `scheduler` (arq cron-only, enqueues onto each service's own queue — see `docs/adr/0002-phase1-service-topology.md`). Env vars loaded via `shared/config.py` (pydantic-settings) from `.env`. Postgres schema starts at `alembic/versions/0001_initial.py` (`videos` + `state_transitions`); latest migration is `0013` (see `alembic/versions/`) — always run `alembic upgrade head` after a deploy that adds one.

Shared layer (`shared/`): `config.py`, `db.py`, `models.py` (ORM — `Video`, `StateTransition`, `TrendSnapshot`, `PolicyUpdate`, `NicheScore`, `VideoAnalytics`, `PerformanceLesson`), `queue.py`, `quota.py`, `llm_client.py` (Claude adapter), `youtube_client.py`, `vidpulse_client.py`.

**Finding at session start (2026-07-24):** the repo was completely empty except `CLAUDE.md` — no compose file, no git repo, none of the infrastructure CLAUDE.md §3 described as already existing. M0 proceeded as a from-zero bootstrap rather than a migration. (See `docs/open-questions.md` #1 for the original discrepancy note.)

## See also

- `docs/open-questions.md` — anything still genuinely unresolved.
- `docs/adr/` — one ADR per architectural decision, numbered in order (currently through `0014`).
