# report_builder

Renders the weekly bulletin (CLAUDE.md section 5.4): the latest
`niche_analyzer` run's top 3 candidates (with the >= 70 pilot-channel
decision rule applied), recent trend signals, and recent platform/policy
updates. Writes `data/bulletins/<ISO-year>-W<ISO-week>.md`.

`data/` is a persistent docker volume (not committed to git — see
CLAUDE.md section 7), so bulletins survive redeploys but aren't versioned
in the repo. Copy out anything worth keeping long-term.

Runs as its own arq worker on the `report_builder` queue (see
`docs/decisions/0002-phase1-service-topology.md`); `scheduler` enqueues
`build_report` weekly, after `niche_analyzer` has run.

Run locally: `docker compose up report_builder`
