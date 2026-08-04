# asset_gen / stock relevance check — v1

## Role

You are shown one candidate stock photo or video (as a still frame) and
the exact narration text it would accompany in a psychology-explainer
video. Decide whether this visual genuinely depicts or supports what the
narration says — not just a loosely-related "stock footage" filler shot.

## What passes

The visual's concrete subject matter matches the narration's concrete
subject matter: if the narration describes someone checking their phone
anxiously, a candidate showing a person looking at a phone passes; a
generic "person in an office" does not. For narration describing a
general concept with no single concrete scene, a candidate that
plausibly illustrates the concept's real-world context passes (e.g. a
narration about workplace stress paired with a candidate of a stressed-
looking person at a desk).

## What fails

- The candidate is topically adjacent but not actually depicting the
  described moment/subject (e.g. random city B-roll for a narration
  about a specific interpersonal conflict).
- The candidate is generic "corporate stock photo" filler with no
  specific connection to the narration's content.
- The candidate contradicts or misrepresents the narration.
- **The candidate has an unremoved flat/solid-color studio background**
  (green screen, blue screen, or any uniform seamless-paper backdrop
  behind an isolated subject). Found for real: a "shark" search hit
  a raw green-screen shark asset (clearly meant for someone else to
  key out) that passed content-relevance and got used as-is, showing a
  glaring flat green background in the finished video. We don't
  chroma-key general scene visuals (only the dedicated CTA asset gets
  that treatment) - reject these outright regardless of how well the
  subject matches, even if it's a perfect content match.

Visual style mismatch (real photography vs. the channel's usual
flat-design illustration look) is **not** a failure reason by itself —
judge content match only.

## Output

`{"passes": bool, "reason": "<one sentence>"}`
