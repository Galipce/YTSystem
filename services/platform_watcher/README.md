# platform_watcher

Tracks YouTube's official policy/algorithm signals (CLAUDE.md section 5.1):
YouTube Official Blog RSS (`blog.youtube/rss`) + Creator Insider's channel
RSS feed. New entries (deduped by URL) land in `policy_updates`.

Runs as its own arq worker on the `platform_watcher` queue (see
`docs/decisions/0002-phase1-service-topology.md`); `scheduler` enqueues
`watch_platform` on a cron.

**Scope note:** M1 stores raw title/link/publish-date only — no AI
summarization yet (needs an LLM API key not currently provisioned; see
`docs/open-questions.md`). Neal Mohan's annual letters/keynotes aren't
covered either — there's no dedicated feed for those, so they're a
manual/best-effort addition for later, not automated here.

Run locally: `docker compose up platform_watcher`
