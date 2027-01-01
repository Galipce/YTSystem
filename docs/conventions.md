# Conventions

> Filled at bootstrap (2026-12-06). Only rules that are real: every rule here should be
> either enforced by tooling (preferred) or checked in review. Aspirations don't belong here.

## Language
- Chat language (interviews, sessions): Turkish
- Document language (docs/, specs, plans, ADRs, review and verify reports): English
- Always English (protocol, not prose): ANEW core files, template headings and field labels,
  `Status:` values (Draft / Approved / In progress / Shipped), `Approved by / on:`, `Source:`.
- Code identifiers, branch names, commit messages: English. Prompts sent to models: English unless
  the output is for the Turkish-speaking owner (e.g. dashboard summaries).
- Agent messages (handoff summaries, refusals, `Next:` lines): chat language; command names, file
  paths and protocol fields verbatim.

## Language & framework versions
Python 3.12 (`python:3.12-slim` images) · FastAPI 0.111 · arq 0.26 · redis-py 5.0 · SQLAlchemy 2.0
(async, asyncpg 0.29) · Alembic 1.13 · Pydantic 2 · pytest 8 + pytest-asyncio 0.23 · Postgres 16 ·
Redis 7 · ffmpeg (Debian package). Pin new dependencies at least to `x.y.*`
(`docs/security.md`, Dependencies). SDKs: anthropic 2.17 · openai 3.65 · nvidia-riva-client 2.28.

## Naming
- Service: `services/<snake_case>/` with `main.py` (arq `WorkerSettings`), `generator.py` (the
  work), `Dockerfile`, `requirements.txt`, `README.md`; registered in `docker-compose.yml`.
- Prompts: `prompts/<service>/v<N>.md` or `prompts/<service>/<channel_slug>_v<N>.md`; code names
  the version explicitly. A changed prompt is a new version file, not an edit of a live one.
- Every new service ships with its own Dockerfile, a healthcheck, a `README.md` and at least a
  smoke test, and gets `restart: unless-stopped` in `docker-compose.yml`.
- Per-channel config: `config/channels/<slug>/`; the `channels` table is the source of truth for
  values the code reads.
- Migrations: `alembic/versions/NNNN_<description>.py`, sequential.
- Tests: `tests/test_<topic>.py`, test names state the behavior (`test_a_paused_channel_...`).
- ADRs: `docs/decisions/NNNN-<title>.md` (next number via the ADR workflow).

## Error handling
- Classify before retrying: a permanent error (bad request, unknown model, content refused) is
  not retried; a transient one (timeout, 429, 5xx) is retried with backoff and falls through the
  provider chain (`shared/llm_client.py`, `_is_permanent`).
- A failed stage leaves the video in its current state with the reason logged; it never advances
  silently. Self-heal / stranded sweep re-trigger it.
- An optional step's failure never destroys the main output (a failed Shorts cut or thumbnail
  keeps the long-form video).
- Model output is untrusted input: parse leniently, then validate against the schema; a missing
  key is an error, not a default.
- Ops failures that need a human go to Telegram (`shared/notify.py`); secrets never appear in
  messages or logs.

## Data rules
- Timestamps are timezone-aware UTC.
- Primary keys are UUIDs.
- Record reality, then the DB: commit the DB right after the real-world action succeeds (e.g. the
  upload) and before best-effort follow-ups, so a later failure never desyncs DB and YouTube.
- Large media and caches never enter git (`data/`, rendered video); small text reports may.

## Known traps
- Dokploy wipes `.env` on every git-triggered redeploy (back to an 11-line default, all secrets
  gone) — after every deploy check `wc -l .env` and restore before rebuilding — from docs/current-state.md.
- The local `.env` has `POSTGRES_HOST=localhost` / `REDIS_URL=redis://localhost:6379/0` — wrong on
  the VPS (`postgres`, `redis://redis:6379/0`); fix both after restoring from a local copy — from docs/current-state.md.
- `docker compose` without `-p <project>` on the VPS creates a second, empty stack — always pass
  `-p ytsystem-ytsystem-dzhghz` (VidPulse: `-p vidpulse`) — from docs/current-state.md.
- Free models answer with prose, fenced blocks, Python `True`/`None` or bare `yes` instead of
  JSON — always go through `_loads_lenient` + schema check — from git history 2026-08/09.
- Free vision models can be no better than a coin flip — benchmark a model before it enters the
  vision chain (see `nvidia_vision_models` in `shared/config.py`) — from git history 2026-09.
- Magpie TTS rejects text over 400 chars; Kie.ai can return an empty result body — split narration
  and treat empty results as a named failure — from git history 2026-09.
- Each channel's OAuth consent screen must be "In production" — a "Testing" screen expires the
  refresh token in ~7 days; the scheduler checks every channel's token daily — from BR-5 / plan 0007.
- YouTube's metadata limits and the channel's metadata rules live only in `shared/youtube_metadata.py`,
  checked on the text YouTube receives (chapter lines, the Short footer included); never cut a field
  to fit — send it back or block it — from plan 0008.
