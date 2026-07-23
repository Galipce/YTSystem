# ADR 0001: Bootstrap stack choices (M0)

**Status:** Accepted
**Date:** 2026-07-24

## Context

M0 bootstraps the repo from zero (see `docs/current-state.md`). CLAUDE.md §8 leaves the queue choice open ("Celery veya arq (redis üstünde)") and mandates an ADR for architecture decisions.

## Decisions

1. **arq, not Celery**, for the task queue. Both sit on redis, but arq is native asyncio and needs no extra broker/result-backend beyond the redis we already run. The rest of the stack (FastAPI, async SQLAlchemy) is asyncio-first, so arq avoids mixing sync (Celery/kombu) and async execution models.
2. **SQLAlchemy (async) + asyncpg + Alembic** for Postgres. Typed models, standard migration tooling, async-native driver.
3. **Two arq containers instead of one**: `worker` runs queue-consuming job functions; `scheduler` runs only arq `cron_jobs`. This matches the container split CLAUDE.md §3 already names and keeps periodic triggers from queuing behind long-running job execution.

## Consequences

- New services (M1+) that need background work import `shared.queue` and either register a function with `worker` or a cron job with `scheduler` — no new queue infra per service.
- Postgres schema changes go through Alembic migrations under `alembic/versions/`.
