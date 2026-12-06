# idea_gen

Generates one daily video brief for `psychology_behavior_daily`, per
`prompts/idea_gen/v1.md`: reads real `trend_snapshots`/`policy_updates`
signals, the last 10 briefs (to avoid repeating a concept anchor), and
`config/psychology_sources.yaml`'s trusted-concept list, then asks
Claude (`shared/llm_client.py`, structured JSON output) for a brief —
concept anchor, source, angle, title, hook direction, and why it isn't
a repeat.

Writes a new `videos` row in state `IDEA` + a `state_transitions` row.

Runs as its own arq worker on the `idea_gen` queue (see
`docs/decisions/0002-phase1-service-topology.md`); `scheduler` enqueues
`generate_idea` daily, before `script_gen` runs.

Run locally: `docker compose up idea_gen`
