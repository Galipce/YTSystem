# Channel branding assets — "Delta Ledger"

Not yet generated (as of 2026-08-23). Intended via Kie.ai (`nano-banana-2`,
same adapter as `asset_gen`/`thumbnail_gen`) — document/data-graphic,
red-accent identity (`#C41E1E`, `channels.thumbnail_accent_color`),
deliberately distinct from Mind Patterns' flat-illustration teal/coral
look. Prompts below; drop the generated files in this folder using
these exact names.

- `profile.png` (1024x1024) — channel avatar. **Upload manually** —
  YouTube Data API has no endpoint for the channel/Brand Account profile
  picture. YouTube Studio > Customization > Basic info > Picture.
- `banner.png` (2560x1440, "DELTA LEDGER" text baked in, centered in the
  safe area) — channel banner. Applied via
  `python -m scripts.apply_channel_branding delta_ledger` (or upload
  manually the same place as the picture).
- `watermark.png` (1024x1024) — the subscribe watermark shown on hover
  over every video. Applied via the same script, or manually: YouTube
  Studio > Customization > Branding > Video watermark.

## Generation prompts

**`profile.png`** (1024x1024, square crop shown as a circle everywhere
on YouTube — keep the mark centered with margin, nothing important near
the corners):
> A minimalist logo mark on a dark charcoal (#1A1A1A) background: a
> single bold geometric delta (triangle, Δ) rendered as a rising line
> chart — the triangle's right edge is a sharp jagged line graph
> ascending like a stock chart, in solid #C41E1E red, thick clean
> strokes, no gradients, no drop shadows, no text. Flat vector /
> editorial infographic style, extremely high contrast, reads clearly
> as a small icon. Centered, generous even margin on all sides, nothing
> touching the edges.

**`banner.png`** (2560x1440 — only the centered ~1546x423px band is
guaranteed visible across devices, so keep the wordmark and any
important graphic elements within that horizontal band; the rest can
bleed into a darker, quieter version of the same background):
> Wide horizontal banner, dark charcoal (#1A1A1A) background with a
> subtle, low-contrast grid/ledger-line texture (thin horizontal ruled
> lines, like ledger paper, barely visible). Centered in the middle
> third: the bold wordmark "DELTA LEDGER" in a clean, heavy geometric
> sans-serif, white text, with the small red (#C41E1E) delta/triangle
> chart-line mark (same as the profile icon) placed just to the left of
> the text. No photographic elements, no clutter, no additional text,
> flat editorial/data-graphic style, high contrast, professional and
> serious in tone (not playful).

**`watermark.png`** (1024x1024 — shown tiny, as a hover-subscribe button
over every video, so keep it drastically simpler than the profile icon):
> Extremely simple, minimal icon: just the red (#C41E1E) delta/triangle
> chart-line mark (a triangle with its right edge as a small ascending
> jagged line, same shape as the profile icon) on a transparent or solid
> dark charcoal (#1A1A1A) background, no text, no fine detail, bold
> enough to read clearly at 30x30 pixels.

Run `python -m scripts.apply_channel_branding delta_ledger` once the
channel exists and the `channels` table's `delta_ledger` row has real,
working OAuth credentials.
