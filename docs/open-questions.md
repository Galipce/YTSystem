# Open Questions

## 1. CLAUDE.md §3 references existing docker-compose infra that isn't present

CLAUDE.md says redis/worker/scheduler containers already exist and instructs preserving them. The repo directory contains only `CLAUDE.md` — no compose file, no services, no `.git`. Need confirmation from the user:

- Is there a prior version of this project elsewhere (different path, different machine, not yet cloned/pulled) that should be brought in before M0 scaffolding starts?
- Or is CLAUDE.md describing the *target* state prematurely and M0 should genuinely bootstrap from zero?

Until answered, M0 work proceeds as a from-zero bootstrap (see `docs/current-state.md`).
