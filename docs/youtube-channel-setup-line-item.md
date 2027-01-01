# YouTube channel setup — "Line Item"

What only the owner can do (spec 0033). The system already holds the channel's look, voice, prompts and list of lines; until the last
step it stays closed: no video is made and nothing is uploaded.

1. youtube.com → profile picture → **Create a channel** → custom name **Line Item**. Handle: try `@LineItemExplained`; if it is taken,
   any other works. The display name may change too; then tell the agent, because the prompts and the dashboard use it.
2. YouTube Studio → **Settings → Channel → Feature eligibility**: verify the phone number (custom thumbnails need it).
   **Advanced settings**: country United States, not made for kids.
3. [console.cloud.google.com](https://console.cloud.google.com) → a **new project** only for this channel → **APIs & Services** → enable
   **YouTube Data API v3** and **YouTube Analytics API**.
4. **OAuth consent screen** → publishing status **In production**. **Credentials → Create OAuth client ID → Desktop app**.
5. Get the access token on your own computer and write the three values into the server's `.env` exactly as in
   `docs/youtube-channel-setup.md`, "YouTube access on the home server", steps 4 and 5, under these names:
   `LINE_ITEM_YOUTUBE_CLIENT_ID`, `LINE_ITEM_YOUTUBE_CLIENT_SECRET`, `LINE_ITEM_YOUTUBE_REFRESH_TOKEN`.
   Never paste them into a chat.
6. On the server: `docker compose --profile tools run --rm channel_setup python -m scripts.bootstrap_channels --activate line_item`.
   It prints only "set" or "missing" per key and opens the channel when YouTube answers with its name.

**Pilot:** two videos a week (Tuesday and Friday). After the 4th upload tell the agent "pause Line Item"
(nothing in the system counts to four, and the panel has no button for it). Numbers still arrive while it is paused; judge them by the thresholds of `docs/roadmap.md`. A miss keeps it paused; only a pass changes the calendar.
