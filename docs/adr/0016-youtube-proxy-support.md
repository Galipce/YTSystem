# ADR 0016: optional proxy for YouTube API calls

**Status:** Accepted
**Date:** 2026-07-29

## Context

This VPS runs 3 separate automated YouTube channels' pipelines (this
repo's "Mind Patterns" channel plus two others), all sharing one static
IP for every YouTube Data/Analytics API call. Multiple automated
channels uploading from one shared IP is a real correlation signal
platform abuse-detection systems watch for - not confirmed to have
caused any issue yet, but worth mitigating proactively given CLAUDE.md's
own emphasis on staying policy-compliant.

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
- The other 2 channels' pipelines (separate repos) need the equivalent
  change made independently - not part of this repo.
