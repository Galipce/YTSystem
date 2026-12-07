# ADR 0022 — Compliant model stack: Claude Haiku 5.5 + self-hosted Kokoro-82M, $15/month cap

- Status: Accepted — superseded for text by ADR 0023 (subscription via Claude Code CLI); Kokoro TTS
  implemented by spec 0004; vision moved to the subscription by spec 0005, where Haiku failed the
  first benchmark (2026-12-07), so the coherence check stays off
- Date: 2026-12-07

## Context
Text, vision and TTS currently run on build.nvidia.com (NIM) trial keys. Their terms allow "limited
trial purposes only and without use of the API Service or Generated Content in production" (§1.2)
and "internal testing and evaluation purposes, not in production" (§1.4) — `docs/open-questions.md`
#9. A channel that earns is production, so the governing goal (`docs/domain.md`) cannot be met on
NIM. Research with sources: `data/strategy_report_2026-12-06-stack.md`. The owner wants cost as close
to zero as possible.

## Decision
- **Text and vision:** Claude Haiku 5.5 (`claude-haiku-5-5`) through the official `anthropic` SDK,
  called directly (no proxy). JSON tasks use `effort="low"`. Haiku replaces the vision relevance /
  coherence check only after a benchmark on the existing labelled cases shows it is at least as
  accurate as the current chain; the gate is never loosened to make it pass.
- **TTS:** Kokoro-82M (Apache-2.0), self-hosted in its own container with a CPU limit, behind the
  same `synthesize(text) -> bytes` contract as `shared/nvidia_tts.py`. The provider is chosen by a
  setting, and a fallback switch happens per video so one video never mixes voices. The owner
  approves voice samples before the first upload.
- **Cost cap:** Anthropic API on prepaid credit, auto-reload off, **$15/month** ceiling (about 4× the
  expected $2–4), Telegram alert at 70% of the month's spend.
- NIM keys are removed from production configuration once the migration ships.

## Consequences
- Buys: generated content we may use commercially (Anthropic Commercial Terms: customer owns
  Outputs; no training on customer content); zero-cost TTS with a clear licence; a predictable bill.
- Costs: ~$2–4/month (prepaid minimum $5); one text provider with no fallback chain yet; Kokoro
  competes for CPU with live streaming and VidPulse; the channel voice changes (Magpie → Kokoro);
  espeak-ng (GPL) runs as a separate process inside the TTS container.

## Alternatives considered
- **Stay on NIM:** violates its terms in production.
- **Gemini free tier:** inputs open to human review and product use, unpublished limits.
- **OpenRouter `:free`:** repo history shows 402/410 failures; model licences unverified one by one.
- **ElevenLabs free plan:** no commercial licence.
- **Self-hosted 8B LLM on CPU:** ~1–2.5 CPU hours per video (estimate) with weak quality.
- **Sonnet 5.5 for script_gen:** ~$5–7/month extra; revisit if Haiku scripts fail review.

## Revisit triggers
- Monthly spend passes 70% of the cap two months in a row.
- Haiku fails the vision benchmark, or owner rejects ≥ 3 of 10 scripts for quality.
- Anthropic price change, or Kokoro licence change.
- Owner rejects the Kokoro voice samples → Google Cloud TTS Chirp 3 HD fallback with a 900k
  characters/month stop in code.
