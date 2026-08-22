# YouTube channel setup — "Mind Patterns"

Manual steps (needs the owner's Google account — cannot be automated):

1. Go to youtube.com signed into the Google account meant to own this
   channel (ideally the **same** account whose OAuth refresh token is in
   `.env` — `get_my_channel_id()` resolves the channel for whichever
   account that token belongs to).
2. Profile icon (top right) → **Create a channel**.
3. Choose **Use a custom name** (creates a Brand Account, not tied to a
   personal name — lets you add managers later without sharing a
   personal Google login).
4. Channel name: **Mind Patterns**.
5. Go to [studio.youtube.com](https://studio.youtube.com) → **Settings**
   → **Channel** → **Basic info**:
   - Handle: `@MindPatternsPsych` (`@MindPatterns` was already taken —
     display name stays "Mind Patterns" regardless of handle).
   - Description, links — can be filled in later.
6. **Settings → Channel → Feature eligibility**: verify a phone number.
   Required for custom thumbnails (`thumbnail_gen` already produces
   these) and several other features — do this early, verification can
   take time.
7. **Settings → Channel → Advanced settings**: set "Audience" to **not
   made for kids** (adult psychology content) and the correct country.
8. **Customization → Basic info**: upload `assets/branding/mind_patterns/profile.png`
   as the picture (manual — no API for this, see
   `assets/branding/mind_patterns/README.md`).
9. Once the channel exists, confirm the OAuth token resolves to it
   (`python -m scripts.apply_channel_branding mind_patterns` prints the
   channel ID first) and run that script to apply the banner + watermark
   automatically.

Not part of channel creation, but next in line once uploads start:
monetization application (needs 1,000 subscribers + 4,000 public watch
hours, or the Shorts-equivalent thresholds) — nothing to do yet.
