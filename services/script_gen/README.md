# script_gen

Turns the oldest pending `IDEA`-state video into a full narration
script, per `prompts/script_gen/v1.md`: grounds every factual claim in
`config/psychology_sources.yaml`'s trusted concepts, explains them in
fully original wording (never quoting the source book), and structures
the script hook → concept → real-world resonance → close-the-loop.

Updates the video's `script` column and advances its state to
`SCRIPTED` (+ a `state_transitions` row).

Spec 0014 (BR-22): for a channel with `config/channels/<slug>/format.yaml`
the prompt is `prompts/script_gen/<slug>_v<n>.md` and the answer is checked
by code (`shared/format_rules.py`) — word range, the first 75 words, the
Shorts' first sentence. Any break gets one rewrite with every reason, on top
of the previous answer (spec 0027);
still breaking, the video is `REJECTED` and replaced at once (spec 0011).
A passing script is marked `videos.format_rules = "0014"`.

Runs as its own arq worker on the `script_gen` queue (see
`docs/decisions/0002-phase1-service-topology.md`); `scheduler` enqueues
`generate_script` daily, shortly after `idea_gen`.

Spec 0024: on top of the spec 0014 opening checks, `shared/format_rules.hook_breaks` - no
background opener on both channels, a number in Delta Ledger's first sentence, Mind Patterns'
concept within the first 40 words; same one-rewrite path. Prompts: the highest version per channel
(Delta Ledger v7, Mind Patterns v6 since spec 0029).

Run locally: `docker compose up script_gen`

Spec 0028: the answer also names the sentence carrying each Story Diamond corner (value, emotion,
curiosity, proof); `shared/story_diamond.py` looks them up in the script and the history line says
what is missing. A missing corner never causes a rewrite or a rejection by itself.

Spec 0030 (BR-26): the same worker runs `check_facts` (`facts.py`, rules in `shared/fact_check.py`, prompts in
`prompts/fact_check/`) after the originality gate: the script, the Short, the title drawn on screen and the
closing line are checked with a web search, corrected once and checked again. Nothing is narrated before it
is finished.
