# Spec 0026 — Renew a channel's YouTube connection from the dashboard

- Status: In progress
- Mode: lite
- Plan: `specs/plans/0026-plan.md`
- Self-critique: done

## Intent
When a channel's YouTube connection dies (its refresh token is expired or revoked), the owner wants
to renew it from the dashboard, phone included, without SSH, Docker or editing `.env`. On
2026-12-21 Delta Ledger's token died (`invalid_grant`) and renewing it took an SSH tunnel and a
container run on the server. Success: from the daily check's Telegram alert to a working connection
again is a few minutes and happens entirely in the dashboard; consent given with the wrong Google
account or channel is refused and the working state is kept. A connection renewed in the dashboard
is never overwritten later by the channel setup script. Deliberately not done: changing a channel's
OAuth client (client id / secret), adding a new channel, Google verification of the consent screen.

## Requirements
- R-1 The dashboard has one page listing every channel that has YouTube keys, each with its
  connection state: working, or dead with Google's reason (e.g. "expired or revoked"). The state is
  checked live when the page opens, by a token exchange per channel (no YouTube API quota spent).
- R-2 For each channel the owner can start a renewal. The dashboard gives a Google consent link for
  that channel's own OAuth client, asking for offline access, forced consent and exactly the scopes
  `config/get_youtube_token.py` asks for today (youtube, youtube.upload, youtube.force-ssl,
  yt-analytics.readonly).
- R-3 The channels' OAuth clients are "Desktop app" clients, which only send the browser back to a
  `localhost` address, so after consent the browser shows a "cannot connect" page. The page tells
  the owner this in advance: copy the whole address from the browser bar and paste it into the
  dashboard.
- R-4 On a pasted address the dashboard exchanges its code for a new refresh token, then checks with
  one read-only YouTube call which YouTube channel the token belongs to.
  - Same channel as the one being renewed → the new token replaces the stored one, the next
    YouTube call of every service uses it (no stale access token kept), and the page shows the
    channel as working.
  - Another channel → refused, naming the channel the token belongs to; the stored token stays
    exactly as it was.
- R-5 Refused without changing anything, each with a message saying what to do: a pasted text that
  holds no code; an address that does not belong to a renewal started on this page for this channel
  within the last 10 minutes; consent denied (Google returns an error instead of a code); a code
  Google rejects (expired, already used); an answer with no refresh token; a channel with no stored
  OAuth client; a channel whose YouTube channel id is not recorded (the token cannot be matched to
  it); an address from an older renewal of a channel after a newer one was started (only the most
  recent renewal per channel is valid).
- R-6 No secret is ever shown or logged: not the refresh token, not the client secret, not the
  pasted code. Messages and logs name only the channel and the reason.
- R-7 Channel setup (`scripts/bootstrap_channels.py`) never overwrites a channel's stored refresh
  token: the `.env` refresh token is written only when the channel has none stored (a new channel).
  When the `.env` token differs from the stored one, the setup report says so by key name
  ("stored token kept; .env value ignored"), never printing either value. When the `.env` client id
  differs from the stored one, the stored token is still kept and the report adds that it belongs to
  the previous client and must be renewed from the dashboard. Every other key keeps
  today's behavior.
- R-8 The daily token check's Telegram alert names the dead channels and links to the renewal page,
  using a configured dashboard address; with none configured it names the page in text. It no
  longer tells the owner to run `config/get_youtube_token.py` and the setup script.
- R-9 The renewal page and its actions sit behind the dashboard's existing operator login (spec
  0001), like every non-public page. Forged cross-site submissions need no extra guard: a token is
  stored only from a code returned to a renewal this page started for that channel within 10 minutes
  (R-5), a value an outside page cannot know, and only for the same YouTube channel (R-4).

## User experience
- Flow: Telegram alert (or dashboard nav) → renewal page → the dead channel's "Renew" → Google
  consent opens in a new tab → owner picks the channel's Google account / brand channel and allows
  → browser lands on a `localhost:8765` "cannot connect" page → owner copies the address → pastes it
  into the channel's box on the renewal page → submits → page shows the result.
