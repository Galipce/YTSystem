# ADR 0016: optional proxy for YouTube API calls

**Status:** Accepted
**Date:** 2026-07-29

## Context

This VPS hosts several unrelated projects (see
[[ytsystem-vps-deployment]]) sharing one static outbound IP, this
channel's ("Mind Patterns") YouTube API traffic included. User request
(2026-07-29): give this channel's YouTube API traffic a dedicated egress
path, independent of this shared VPS's IP, for resilience/isolation -
so this channel's API access doesn't depend on whatever else happens to
that IP from unrelated projects on the same box.

## Decision

- New `settings.youtube_proxy_url` (`shared/config.py`), empty by default
  (direct connection, unchanged behavior).
- `YouTubeClient.__init__` reads it once into `self._proxy` (`None` if
  unset); every one of the file's 11 `httpx.AsyncClient(...)`
  constructions now passes `proxy=self._proxy`.
- httpx 0.27's current parameter is `proxy=` (a single URL string), not
  the deprecated `proxies=` dict - matches the pinned version in
  `requirements-common.txt`.
- No new dependency for a plain HTTP(S) proxy. SOCKS5 would need the
  `httpx[socks]` extra - not added since the format isn't decided yet.

## Consequences

- Doesn't fix anything by itself - a real proxy (residential/mobile IP,
  e.g. Bright Data/Smartproxy) still needs to be provisioned and
  `YOUTUBE_PROXY_URL` set per environment for this to take effect.
- Every YouTube API call (branding, upload, analytics, quota-tracked
  reads) now goes through the same proxy - there's no per-call-type
  override; if that's ever needed, `self._proxy` would need to become
  per-endpoint instead of one client-wide value.
- Other projects on this VPS wanting the same resilience benefit need
  the equivalent change made independently in their own repos - not part
  of this repo.
