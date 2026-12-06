# script_gen

Turns the oldest pending `IDEA`-state video into a full narration
script, per `prompts/script_gen/v1.md`: grounds every factual claim in
`config/psychology_sources.yaml`'s trusted concepts, explains them in
fully original wording (never quoting the source book), and structures
the script hook → concept → real-world resonance → close-the-loop.

Updates the video's `script` column and advances its state to
`SCRIPTED` (+ a `state_transitions` row).

Runs as its own arq worker on the `script_gen` queue (see
`docs/decisions/0002-phase1-service-topology.md`); `scheduler` enqueues
`generate_script` daily, shortly after `idea_gen`.

Run locally: `docker compose up script_gen`
