# Spec 0035 — The owner's planned ideas come first (mini)

- Status: In progress
- Mode: lite
- Plan: `specs/plans/0035-plan.md`
- Self-critique: done
- Sensitive area: none
- Source: owner, chat 2027-01-02: "2 kanal için de 20 şer video fikri hazırla ve yaptığın analize göre yapsın"

## Intent
Long-form videos made since December got 0 to 4 views in their first 7 days, and the channels choose each topic freely. The
owner wants 20 ideas per channel, chosen from a measurement of what people watch, and the channels to make those.

## Changed behavior
- [ ] CB-1 — A channel with `config/channels/<slug>/planned_ideas.yaml` makes the first listed idea that was never tried; subject, search term and sub-niche are the listed ones whatever the model answers.
- [ ] CB-2 — Each planned idea is tried once, whatever becomes of its video; when all are tried the channel chooses freely.
- [ ] CB-3 — A planned idea the channel's rules forbid today (used concept, main actor among the last 8 videos) is passed over and keeps its turn; one refused twice is followed by a free idea in the same run.
- [ ] CB-4 — A planned idea is made even when YouTube suggests nothing for its term; the review card says so as today.
- [ ] CB-5 — Delta Ledger and Mind Patterns have 20 ideas each that fit their own rules, with the measurement behind each.

## Preserved behavior
- [ ] PB-1 — Without the file (Line Item), or with every idea tried, ideas are chosen as before, with the same refusals.
- [ ] PB-2 — Pace, waiting limit, fact check, originality gate and the owner's review apply to planned videos unchanged.

## Out of scope
A dashboard page for the list; scripts, length and pictures; any change on YouTube.

## Definition of Done
- [ ] `scripts/check` green
- [ ] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [ ] Criterion ↔ evidence table complete for CB-* **and** PB-*
- [ ] Spec moved to `specs/done/` (immutable there)
