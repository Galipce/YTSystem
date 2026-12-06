# trend_collector

Collects demand signals for niche_analyzer (CLAUDE.md section 5.1/5.2):
Google Trends rising queries (via `pytrends`, keyed off `config/niches.yaml`
keyword seeds) + a YouTube `mostPopular` US trending snapshot (via
`shared.youtube_client`). Writes rows to the `trend_snapshots` table.

Runs as its own arq worker on the `trend_collector` queue (see
`docs/decisions/0002-phase1-service-topology.md`); `scheduler` enqueues
`collect_trends` on a cron.

**Known risk:** Google Trends via `pytrends` is an unofficial scraper and
commonly gets rate-limited or CAPTCHA'd from datacenter IPs. Failures are
logged and skipped per-keyword rather than crashing the job — if the
bulletin looks thin on Google Trends data, check the worker logs first.

Run locally: `docker compose up trend_collector`
