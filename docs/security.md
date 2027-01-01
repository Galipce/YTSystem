# Security

> Filled at bootstrap (2026-12-06). Baseline rules agents must honor in every plan and review.

## Secrets
- Secrets never enter the repo, specs, prompts, or chat. `.env` is gitignored; `.env.example`
  lists every variable (empty values) and is updated in the same commit that adds one.
- Agents never print secret values, even when debugging (`wc -l .env` is fine; `cat .env` is not).
- Per-channel YouTube credentials live in the `channels` table. **Gap (2026-12-06):** they are
  stored as plain text, although the original constitution required encryption at rest — backlog B-3.
- The Claude subscription token (`CLAUDE_CODE_OAUTH_TOKEN`, spec 0003) and the optional second one
  (`CLAUDE_CODE_OAUTH_TOKEN_2`, spec 0031: used while Claude refuses the first, never to get past a usage
  limit) are used only by
  `services/claude_text`. Like every secret it reaches all containers through the one shared `.env`;
  the CLI that claude_text starts gets an allow-listed environment (no other secret of
  the pipeline, never `ANTHROPIC_API_KEY`). The CLI gets one
  key at a time, and the key is taken out of every error text. A token is valid for one year — renew with
  `claude setup-token` when a sign-in failure alert arrives.

## Input & output
- Model output is untrusted input: parsed leniently, then validated against its schema before use
  (`docs/conventions.md`, Error handling). It is never used to build shell commands, and never executed, with one
  exception: the code of a drawn scene (spec 0032, ADR 0026). That code passes the allow-lists of `shared/scene_code.py`
  and then runs only in `scene_render`, a container with no secret, no port, no volume, no capability, a read-only root and a
  network without a way out. Nothing else may ever run in or be added to that container or its network.
- Web text reaches the model only in the fact check (spec 0030, ADR 0025): the CLI gets WebSearch and nothing
  else. Code reads the source addresses from the search results themselves, drops a verdict whose address is
  not among them, and lets a correction replace only sentences a finding names. The dashboard links only
  `http(s)` addresses and escapes the rest.
- ffmpeg/ffprobe are called with argument lists, never through a shell string with interpolated text.
- Dashboard uploads (`/vidpulse`) are checked for type and size before being stored or forwarded.
- Error messages and alerts never contain secrets, tokens or full request headers.

## AuthN / AuthZ
- Single operator (the channel owner). The whole dashboard — pages, data endpoints, actions,
  `/media`, unknown paths — requires the operator's HTTP Basic credentials
  (`DASHBOARD_USERNAME`/`DASHBOARD_PASSWORD`, spec 0001, `dashboard/app/auth.py`). Public by
  design, exactly: `/about`, `/about/<slug>`, `/privacy`, `/privacy/<slug>` (Google OAuth
  verification), `/static/style.css` (their stylesheet), `/health` (Docker healthcheck).
- Default deny: a new route, mount or static file is protected unless it is added to the public
  list on purpose.
- Never run the dashboard with a `--root-path` that starts with a public path (`/about`,
  `/privacy`): the auth check would see the public prefix while routing serves a protected page.
- Fail closed: missing credentials refuse every protected request (a wiped `.env` locks the
  dashboard, it never opens it). Comparison is constant-time and case-sensitive.
- Basic credentials need HTTPS between browser and dashboard (deploy check).
- YouTube OAuth scopes are the minimum the services use (upload, read analytics).
- The dashboard's `/youtube-connections` page (spec 0026) is the one web path that writes a
  credential: a channel's refresh token, only after the pasted code belongs to a renewal this page
  started for that channel within 10 minutes (state + PKCE, accepted once), Google granted every
  permission asked for, and the new token reaches that same YouTube channel. The token, client secret and code never appear in a page, message or log; a
  failed save reports the error type only (a database error carries its bound values).

## Dependencies
- New dependencies must be open source with a license that allows commercial use, free of charge,
  pinned at least to `x.y.*`, and justified in the PR (what it replaces, why not stdlib/existing).
- A paid SaaS SDK or API needs a cost ADR first (`docs/domain.md`, Cost principle).
- Prefer packages already in the image; every extra heavy dependency slows every check run.

## Review lens
Security is a mandatory dimension of every independent review (see `prompts/review.md`), not a
separate afterthought phase. Changes in a sensitive area (`docs/domain.md`) get the extra checks
listed there.
