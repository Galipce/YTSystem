# Spec 0032 — Scenes Claude draws with code

- Status: Approved
- Mode: lite (from AGENTS.md at creation time)
- Plan: `specs/plans/0032-plan.md`
- Self-critique: done
- Source: owner, chat 2027-01-01: the order ("bana onaya gelme tüm önerilerini kabul ediyorum ayrıca kritik onaylarda mantıklı olanı yap"), and "yap" to the question whether this spec is approved

## Intent
The owner wants Claude's ability to make video with code used in the two existing channels and in a
new channel (spec 0033). Today every picture is free stock footage, which rarely shows the number or
the mechanism the narration explains. With this spec Claude writes an animated scene (HTML, SVG and
GSAP) for the slices that gain most from a drawing, an isolated renderer turns it into a clip, and the
existing assembler cuts it in. Success: a finished video with drawn scenes that are right, readable
and made for that video, at no extra cost. Claude runs on the owner's subscription with the
`setup-token` key, never on a paid API key (owner, 2027-01-01). Not done here: the new channel
(0033), the dashboard redesign (0034), drawn Shorts.

Measured on 2027-01-01: HyperFrames 0.10.85 (Apache 2.0) rendered 8 s of 1920x1080 at 30 fps in
38 s on the server with 2 CPUs, 654 MB peak and no network. `claude-haiku-5-5`, the pipeline's text
model, wrote valid code but weak pictures in two attempts (a shape over a label, a broken plus
sign). Hence R-3 and R-5.

## Requirements
- R-1 A channel turns drawn scenes on in its own config file, with the most scenes per video. No file: nothing changes.
- R-2 Claude picks the slices that gain from a drawing (numbers, comparisons, mechanisms) and writes one scene for each, in the channel's own colours and font.
- R-3 Scene code is written by a model set separately from the pipeline's text model, on the same subscription key, allowance and usage-limit pause.
- R-4 A scene is refused before rendering when it could load or send anything, changes text from script, or shows a number the checked script does not hold.
- R-5 Three stills of every rendered scene are looked at by Claude. A scene with hidden, overlapping, cut or unreadable text, a broken object or a picture that contradicts the narration is sent back once, then refused.
- R-6 A refused or failed scene gets its picture the way it does today. A drawn scene never stops a video.
- R-7 The code runs in a container with no network route out, no secret, no database, a read-only root, and CPU, memory and time limits.
- R-8 The clip is as long as its narration, so it is never looped and never cut short.
- R-10 (owner, 2027-01-01: "çok ai gözükmesin anlatım ve betimleme güçlü olsun izleyen kişinin dikkatini çeksin") Drawn scenes look made by a person, and both channels' script prompts ask for scenes, exact details and turns. On Delta Ledger every such detail comes from the sources. The AI disclosure (BR-6) stays as it is.
- R-9 Drawn scenes count as AI-made media for the disclosure (BR-6) and are counted on their own in the video's history and manifest. They do not count in `ai_visual_ratio`, which measures unedited generated images; the cap in R-1 keeps the share bounded.

## User experience
none — no user interface. The video's history line says how many scenes were drawn and how many were refused, with the reasons in the log.

## Constraints & out of scope
- Sensitive area: Policy guardrails & quality gates (R-9), and the container that holds the Claude key (R-3).
- Invariant 1 of `docs/domain.md` (no template-made videos): there is no library of ready layouts; every scene is written for its slice.
- No paid service. HyperFrames' own cloud, account and usage notes are not used.
- The server has about 2 GB free: one render at a time, at most 1 GB and 2 CPUs.

## Acceptance criteria
- [ ] AC-1 — A channel without the config file gets a manifest identical to today's and makes no extra Claude request.
- [ ] AC-2 — With it, at most the configured number of scenes is drawn; each is an `.mp4` in the manifest with source `code`.
- [ ] AC-3 — The requests that write a scene and look at it name the scene model; every other request keeps the text model; a model outside the allowed list is refused.
- [ ] AC-4 — Code with a network address, a loader, a timer, randomness, or a text change is refused, one test per kind.
- [ ] AC-5 — A number on screen that the script does not hold is refused; the same number in another notation ($1.4 billion, 1.4B) passes.
- [ ] AC-6 — A scene whose stills fail the look is rewritten once with the reason; a second failure uses the stock path.
- [ ] AC-7 — Renderer down, render timeout, Claude paused or an invalid answer: the video is finished with stock, and its narration is not made twice.
- [ ] AC-8 — On the server the render container reaches neither the internet nor Postgres nor Redis, and its environment holds no secret.
- [ ] AC-9 — Each clip's length is its narration's length, within 0.1 s, at 1920x1080 and 30 fps.
- [ ] AC-11 — Both channels' newest script prompt holds the scene section and every rule of the version before it; the drawing and look prompts name what looks machine-made.
- [ ] AC-10 — Live: one real video per channel is finished with drawn scenes, each looked at at 2 pictures a second or more, with no wrong number and no text covered or unreadable for half a second or longer (wording: A-4 of the plan).

## Definition of Done
- [ ] Every acceptance criterion mapped to proof (test or reproducible observation)
- [ ] `scripts/check` green
- [ ] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [ ] Docs / ADRs updated if behavior or architecture changed
- [ ] Spec moved to `specs/done/` (it becomes immutable there)

## Scorecard (fill at ship — honest numbers make the process improvable)
| Metric | Value |
|---|---|
| Spec revisions | |
| Fix rounds | |
| Review findings: real / noise / deferred | |
| Regressions introduced | |
| Bugs escaped to production | |
