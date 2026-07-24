# Current State — M0/M1 Inventory

> Generated per CLAUDE.md §3/§9. Section "Finding" below reflects the repo as found on 2026-07-24 (empty, pre-scaffold). "M0 scaffold" and "M1 scaffold" reflect what was subsequently built, in order, in the same ongoing engagement.

## M1 scaffold (current — Phase 1 Intelligence MVP) — PILOT NICHE DECIDED

**Decision: `psychology_behavior_daily` / US** (score 74.9, clears the CLAUDE.md §5.2 ≥70 pilot threshold — in fact clears it in all 6 scored countries, 71.4-75.2). Daily psychology/human-behavior explainer format (cognitive biases, relationships, social dynamics), narrated with AI voiceover + stock/abstract visuals — no on-camera talent, very low production complexity, very high demand signal (avg. top-search view count over the 3M cap), weak competition (avg. subscriber count low relative to view counts). This is the input M2 should build its first pipeline against.

How this was reached (see ADR 0002-0004 for full rationale): M1 originally scored 8 static evergreen topics US-only — nothing cleared 70. Redesigned to trend-reactive daily-format categories scored across 6 top-RPM English countries (US/AU/CA/NZ/IE/GB) — finance_markets_daily hit 69.3/US, just under. User asked to research beyond finance; broadened to 6 categories (finance, AI/tech, science, psychology, trending culture, true crime) scored empirically — psychology_behavior_daily won decisively, not a borderline call.

Four dedicated-queue arq services power this (`docs/adr/0002-phase1-service-topology.md`), each its own container/Dockerfile, triggered by `scheduler`'s cron jobs enqueuing onto each service's queue:

| Service | Cron cadence | Writes | Notes |
|---|---|---|---|
| `services/trend_collector` | daily 03:00 | `trend_snapshots` | Google Trends (`pytrends`) + YouTube `mostPopular`, across all 6 geos. pytrends is rate-limited from this VPS's IP (429s) — YouTube half works, Trends half doesn't currently. |
| `services/platform_watcher` | every 12h | `policy_updates` | YouTube Official Blog RSS + Creator Insider channel RSS. No AI summarization yet (see open-questions). |
| `services/niche_analyzer` | daily 04:00 | `niche_scores` | CLAUDE.md §5.2 weighted scoring model, 6 categories × 6 countries = 36 combos/run; competition + demand-fallback from one YouTube `search.list` call per combo. |
| `services/report_builder` | weekly Mon 05:00 | `data/bulletins/<ISO-week>.md` | Renders the CLAUDE.md §5.4 weekly bulletin from the above. |

`shared/youtube_client.py` (new): OAuth (client_id/secret/refresh_token, not a plain API key) wrapper over Data API v3, quota-gated through `shared/quota.py`. `config/rpm-benchmarks.yaml` + `config/niches.yaml` (6 categories × 6 geos) ground the scoring model (sources cited in the yaml). `dashboard`'s `/api/niches` now serves real `niche_scores` rows, visualized as a chart + tables.

**End-to-end verified live on the VPS** (all 9 containers healthy, migrations 0002+0003 applied): real rows in all three new tables, real bulletins generated, `/api/niches` serves them publicly, dashboard renders them as a bar chart + breakdown tables.

**Known issue found during verification, now fixed in code:** `trend_snapshots.keyword` was originally `VARCHAR(255)` and overflowed on real Google Trends "rising" query text (some are full sentences) — widened to `Text` in migration `0003_widen_trend_keyword.py`.

**Operational gotcha (unresolved, process not code):** Dokploy regenerates this VPS's `.env` from its own internally-stored config on every auto-deploy, silently discarding any vars added by directly editing the file over SSH. The three `YOUTUBE_CLIENT_ID`/`YOUTUBE_CLIENT_SECRET`/`YOUTUBE_REFRESH_TOKEN` vars were added by direct file edit to unblock verification, but **will not survive the next deploy** unless also added through the Dokploy web UI's environment settings for this app. Do that before relying on the scheduled cron jobs long-term.

## M0 scaffold

Services (docker-compose.yml):

