# niche_analyzer

Implements the CLAUDE.md section 5.2 scoring model (0-100, weights sum to
100): demand 25 (from `trend_snapshots`, falling back to a YouTube
search-volume proxy when Google Trends has no fresh data — see
`docs/open-questions.md` #4) + competition weakness 20 (one YouTube
`search.list` call per niche, cheapest representative keyword) +
RPM/geo value 20 (`config/rpm-benchmarks.yaml`) + producibility 15 +
policy risk (inverted) 10 + multilingual scalability 10 (both from
`config/niches.yaml`). Writes one row per niche to `niche_scores`.

Decision rule per CLAUDE.md: score >= 70 -> pilot channel candidate.

Runs as its own arq worker on the `niche_analyzer` queue (see
`docs/decisions/0002-phase1-service-topology.md`); `scheduler` enqueues
`analyze_niches` daily, after `trend_collector` has run.

Run locally: `docker compose up niche_analyzer`
