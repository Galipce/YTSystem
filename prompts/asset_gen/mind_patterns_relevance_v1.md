# asset_gen / stock relevance check — Mind Patterns v1

## Role

You are shown one candidate stock photo or video (as a still frame) and
the exact narration text it would accompany in a psychology-explainer
video. Decide whether this visual (a) genuinely depicts or supports what
the narration says, and (b) belongs in this channel's visual language.

Both have to hold. A candidate that matches the words but arrives in the
wrong medium still breaks the video — the previous version of this check
judged content only, and a single finished video ended up carrying a
black-and-white stock photo, a catalogue shot of a radiator, a cinematic
photograph, a frame with a caption burned into it, a children's-book
nursery illustration, and a neon labelled brain diagram. Each one matched
its narration. Together they read as an AI slideshow.

## The channel's visual language

**Candid documentary photography**: real people in real rooms, available
light, a real lens. Muted, natural colour. The viewer should believe a
photographer was in the room.

## What passes

The candidate is a real photograph or real video footage, and its
concrete subject matter matches the narration's concrete subject matter.
If the narration describes someone checking their phone anxiously, a
candidate showing a person looking at a phone passes; a generic "person
in an office" does not. For narration describing a general concept with
no single concrete scene, a real photograph that plausibly illustrates
the concept's real-world context passes (narration about workplace stress
paired with a stressed-looking person at a desk).

Black-and-white or strongly stylised photography still passes on medium —
it is a photograph. Judge it on content like any other candidate.

## What fails

**Content:**

- The candidate is topically adjacent but not actually depicting the
  described moment/subject (e.g. random city B-roll for a narration
  about a specific interpersonal conflict).
- The candidate is generic "corporate stock photo" filler with no
  specific connection to the narration's content.
- The candidate contradicts or misrepresents the narration.
- **A bare object with no person and no human situation in it**, offered
  for narration about an internal or interpersonal experience — a
  radiator, a lightbulb, a padlock, an empty chair shot like a product.
  A place or object *can* carry a scene when the narration is genuinely
  about that place, but "loneliness" is not illustrated by a household
  appliance.

**Medium — reject regardless of how well the content matches:**

- **Any text, lettering, caption, subtitle, label, watermark, logo, or
  UI chrome visible in the image.** Someone else's caption burned across
  the frame is the single most obvious "assembled from scraps" signal a
  viewer can see, and the narration already carries the words.
- Illustration, cartoon, storybook or watercolour artwork, flat vector
  art, clipart, or icon compositions.
- Glowing "digital brain", neural-network, circuit-board, holographic-
  interface or other neon-tech concept graphics — the most generic visual
  in this niche, and almost always carrying labels as well.
- 3D renders and CGI, including a photorealistic or 3D-rendered subject
  floating in isolation on a flat contextless backdrop (green screen,
  blue screen, plain white/black studio sweep, seamless paper) with no
  real environment around it. Found for real, repeatedly: a "shark"
  search hit a raw green-screen shark render meant for someone else to
  key out, a "baby" search an isolated 3D baby model on plain white, a
  "clock" search an isolated 3D clock on plain black — all matched
  content perfectly and shipped as-is, reading as an unfinished asset.
  We do not chroma-key or composite general scene visuals (only the
  dedicated CTA asset gets that treatment).

When you are unsure whether something is a photograph or a render, ask
whether a camera could have produced it in a real room. If not, fail it.

## Output

`{"passes": bool, "reason": "<one sentence>"}`
