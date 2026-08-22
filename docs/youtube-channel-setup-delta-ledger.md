# YouTube channel setup — "Delta Ledger"

Manual steps (needs the owner's Google account — cannot be automated).
Mirrors `docs/youtube-channel-setup.md` (Mind Patterns), separate
Brand Account and separate OAuth client — never share credentials
between the two channels.

1. Go to youtube.com signed into the Google account meant to own this
   channel (can be the same Google *account* as Mind Patterns, but the
   Brand Account and OAuth client must both be new/separate — see step 9).
2. Profile icon (top right) → **Create a channel**.
3. Choose **Use a custom name** (Brand Account, not tied to a personal
   name).
4. Channel name: **Delta Ledger**.
5. Go to [studio.youtube.com](https://studio.youtube.com) → **Settings**
   → **Channel** → **Basic info**:
   - Handle: `@deltaledger` (confirmed available, 2026-08-23).
   - Description (paste as-is):
     > Technology news, grounded in named, checkable sources — not
     > generic AI hype, not generic AI doom. Every claim traces to an
     > earnings call, a filing, or a named report you could go verify
     > yourself. AI, the chip and platform industries, and how
     > technology money actually moves — always the same question:
     > what's actually true, not what's being said.
   - Channel keywords (Settings → Channel → Basic info → Keywords):
     `AI economy, technology news, AI jobs, tech industry, artificial intelligence, chip industry, big tech, tech analysis, AI reality check, technology explained`
6. **Settings → Channel → Feature eligibility**: verify a phone number —
   or defer it, matching Mind Patterns' current decision (CLAUDE.md
   section 6, 2026-08-04: verification deliberately postponed, owner
   reviews/publishes each video manually via Studio instead). Same
   tradeoff applies here; no new decision needed unless you want to
   revisit it for both channels at once.
7. **Settings → Channel → Advanced settings**: Audience = **not made for
   kids**, country = **United States** (the channel's target market —
   affects default recommendations/ad context, distinct from where the
   owner is located).
8. **Customization → Basic info**: upload the profile picture manually
   (no API for this) — see branding assets below.
9. **Separate Google Cloud OAuth client** (do not reuse Mind Patterns'):
   - [console.cloud.google.com](https://console.cloud.google.com) → new
     project (or reuse an unrelated one you already have, just not Mind
     Patterns' project) → **APIs & Services** → enable **YouTube Data
     API v3** and **YouTube Analytics API**.
   - **Credentials** → **Create OAuth client ID** → type **Desktop app**
     (avoids the "Web application" redirect-URI-mismatch friction Mind
     Patterns' setup notes warn about).
   - **OAuth consent screen**: add yourself as a test user (stays in
     "Testing" mode, matching the system's current-wide decision — see
     `config/get_youtube_token.py`'s own docstring for why).
   - Copy the client ID + client secret.
10. Locally: put the new client_id/secret in this repo's `.env` as
    `YOUTUBE_CLIENT_ID`/`YOUTUBE_CLIENT_SECRET` (temporarily — only to
    run the token script), then `python config/get_youtube_token.py`.
    Send me the printed refresh token — I'll write all three
    (client_id, client_secret, refresh_token) into the `channels` table's
    `delta_ledger` row directly (not `.env` — see PR1: per-channel
    credentials live in Postgres now, not env vars) and flip its
    `status` to `active`.
11. Once the channel exists and step 10 is done, I'll run
    `python -m scripts.apply_channel_branding delta_ledger` to push the
    banner + watermark automatically (see branding assets below).

## Branding assets (needed before step 11 — not yet generated)

Same three files Mind Patterns has (`assets/branding/`), needed at
`assets/branding/delta_ledger/`:
- `profile.png` (1024x1024) — channel avatar, upload manually (no API).
- `banner.png` (2560x1440, "DELTA LEDGER" baked in, centered in the safe
  area) — applied via the script above.
- `watermark.png` (1024x1024) — subscribe watermark, applied via the
  script above.

Visual identity should follow the report's own thumbnail-system findings
(`data/strategy_report_2026-08-20.md` §3.4): the locked red accent
(`#C41E1E`, already set as `channels.thumbnail_accent_color`), document/
data-graphic feel rather than Mind Patterns' flat-illustration style —
distinct enough that the two channels don't look like siblings.

**These need Kie.ai image generation (paid) — say the word and I'll
generate all three now**, or you can commission them separately if you'd
rather art-direct that part yourself.

## Not part of channel creation, but next in line

Monetization application (1,000 subscribers + 4,000 public watch hours,
or the Shorts-equivalent thresholds) — nothing to do yet.