- States, per channel row:
  - working — "Connected" with the YouTube channel name;
  - dead — "Disconnected: <Google's reason>" and the Renew action highlighted;
  - check failed — "Could not check: <reason>" (e.g. Google unreachable), Renew still available;
  - renewal started — the consent link, the copy-the-address instructions, the paste box;
  - success — "Renewed — connected as <channel name>";
  - refused — the R-4 / R-5 message, previous state unchanged;
  - no keys — the channel is not listed (empty state when no channel has keys: "No channel has
    YouTube keys yet").
- No permission: the operator login challenge, like every other page.
- Design reference: none — the flow above is the design; the page follows the existing dashboard
  style.
- Accessibility: every action reachable by keyboard; the paste box has a visible label; states are
  told in text, not by colour alone.

## Constraints & out of scope
- Sensitive area: YouTube credentials & upload
- Only the refresh token changes. Client id / secret, playlist and proxy stay managed by `.env` +
  setup script, as today.
- The dashboard never writes `.env`. After a dashboard renewal `.env` holds a stale token; by R-7
  that is harmless.
- Out of scope: a hosted OAuth redirect (needs a public HTTPS address and a "Web application"
  client), Google verification of the consent screen, renewing from Telegram, automatic renewal.
- `config/get_youtube_token.py` stays as the fallback path for a brand-new channel.
- Split: considered; kept as one — Analyst + owner, 2026-12-21: one user capability (renew a
  channel connection), 9 criteria.
- The repository is public: no server address appears in code, docs or tests; the dashboard address
  for R-8 is configuration.

## Acceptance criteria
- [ ] AC-1 — The renewal page lists each channel with keys and its live state: a channel whose token
  exchange succeeds shows working; one whose exchange answers `invalid_grant` shows dead with the
  reason; one whose exchange cannot be made shows "could not check"; with no channel holding keys
  the page shows the empty state.
- [ ] AC-2 — Starting a renewal for a channel gives a consent link built from that channel's own
  client id, with offline access, forced consent, the four scopes of R-2 and a `localhost:8765`
  return address; the link differs per renewal (it cannot be replayed into another one).
- [ ] AC-3 — Pasting the returned address of a renewal started for that channel, whose code Google
  exchanges for a refresh token belonging to the same YouTube channel, replaces the stored token,
  drops any cached access token for that channel, and shows success with the channel name.
- [ ] AC-4 — When the new token belongs to a different YouTube channel, the paste is refused naming
  that channel, and the stored token is byte-for-byte unchanged.
- [ ] AC-5 — Each R-5 case (no code, unknown / other-channel / older-than-10-minutes renewal,
  consent denied, code rejected by Google, no refresh token in the answer, channel without OAuth
  client, channel without a recorded YouTube channel id, address from a superseded renewal) is refused with its own message and leaves the stored token unchanged.
- [ ] AC-6 — No refresh token, client secret or pasted code appears in any page, message or log
  line produced by the renewal page, in success or failure.
- [ ] AC-7 — The renewal page and its actions answer the login challenge without operator
  credentials.
- [ ] AC-8 — Channel setup leaves a channel's stored refresh token unchanged when `.env` holds a
  different one, and says so in its report by key name only; when the `.env` client id differs too, the report also
  says the stored token belongs to the previous client and must be renewed from the dashboard; a channel with no stored token still
  gets the `.env` token, as today.
- [ ] AC-9 — The daily token check's alert for a dead channel contains the renewal page link when a
  dashboard address is configured, the page named in text when none is, and no longer mentions
  `config/get_youtube_token.py`.

## Definition of Done
- [ ] Every acceptance criterion mapped to proof (test or reproducible observation)
- [ ] `scripts/check` green
- [ ] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [ ] Docs / ADRs updated if behavior or architecture changed
- [ ] Spec moved to `specs/done/` (it becomes immutable there)

## Scorecard (fill at ship — honest numbers make the process improvable)
| Metric | Value |
|---|---|
| Spec revisions | |
| Fix rounds | |
| Review findings: real / noise / deferred | |
| Regressions introduced | |
| Bugs escaped to production | |
