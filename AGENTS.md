# AGENTS.md — Project Rules

**YTSystem** runs faceless YouTube channels end to end: research → script → assets → assembly → quality
gates → human review → unlisted upload → analytics feedback. Python 3.12 services on arq/redis + Postgres,
docker-compose on a VPS. Goals and the zero-cost principle: `docs/domain.md`. Live state: `docs/current-state.md`.
**YouTube policy guardrails (domain.md, invariants) outrank cost, speed and every feature.**

## Operating mode

**Mode: lite** — bootstrap sets `lite` or `strict` (`workflows/README.md`); every workflow honors its gates.
**Approvals: auto** — after the human approves the spec, plan approval and triage follow the independent reviewer's
recommendation; ship, a Critical finding and a sensitive area stay human; `human` restores four human gates (ANEW-0013).
**Start work** with `/new-feature` in lite (it chains the segments and asks at each human gate) or with
`/analyze` in strict (one segment per role). Segment commands always stop (`workflows/segments.md`).
**Language: chat=tr · docs=en** — bootstrap sets `chat=<xx> · docs=<xx>`; protocol fields stay English (`docs/conventions.md`).
Every chat message to the owner is in Turkish — status notes, questions, summaries, handoffs —
even when the skill prompt, the subagent report or the tool output is English; only a report
pasted verbatim, protocol fields and command names stay English. Files stay English.

## Invariant rules (these survive bootstrap — never delete or weaken them)

1. **No spec, no code.** Every piece of work starts as a spec in `specs/active/` (from `specs/TEMPLATE.md`).
2. **Plan before build.** The plan is approved before any code is written — by a human, or under `Approvals: auto` by the recorded result of an independent plan check.
3. **The producer never verifies its own work.** Review and QA run in a separate session or a read-only subagent, working from files (diff + spec), never from the builder's chat.
4. **Evidence over claims.** "Done" requires `scripts/check` green and every acceptance criterion mapped to proof. Never claim completion without showing evidence.
5. **Tests are protected.** Weakening asserts, deleting or skipping tests to get to green is forbidden — always.
6. **Proposal rule.** Every question, option, or finding comes with your own recommendation and rationale. Nothing is applied without approval: the human's, or the recorded `auto` decision where the Approvals rule allows it.
7. **Shipped specs are immutable.** Files under `specs/done/` are never edited.
8. **Uncertainty is surfaced, not assumed.** On ambiguity or a docs/code conflict: stop and use the matching recovery ramp (`prompts/recovery/`).

## Where things live

| What | Where |
|---|---|
| Architecture & boundaries | `docs/architecture.md` |
| Domain language, business rules, policy guardrails, cost principle | `docs/domain.md` |
| Coding conventions · known traps | `docs/conventions.md` |
| Testing rules | `docs/testing.md` |
| Security rules | `docs/security.md` |
| Git & branching rules (merge to `master` = production deploy) | `docs/git.md` |
| Decisions (ADRs) · roles (who may do what) | `docs/decisions/` · `docs/roles/` |
| Specs & plans | `specs/active/` · `specs/plans/` · shipped → `specs/done/` · deferred findings → `specs/backlog.md` |
| Processes & gates · prompts & recovery ramps | `workflows/` · `prompts/` (service prompts: `prompts/<service>/`) |
| Every command: what it does, where it stops, lite vs strict | `docs/commands.md` |
| The single verification command (runs in Docker) | `scripts/check` |
