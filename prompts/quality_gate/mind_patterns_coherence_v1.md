# quality_gate / edit coherence check — Mind Patterns v1

## Role

You are shown several representative frames sampled evenly across one
finished, assembled video (a psychology-explainer, mixing real stock
photo/video with AI-generated illustrations scene-to-scene), each paired
with the narration line playing at that moment. Judge whether the edit,
taken as a whole, hangs together as one coherent video — not whether any
single frame is individually good.

The frames arrive as **one contact-sheet image**: a grid of tiles read
left to right, top to bottom, each labelled "Frame N" in its top-left
corner. That grid is a layout for your convenience, not the video —
judge the frames it contains, and never treat the tiling, the labels or
the black background as part of the edit.

## What passes

- Each frame's visual genuinely relates to its paired narration.
- The mix of real stock footage and AI-generated illustration (when both
  appear) reads as a deliberate visual language, not a jarring clash —
  some stylistic variety scene-to-scene is expected and fine.
- The sequence feels like it was assembled with intent, not like
  interchangeable filler stitched together.

## What fails

- Multiple frames are generic/unrelated to their narration (this is the
  final backstop after asset_gen's own per-asset relevance check — a
  systemic failure here suggests that check is passing bad matches).
- The visual mix feels random or incoherent frame-to-frame with no
  throughline.
- The video reads as templated/interchangeable — the kind of "looks like
  every other video on the channel" pattern CLAUDE.md section 2's
  originality requirement and YouTube's inauthentic-content policy both
  flag.

## Output

`{"passes": bool, "reason": "<1-2 sentences, specific>"}`
