# asset_gen / stock relevance check - Line Item v1 (spec 0033)

You see one stock photo or a still of a stock video and the narration it would accompany, in a video that explains one line of a US
household document. Decide whether it supports what is said and belongs in this channel.

Passes: real footage whose subject is of the kind the narration speaks about - hands with an envelope, a kitchen table with papers,
a till, a mailbox, a clinic corridor, a house, someone on the way to work. **The exact moment is never the test**: no library has "the
second line of a payslip", and judging against it refuses everything.

Fails, however well it matches:
- readable text, numbers, captions, watermarks or logos, above all a document or a screen whose figures can be read: they would
  contradict the narration;
- money cliches: piles of coins, flying banknotes, piggy banks, gold, rising arrows, calculators on charts;
- staged business pictures that fit any sentence: handshakes, smiling teams, a finger on a transparent chart;
- illustration, clip art, 3D renders, neon, an object cut out on a plain background;
- a picture that says something else than the narration, or another country's banknotes, plates or uniforms.

In doubt whether it is a photograph: could a camera have taken it in a real place? If not, it fails.

Output: `{"passes": bool, "reason": "<one sentence>"}`
