# ADR 0002: Phase 1 service topology (M1)

**Status:** Accepted
**Date:** 2026-07-24

## Context

CLAUDE.md §8 requires every new service to ship its own Dockerfile, healthcheck, README, and smoke test. ADR 0001 already split arq into `worker` (queue-consumed jobs) and `scheduler` (cron-only). M1 adds four Phase 1 services (trend-collector, platform-watcher, niche-analyzer, report-builder) that all need periodic execution.

## Decision

Each Phase 1 service is its own arq worker container with a **dedicated `queue_name`** (`trend_collector`, `platform_watcher`, `niche_analyzer`, `report_builder`). `scheduler` remains the single cron trigger point: its cron jobs `enqueue(job_name, _queue_name=<service>)` instead of doing the work themselves. A job enqueued for one service's queue can only be picked up by that service's worker — no cross-service job stealing, no shared function registry to keep in sync.

## Consequences

- One centralized schedule (`scheduler/main.py`) stays the only place cron timing is defined, even as service count grows.
- Each service scales/fails independently and gets its own image, satisfying the CLAUDE.md §8 per-service container mandate.
- `shared/queue.py`'s `enqueue()` takes an optional `queue_name`; arq's default queue is left for ad-hoc jobs (M0's `noop` on `worker`).
