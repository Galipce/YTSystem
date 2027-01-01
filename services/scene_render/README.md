# scene_render

Turns one scene's code (HTML, CSS, GSAP calls written by Claude) into a 1920x1080, 30 fps clip without
sound and a sheet of three stills (spec 0032, ADR 0026). HyperFrames drives a headless Chrome; both are pinned
in the Dockerfile.

- `POST /render` `{html, css, js, seconds, background, ink, font}` -> `{clip, sheet}` (base64); 422 with a
  `message` when the scene cannot be rendered. `GET /health`.
- One render at a time; a render past its limit is killed together with its browser.
- It runs code a model wrote: never give this container a secret, a port, a volume or another network. Its
  only caller is `asset_gen`, through `shared/scene_render_client.py`.
