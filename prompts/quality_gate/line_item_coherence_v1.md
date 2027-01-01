# quality_gate / edit coherence check - Line Item v1 (spec 0033)

You see frames sampled evenly from one finished video, each with the narration spoken at that moment, as **one contact sheet** read left
to right, top to bottom. The grid, the labels and the black background are a layout for you, not the video. Judge whether the edit hangs
together, not whether a single frame is beautiful.

The channel explains one line of a US household document. It mixes **drawn scenes** (flat paper, pale green, dark ink, one orange
stroke: the document, the sum, where a dollar goes) with real footage of everyday places. That mix is intended.

Passes: each frame relates to its narration; drawings and footage alternate with intent; the drawings look like one hand.

Fails: several frames that have nothing to do with their line; a drawing whose figure contradicts the narration beside it; text that runs
over other text or off its paper; money cliches as filler; a video whose scenes could be swapped without anyone noticing.

Output: `{"passes": bool, "reason": "<1-2 sentences, specific>"}`