- Each image copies only what its Dockerfile names, while tests see the whole repo: code in `shared/`
  that reads `config/` works in every test and silently finds nothing in an image without it (the
  scheduler and quality_gate images lacked `config/channels/`, so every topic rule read as "no
  list"). Fail loudly on a missing folder and add the COPY to every image that runs the code —
  `tests/test_concepts.py` scans the Dockerfiles — from plan 0013 (fix round 1, N-1).
- A channel's look (`look.yaml`), episode structures (`structures.yaml`) and publishing hour
  (`calendar.yaml`) live in `config/channels/<slug>/`, never in code or the `channels` table: a
  new channel needs all three of its own (the code refuses a missing look or structures file), a
  look or structure changes with an edit there and a deploy, a structure id is never reused once
  videos recorded it, and `scripts/audit_channel.py` flags anything two channels share — from
  plan 0019.
- Two channels must never reach the same YouTube channel (the wrong brand account picked at
  consent): channel setup refuses both — from plan 0007 (review round 1, M-2).
- openai 3.x builds on `httpx2`, a separate package from the project's `httpx==0.27.*` — a test
  double for an openai error needs a real `httpx2.Response` with a request — from fix B-1 review.
- Text and vision follow different switches: `TEXT_PROVIDER=anthropic` moves only text to Claude;
  emptying `ANTHROPIC_BASE_URL` would also send vision straight to Anthropic, unbenchmarked (spec
  0005) — from plan 0002.
- The Anthropic SDK raises `httpx2` errors too (like openai 3.x) — a test double for
  `anthropic.BadRequestError` needs an `httpx2.Response` with a request — from plan 0002.
- `claude -p` uses `ANTHROPIC_API_KEY` whenever it is set, even when signed in with the
  subscription, and `--bare` ignores the subscription token — on `TEXT_PROVIDER=claude_code` the
  key stays empty and `--bare` is never passed (`claude_text` refuses to start with a key) — from
  plan 0003.
- The Claude Code CLI version is pinned in `services/claude_text/Dockerfile` (autoupdater off):
  its flags and JSON output are not a stable API; upgrade it deliberately and re-run the live smoke
  call — from plan 0003.
- `claude -p` words a refused key differently from the interactive CLI ("Failed to authenticate: OAuth token revoked"
  instead of "Please run /login"), and a new wording reads as a temporary failure — check
  `services/claude_text/runner.py::_SIGN_IN_RE` against code.claude.com/docs/en/errors when the CLI is upgraded — from plan 0031.
- HyperFrames and Chrome are pinned together in `services/scene_render/Dockerfile`; after an upgrade render one scene and
  look at it before deploying - the tests run without Chrome - from plan 0032.
- uvicorn keeps running a non-streaming request after its client disconnects — check
  `await request.is_disconnected()` before costly work (a CLI run, an allowance slot) — from plan
  0003 review round 1.
- Kokoro voice ids (`am_michael`, `bf_emma`) are not ElevenLabs or Magpie ids: on `TTS_PROVIDER=kokoro`
  `channels.tts_voice_id` must hold a Kokoro id (set via `KOKORO_VOICES` in
  `scripts/bootstrap_channels.py`), and no two channels share one — from plan 0004.
- Vision follows `VISION_PROVIDER`, text follows `TEXT_PROVIDER` — on `claude_code` an image goes to
  the CLI only as a stream-json user message (`--input-format stream-json`), and the stock-relevance
  check is always off (it would use up the daily allowance) — from plan 0005.
- quality_gate's image copies only `config/benchmarks/`, not all of `config/` — a new file the gate
  must read needs its own COPY line — from plan 0005 (A-1).
- Both uploads (long video and Short) always send `containsSyntheticMedia: true`; the video's
  `contains_synthetic_media` column is only the record metadata_gen keeps — never make the upload
  read it again — from plan 0006 (BR-6).
- Aware datetimes in the same `ZoneInfo` compare and add in wall-clock time (`dt + timedelta` and
  `<` ignore the offsets when the tzinfo is shared), so across a daylight-saving change they are off
  by an hour. For elapsed-time rules (lead times, timeouts) convert to UTC before adding or
  comparing; keep local time only for "the same hour every day" — from plan 0016 (review r1, Low-1).
- Telegram `sendMessage` refuses text over 4096 characters with a 400, and `notify_telegram` returns
  False instead of raising: split long reports (`shared/scorecard.py::split_message`) and never read
  False as "Telegram is down" — from plan 0021 (review r1, H-1).
- The YouTube Analytics `creatorContentType` dimension answers `shorts` / `videoOnDemand` (not the
  upper-case names in some docs), and a fake that returns what the code expects cannot catch it:
  probe a new Analytics query once, read-only, on the server before relying on it — from plan 0021
  (review r1, M-4).
- A script that runs against a database before its migration must not `select(<Entity>)` — every
  new mapped column is in the SELECT and Postgres refuses the query; select named columns — from
  plan 0023 (review r1, H-1).
- The Claude CLI's `--json-schema` returns an answer that breaks a schema constraint (e.g. a
  `maxLength` the model overshoots, or a value outside an `enum` - plan 0025, live sample run) as empty output ("no output", claude_text 503), not as an error
  naming the field, and tests fake the CLI so they never see it: keep such limits out of the schema,
  check them in code and ask again with the reason — from plan 0023 (sample run, S-1).

## Enforced by tooling
- `scripts/check`: the whole pytest suite in Docker, with networking disabled (no test can call a
  real API) and the repo mounted read-only (`docs/testing.md`).
- `tests/test_queue_isolation.py`: no two workers share a queue.
- `tests/test_requirements_pinned.py`: every requirement carries a version specifier.
- No linter/formatter yet (`ruff` is backlog B-5).
