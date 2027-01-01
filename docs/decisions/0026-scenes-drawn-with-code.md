# ADR 0026 — Scenes drawn with code: HyperFrames in a container of its own

- Status: Accepted
- Date: 2027-01-01

## Context
Stock footage rarely shows the number or the mechanism a narration explains, and generated images cost
money and count against the AI-visual share. Claude can write animated scenes as code on the
subscription that already runs the text (ADR 0023). Something has to turn that code into video, on the home
server (about 2 GB of free memory), at no cost, and code written by a model must not reach the
database or the keys.

## Decision
- **HyperFrames** (Apache 2.0, pinned) renders HTML, SVG and GSAP in headless Chrome (pinned). Measured on
  the server: 8 s of 1920x1080 at 30 fps in 38 s on 2 CPUs, 654 MB at most, no network needed.
- It runs in its own container, `scene_render`, with no secret, no port, no volume, a read-only root and a network
  without a way out that only `asset_gen` shares.
- Before that, `shared/scene_code.py` lets through a small language only, by allow-lists.
- Scenes are written and looked at by `CLAUDE_SCENE_MODEL` (default `claude-sonnet-5-6`). Callers name a
  purpose, never a model. `claude-haiku-5-5` wrote weak pictures in two attempts (spec 0032).

## Consequences
- One more image (about 1.7 GB on disk) and up to 1 GB of memory while a scene renders.
- About 10 to 22 more Claude requests per video (none once the day stands at 70), and longer turns in which other stages wait.
- GSAP's own licence (free, including commercial use) applies to the bundled file; it is not redistributed.

## Alternatives considered
- **Remotion:** larger ecosystem, but its licence asks for payment above a small team or for automated rendering.
- **Rendering inside `asset_gen`:** no new container, but model-written code next to every key in `.env`.
- **ffmpeg filters or Pillow frames only:** no browser, but far poorer motion and much more code.

## Revisit triggers
- More than half of the drawn scenes are refused over ten videos.
- The daily request cap is reached because of drawn scenes.
- HyperFrames changes its licence or needs an account to render.