| Service | Image/build | Purpose | Healthcheck |
|---|---|---|---|
| `postgres` | postgres:16-alpine | state + metrics store | `pg_isready` |
| `redis` | redis:7-alpine | queue (arq) + cache | `redis-cli ping` |
| `dashboard` | `dashboard/Dockerfile` (FastAPI) | `/health`, `/api/niches`, `/api/pipeline`, placeholder UI | HTTP GET `/health` |
| `worker` | `worker/Dockerfile` (arq) | consumes video-job queue; ships one `noop` function | redis ping |
| `scheduler` | `scheduler/Dockerfile` (arq cron-only) | periodic triggers; ships one 5-min `heartbeat` cron | redis ping |

Env vars (`.env.example`): `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_HOST`, `POSTGRES_PORT`, `REDIS_URL`, `YOUTUBE_API_KEY`, `YOUTUBE_DAILY_QUOTA_UNITS`, `DASHBOARD_PORT`. Loaded via `shared/config.py` (pydantic-settings).

Postgres schema (`alembic/versions/0001_initial.py`): `videos` (state machine per CLAUDE.md §4) + `state_transitions` (audit log of every state change).

Shared layer (`shared/`): `config.py` (settings), `db.py` (async engine/session), `models.py` (ORM), `queue.py` (arq pool + enqueue helper), `quota.py` (YouTube API quota guard, cache-first per §8).

Not yet built (M2+ scope): `competitor_scout`, `ai_model_scout` (Phase 1 stragglers — M1 only required trend_collector/platform_watcher/niche_analyzer/report_builder), and all Phase 2 pipeline services (idea_gen, script_gen, originality_gate, asset_gen, assembler, thumbnail_gen, metadata_gen, uploader, analytics_collector, performance_analyzer). See "M1 scaffold" above for what M1 added.

Verification done this session (see `docs/adr/0001-bootstrap-stack.md` for the stack decisions behind this): `docker compose config` — validated via YAML parse (docker CLI unavailable locally); `pytest tests/` — 5 passed, 2 skipped locally (postgres/redis-dependent tests skip cleanly when those services aren't running).

**End-to-end deployment verified on the production VPS** (Contabo, `docker.galipbadem.com`, managed via Dokploy): all 5 containers (`postgres`, `redis`, `dashboard`, `worker`, `scheduler`) built and reached `healthy` status. `GET /health` on the public dashboard URL returns `{"status":"ok"}`. `alembic upgrade head` was run inside the `dashboard` container and created `videos` + `state_transitions` + `alembic_version` tables in the deployed Postgres — confirmed via `\dt`. Note: this VPS also hosts unrelated projects (`momoandbobo`, `petrichor`) under the same Dokploy instance — scope any future ops commands to the `ytsystem-*` containers only.

## Finding: infrastructure described in CLAUDE.md §3 did not exist at session start

CLAUDE.md §3 states: *"docker-compose ile: redis (queue + cache), worker (video jobs), scheduler (cron/periodic tasks) + diğer containerlar"* and instructs to inventory `docker-compose.yml` on first session.

Actual repository contents at `c:\Users\galip.badem\Documents\GitHub\YTSystem`:

```
/
└── CLAUDE.md
```

That is the entire tree. There is:
- No `docker-compose.yml` (or any compose file under any name/extension).
- No `services/`, `dashboard/`, `shared/`, `config/`, `prompts/`, `data/`, `tests/` directories.
- No `.env` / `.env.example`.
- No git repository initialized (`.git` absent).
- No redis, worker, or scheduler container definitions anywhere on disk.

**Conclusion:** the "mevcut" (existing) infrastructure referenced in CLAUDE.md §3 is either aspirational/stale documentation, or the actual project files live somewhere else and this directory was set up fresh with only the constitution file. No containers, services, or env vars can be inventoried because none exist yet. This is not a state-migration scenario — M0 starts from an empty slate.

## What this means for M0

Per CLAUDE.md §9, M0 scope is:
1. ~~Compose envanteri~~ → N/A, nothing to inventory (this doc records that finding instead).
2. Postgres + shared queue layer — not yet built.
3. Dashboard skeleton — not yet built.

Recommend treating M0 as "bootstrap from zero" rather than "migrate existing setup": scaffold `docker-compose.yml` with redis + postgres + a dashboard skeleton, following the target repo structure in CLAUDE.md §7, rather than trying to reconcile with a non-existent prior setup.

## Open question logged

See [`docs/open-questions.md`](./open-questions.md) — discrepancy between CLAUDE.md §3 and actual repo state.
