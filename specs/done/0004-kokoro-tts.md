# Spec 0004 — Narration on a self-hosted Kokoro voice

- Status: Shipped
- Mode: lite
- Plan: `specs/plans/0004-plan.md`
- Self-critique: done

## Intent
Narration — every scene line and the closing call to action — is still spoken by NVIDIA Magpie on
build.nvidia.com, whose trial terms forbid production use (`docs/open-questions.md` #9); ElevenLabs is
metered and its free plan carries no commercial licence. ADR 0022 chose Kokoro-82M (Apache-2.0),
running on the owner's home server, so narration costs nothing and is ours to use commercially.
Success: every narration line of a production video is spoken by Kokoro in the channel's own voice,
one voice per channel that never changes between videos and never mixes inside a video, produced on
the home server in reasonable time without starving the rest of the stack, and the owner has heard
and chosen each channel's voice before it is used. Not done here: the vision checks (spec 0005),
re-creating the channels (after 0005), and any change to how narration is written or timed.

## Requirements
1. A voice-provider setting selects Kokoro. With it, every narration line of a video (scenes and the
   closing call to action) is spoken by the self-hosted Kokoro service; nothing is sent to
   build.nvidia.com or ElevenLabs, even when their keys are present.
2. Each channel has its own Kokoro voice, used for all its videos; no two channels share a voice
   (the same voice on several channels is an inauthentic-content signal). A channel with no Kokoro
   voice chosen fails its narration step with a message naming the channel — no default voice is
   used silently.
3. A video is never narrated in two voices. If Kokoro cannot speak a line after three attempts (as
   today), the narration step fails and the scheduler retries the job later. There is no fallback
   provider: while Kokoro is down, videos wait.
4. Narration lines of any length the script produces are spoken in full — no line is cut or rejected
   for its length.
5. Audio already produced for an identical line in the same voice is reused (as today); a changed
   line, a changed voice or a changed provider produces new audio.
6. The Kokoro service runs on the home server inside a fixed CPU and memory limit, so the database,
   `claude_text` and the other services keep working while it speaks. A ~10-minute narration is
   ready within 20 minutes on the home server.
7. Before a channel's first Kokoro video, the owner can produce short listening samples of every
   American and British English Kokoro voice for a fixed text, without any channel existing in the
   database. The chosen voice is recorded in the channel setup, so a channel created or re-created
   from it carries its voice. Choosing a different voice later is an explicit owner action and
   applies to new videos only. Speech speed stays at Kokoro's default.
8. AI disclosure is unchanged: Kokoro narration counts as synthetic voice (BR-6).

## User experience
- Flow (owner, once per channel): run the sample command → listen to the files it writes (one per
  candidate voice, named by voice) → set the chosen voice for the channel → the next video uses it.
- States: samples written; a voice name that Kokoro does not know is refused with the list of known
  voices; the Kokoro service unreachable → the command says so and writes nothing.
- Design reference: none — the flow above is the design (command line, no screen).
- Accessibility: plain text output; sample files are standard audio any player opens.

## Constraints & out of scope
- Licence: Kokoro-82M and its voices are Apache-2.0; the speech front-end (espeak-ng, GPL) runs as
  part of the service, not linked into our code.
- Out of scope: vision checks (spec 0005); re-creating channels and their YouTube authorisation;
  voice cloning or custom voices; non-English narration; per-channel speed; pronunciation fixes for
  names or abbreviations (heard in samples → own change); removing the Magpie / ElevenLabs code
  (kept, switched off).
- Host: the owner's home server (Ryzen 3 3200U, 4 cores, 5.2 GB RAM); `claude_text` and Postgres
  share it.
- Self-critique G1–G8 folded in as recommended; spec approved by Galip Badem, 2026-12-07.

## Acceptance criteria
- [x] AC-1 — With the Kokoro setting and NVIDIA and ElevenLabs keys present, every scene line and the
  call to action of a video reach the Kokoro service in the channel's voice; neither other provider
  is called.
- [x] AC-2 — A channel without a Kokoro voice fails narration with a message naming the channel, and
  Kokoro is never called; a channel setup that gives two channels the same voice is refused.
- [x] AC-3 — When Kokoro fails a line on all three attempts, the narration step fails; no line of
  that video is produced by another provider.
- [x] AC-4 — The longest narration line the script schema allows comes back as one complete audio
  file for that line.
- [x] AC-5 — A repeated run reuses audio for unchanged lines in the same voice and provider, and
  re-speaks a line whose text, voice or provider changed.
- [x] AC-6 — The Kokoro service runs with a CPU and memory limit on the home server, and a ~10-minute
  narration is measured once there within 20 minutes.
- [x] AC-7 — With an empty database, the sample command writes one file per American and British
  English voice for the fixed text; an unknown voice is refused with the known list; an unreachable
  service writes nothing and says so. A channel created from the channel setup carries its voice.
- [x] AC-8 — Videos narrated by Kokoro are still uploaded with the synthetic-media flag set.

## Definition of Done
- [x] Every acceptance criterion mapped to proof (test or reproducible observation)
- [x] `scripts/check` green
- [x] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [x] Docs / ADRs updated if behavior or architecture changed
- [x] Spec moved to `specs/done/` (it becomes immutable there)

## Scorecard (fill at ship — honest numbers make the process improvable)
| Metric | Value |
|---|---|
| Spec revisions | 1 (self-critique fold-in) |
| Fix rounds | 2 (fix-1 review r1, fix-2 verify) |
| Review findings: real / noise / deferred | 10 / 4 / 1 (B-13) |
| Regressions introduced | 1 (protected test red in 7 commits on the branch, fixed in 4cfa7eb; never on master) |
| Bugs escaped to production | 0 so far (pipeline not running) |
