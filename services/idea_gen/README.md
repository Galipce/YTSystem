# idea_gen

Generates one daily video brief for `psychology_behavior_daily`, per
`prompts/idea_gen/v1.md`: reads real `trend_snapshots`/`policy_updates`
signals, the last 10 briefs (to avoid repeating a concept anchor), and
the channel's `config/channels/<slug>/sources.yaml`, then asks
Claude (`shared/llm_client.py`, structured JSON output) for a brief —
concept anchor, source, angle, title, hook direction, and why it isn't
a repeat.

Spec 0013 (a channel with `concepts.yaml`, today Mind Patterns): the request lists only the
channel's unused concepts and non-retired sub-niches; the answer is checked (on the list, unused,
sub-niche in the concept's area) and refused before any script, retried once, then the channel
waits for the next idea cron slot (`channels.idea_refused_until`). The stored `concept_anchor` is
the list's canonical name and the brief's source comes from the list (`shared/concepts.py`).

Spec 0017 (a channel with `actors.yaml`, today Delta Ledger, prompt v3): the request lists the main
actors of the channel's last 8 long-form videos; an idea that names no main actor or repeats one
(`shared/actors.py` matching, the owner's `same_actor` groups included) is refused before any
script, retried once, then the channel waits for the next idea cron slot - logged, no Telegram.
The prompt is the channel's highest `prompts/idea_gen/<slug>_v<n>.md`.

Writes a new `videos` row in state `IDEA` + a `state_transitions` row.

Runs as its own arq worker on the `idea_gen` queue (see
`docs/decisions/0002-phase1-service-topology.md`); `generate_idea` is queued
by `shared.queue.trigger_idea_gen_if_room` under the spec 0011 limits (one video in production per
channel, 2 a day to review, nothing new while 2 wait); one job at a time, and a held channel makes no
Claude request.

Run locally: `docker compose up idea_gen`
