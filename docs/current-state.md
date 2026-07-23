# Current State — M0 Inventory

> Generated per CLAUDE.md §3/§9 (M0 milestone). Section "Finding" below reflects the repo as found on 2026-07-24 (empty, pre-scaffold). Section "M0 scaffold" reflects what was subsequently built in the same session, after the user chose to bootstrap from zero.

## M0 scaffold (current)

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

Not yet built (M1+ scope): any `services/*` agent (trend_collector, platform_watcher, competitor_scout, niche_analyzer, ai_model_scout, report_builder, idea_gen, script_gen, originality_gate, asset_gen, assembler, thumbnail_gen, metadata_gen, uploader, analytics_collector, performance_analyzer), real prompts, real config values, real cron jobs beyond the heartbeat placeholder.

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
