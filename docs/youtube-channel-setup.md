# YouTube channel setup — "Mind Patterns"

Manual steps (needs the owner's Google account — cannot be automated):

1. Go to youtube.com signed into the Google account meant to own this
   channel (the **same** account you consent with in "YouTube access"
   below — the access resolves to whichever channel that account owns).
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

## YouTube access on the home server (spec 0007)

Once per channel, never shared between channels (quota is per Google Cloud project):

1. [console.cloud.google.com](https://console.cloud.google.com) → a project of this channel's own
   → **APIs & Services** → enable **YouTube Data API v3** and **YouTube Analytics API**.
2. **OAuth consent screen** → publishing status **In production** (unverified, personal use — BR-5).
   A "Testing" screen expires the access every 7 days; "In production" does not.
3. **Credentials** → **Create OAuth client ID** → type **Desktop app**.
4. On your own computer, in the repo root (Docker only, nothing to install):
   PowerShell: `docker run --rm -it -p 8765:8765 -v "${PWD}/config:/tool:ro" python:3.12-slim sh -c "pip install -q google-auth-oauthlib==1.2.* && python /tool/get_youtube_token.py"`
   Git Bash: the same with `MSYS_NO_PATHCONV=1` in front and `-v "$(pwd -W)/config:/tool:ro"`.
   — it asks for the client ID and secret, prints an address; open it, sign in with the channel's
   account, pass Google's "unverified app" warning (Advanced → continue). The refresh token is
   printed on your screen only.
5. On the server, put the three values into `~/ytsystem/.env` under the channel's own names:
   `<SLUG>_YOUTUBE_CLIENT_ID`, `<SLUG>_YOUTUBE_CLIENT_SECRET`, `<SLUG>_YOUTUBE_REFRESH_TOKEN`
   (optional `<SLUG>_YOUTUBE_PLAYLIST_ID`, `<SLUG>_YOUTUBE_PROXY_URL`). Never paste them in chat.
6. `docker compose --profile tools run --rm channel_setup python -m scripts.bootstrap_channels --import-published`
   — the report shows each key as set / missing, the verified channel title and handle, and how
   many published videos were imported. A new channel stays paused.
7. When the report says verified: the same command with `--activate <slug>` un-pauses it.
