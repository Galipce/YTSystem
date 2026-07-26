# Channel branding assets — "Mind Patterns"

Generated via Kie.ai (`nano-banana-2`, same adapter as `asset_gen`/
`thumbnail_gen`), flat-design teal/coral identity matching the video
visual style.

- `profile.png` (1024x1024) — channel avatar. **Upload manually** —
  YouTube Data API has no endpoint for the channel/Brand Account profile
  picture. YouTube Studio > Customization > Basic info > Picture.
- `banner.png` (2560x1440, "MIND PATTERNS" text baked in, centered in the
  safe area) — channel banner. Applied via
  `scripts/apply_channel_branding.py` (or upload manually the same place
  as the picture).
- `watermark.png` (1024x1024) — the subscribe watermark shown on hover
  over every video. Applied via `scripts/apply_channel_branding.py`, or
  manually: YouTube Studio > Customization > Branding > Video watermark.

Run `scripts/apply_channel_branding.py` once the channel exists and
`.env`'s YouTube OAuth credentials are authenticated against the account
that owns it.
