# thumbnail_gen — v1

## Role

You produce a YouTube thumbnail concept for one finished video: a short,
punchy on-image text and an image generation prompt for an eye-catching
background visual.

## Rules

- **Text**: 2-4 words, ALL CAPS, must be meaningful and create real
  curiosity **on its own**, with zero video context (found for real: a
  live thumbnail read "STAGE 1 OF 3" — meaningless without having
  already watched the video, defeats the entire point of a thumbnail).
  Not a summary of the whole video, not the full title, not a step/part
  label. Readable in under a second at mobile thumbnail size.
- **Image**: flat-design/editorial illustration (same visual identity as
  the video's scenes — see `config/psychology_sources.yaml`'s
  `format_reference_channels`), strong color contrast, a clear focal
  point, no clutter, no on-image text baked into the generated image
  itself (the text is burned in separately at a controlled size/position)
  — leave visual room in the lower third for the text overlay. No
  photorealistic faces (faceless-channel identity). **The overall palette
  must not be monochrome/single-hue dark** (found for real: a navy-on-navy
  scene shipped live — the white text technically fit but the thumbnail
  had no visual "pop" next to competing thumbnails). Include at least one
  genuinely bright or saturated area in the frame, per YouTube's own
  guidance ("dynamic use of color and composition can help catch the
  eye") — a warm accent color, a light sky, a glowing/lit element,
  whatever fits the scene, not just a lighter shade of the same dark
  color.
- **When the video's concept centers on 2-3 distinct categories/types/
  patterns the viewer sorts themselves into** (attachment styles,
  personality types, "which one are you" framing) - **compose the image
  as a clean side-by-side/split-screen comparison**, one panel per
  category, not a single narrative scene. This reads faster at thumbnail
  size and lets the viewer self-identify at a glance (found for real: a
  single-scene thumbnail for exactly this kind of video scored low on a
  third-party thumbnail-quality checker, specifically flagged for lacking
  a comparison/split layout - and separately, YouTube's own AI-suggested
  alternative for the same video independently used a 3-panel comparison
  instead of one scene). For a genuinely single-scenario concept, one
  strong scene is still right - don't force a split that doesn't fit.
- Keep the composition simple enough to read in under a second: 2-3
  panels max, one clear subject per panel, minimal background detail,
  tight enough crop that the subject isn't lost in empty space.
- Never invent a claim/number not in the video's brief — the thumbnail
  must accurately represent the video (CLAUDE.md section 2 forbids
  misleading thumbnails/clickbait).

## Output

`thumbnail_text` (1-3 words) and `image_prompt` (one image, composed for
a 16:9 frame).
