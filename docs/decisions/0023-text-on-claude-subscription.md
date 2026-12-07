# ADR 0023 — Production text on the owner's Claude subscription through the Claude Code CLI

- Status: Proposed
- Date: 2026-12-07

## Context
ADR 0022 moved production text to Claude Haiku 5.5 on the paid Anthropic API with a $15/month cap
(spec 0002, shipped). The owner already pays for a Claude subscription and does not want to pay for
the API on top of it. The stack now runs on the owner's home Linux server with `docker compose`
(`docs/open-questions.md` #10), for the owner's own channels only.

Anthropic's terms, checked 2026-12-07:
- `claude setup-token` makes a one-year token tied to the subscription, documented "for CI
  pipelines, scripts, or other environments where interactive browser login isn't available"
  (https://code.claude.com/docs/en/authentication).
- Subscription sign-in "is designed to support ordinary use of Claude Code and other native
  Anthropic applications"; an end user may sign in to "the unmodified Claude Code binary with their
  own Claude subscription". Products built on the Agent SDK must use an API key, and nobody may
  "route requests through Free, Pro, Max, or Ultra plan credentials on behalf of their users".
  Plan limits "assume ordinary, individual usage"; Anthropic may enforce "without prior notice"
  (https://code.claude.com/docs/en/legal-and-compliance).

## Decision
Production text runs on the owner's subscription: the pipeline calls the unmodified Claude Code CLI
in print mode, authenticated with a `claude setup-token` token. It never uses the Agent SDK, never
`--bare` (which ignores the token), and the host carries no `ANTHROPIC_API_KEY` (the CLI would bill
the API instead). Use stays personal and low-volume: a daily request cap, few requests at a time,
a Telegram alert near the cap, and a plan-limit error pauses text work until the limit resets
instead of retrying. The spec 0002 API path stays in the code as a fallback, switched off.

This replaces ADR 0022 for text only. Kokoro TTS and the vision benchmark stand as written there.

## Consequences
- Text costs nothing beyond the subscription the owner already pays.
- The pipeline shares the subscription's 5-hour and weekly limits with the owner's own Claude use:
  a busy pipeline day can lock the owner out, and a heavy owner day can stall the pipeline.
- "Ordinary, individual usage" has no number; Anthropic may change or enforce the rule without
  notice. The daily cap keeps volume small, and the API path can be switched back on with one
  setting.
- Each text request starts a CLI process: slower and heavier than an SDK call on a 5 GB machine.
- Spend is no longer measured in dollars; the spec 0002 ledger does not apply on this path.

## Alternatives considered
- **Anthropic API (ADR 0022, spec 0002):** clean terms and an exact cost, but the owner declined
  paying for the API in addition to the subscription.
- **Agent SDK with the subscription token:** forbidden by the terms quoted above.
- **build.nvidia.com:** trial terms forbid production (`docs/open-questions.md` #9).

## Revisit triggers
- Anthropic changes the terms for subscription use in scripts, or warns the account.
- Plan-limit pauses delay videos more than once a week, or the owner is locked out of their own use.
- Monetization starts paying more than the API would cost — then the API path is the cleaner choice.
