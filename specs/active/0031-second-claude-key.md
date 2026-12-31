# Spec 0031 — A second Claude key takes over when the first is refused (mini)

- Status: In progress
- Mode: lite
- Plan: `specs/plans/0031-plan.md`
- Self-critique: done
- Sensitive area: secrets (a second subscription token)
- Source: owner, chat 2026-12-31 ("yeni bir key tanımlayacağım ama eğer birinde hata olursa diğerini denesin"; key type chosen the same day: a subscription key, not a paid API key)
- Supersedes: 0003's single token only; every other rule of 0003 and ADR 0023 stands

## Intent
All text production stopped on 2026-12-31 at 00:26 UTC because the one Claude account behind the
server refused every request ("Your organization has disabled Claude subscription access"). The
owner will add a second subscription key of their own, so that one refused key no longer stops
the pipeline.

## Changed behavior
- [ ] CB-1 — Two keys can be set: `CLAUDE_CODE_OAUTH_TOKEN` and, optionally,
  `CLAUDE_CODE_OAUTH_TOKEN_2`. When the key in use is refused (sign-in failed, key expired or
  invalid, or subscription access disabled for its account), the same request is tried at once with
  the other key, and the caller gets that answer as if nothing had happened.
- [ ] CB-2 — The key that worked stays in use. A refused key is left out for one hour and then tried
  again; a restart of the service also tries it again. With both keys usable, the first one is used.
- [ ] CB-3 — When a key is refused, the owner gets one Telegram message that names the variable, the
  reason and whether the other key took over; no second message until that key has worked again.
  The key itself is never in a message, a log line or an answer.
- [ ] CB-4 — When every key that is set is refused, the request fails with a sign-in failure that says so and
  is not repeated. "Subscription access disabled" counts as a sign-in failure (today it counts as
  a temporary error and is tried twice).

## Preserved behavior
- [ ] PB-1 — With only the first key set, everything works as today; with only the second set, that one is used.
- [ ] PB-2 — A usage limit still pauses all text work until it resets, on both keys: the second key is
  for a refused key, not for more usage (ADR 0023: ordinary, individual use).
- [ ] PB-3 — Every attempt, with either key, counts toward the one daily allowance; without room for
  the second attempt it is not made.
- [ ] PB-4 — Timeouts, overload and invalid answers are handled as today and never switch the key.
- [ ] PB-5 — One CLI run at a time; the CLI still gets only the allow-listed environment and one
  key, and the service still refuses to start with `ANTHROPIC_API_KEY`.

## Out of scope
- A paid API key as the second key (declined by the owner, ADR 0023).
- More than two keys, or entering keys on the dashboard.

## Definition of Done
- [ ] `scripts/check` green
- [ ] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [ ] Criterion ↔ evidence table complete for CB-* **and** PB-*
- [ ] Spec moved to `specs/done/` (immutable there)
