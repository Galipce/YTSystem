# Spec 0033 — Line Item: a third channel, built on drawn scenes

- Status: Approved
- Mode: lite
- Plan: `specs/plans/0033-plan.md`
- Self-critique: done
- Sensitive area: none (no secret, sign-in or spend rule changes; the channel has no YouTube access until the owner creates it)
- Source: owner, chat 2027-01-01 ("hem de yeni sıfırdan bir kanal açmak istiyorum bunu sisteme komple entegre et bana onaya gelme tüm önerilerini kabul ediyorum"); approved under that standing delegation, the niche and the name were chosen by the agent

## Intent
The owner wants a new channel from zero that uses Claude's ability to make video with code. **Line Item** explains, per video, one
line of one US household document: FICA on a payslip, an escrow shortage on a mortgage statement, residual interest on a card
statement. Stock footage cannot show such a line; a drawing made for that video can. The channel explains and never advises.

Niche check by ADR 0021: G2 (high-CPM audience) PASS, US-only topics. G3 (policy fit) PASS, explained topics with own drawings, no persona, no
re-used footage. **G1 (an AI-made channel that earns here) OPEN**: the research of 2027-01-01 found new AI channels in household
money with almost no views. Only a pilot closes it: **4 videos, then the thresholds of `docs/roadmap.md`**. A miss pauses the channel.

## Requirements
- R-1 The channel `line_item` exists in the system with its own look, voice, structures, calendar, format, lines, documents and prompts, and shares none of the audited elements with another channel.
- R-2 An idea is one line from a fixed list; each entry names the law or official publication it comes from, used once.
- R-3 Nothing advises, promises money, names a bank, lender or insurer as good or bad, or gives a yearly figure without its year. The fact check of spec 0030 reads every script.
- R-4 Up to 8 scenes of a video are drawn (spec 0032), in the channel's own typeface and colours.
- R-5 The channel starts as `placeholder`: no production, no upload, no request, until the owner's keys are there and the setup command activates it.
- R-6 The owner gets the exact steps only they can do.

## Acceptance criteria
- [ ] AC-1 (R-1) The channel audit's comparison of `line_item` with each other channel has no `attention` line, and the five thumbnail designs are its own.
- [ ] AC-2 (R-2) Every line has a source, a document of the same area and labels no other line uses; at least 30 lines; none can be offered to another channel.
- [ ] AC-3 (R-3) Script, idea and metadata prompts and `sources.yaml` carry the no-advice rule.
- [ ] AC-4 (R-4) The renderer draws in the channel's typeface.
- [ ] AC-5 (R-5) Setup without keys creates the channel as `placeholder`; the other channels are set up as before.
- [ ] AC-6 (R-1, R-4) One script and its drawn scenes made with the live prompts read right and look right (agent-captured, shown to the owner).
- [ ] AC-7 (R-6) `docs/youtube-channel-setup-line-item.md` holds the owner's steps.

## Out of scope
Creating the YouTube account, the Google Cloud project, keys and passwords (the owner's own steps); banner and profile picture;
public about/privacy pages; paid voices or images; the third channel's share of the daily request limit (B-61).

## Definition of Done
- [ ] `scripts/check` green; review done, findings triaged; criterion ↔ evidence table complete
- [ ] Spec moved to `specs/done/`
