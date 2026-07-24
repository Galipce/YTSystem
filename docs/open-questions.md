# Open Questions

## 1. CLAUDE.md §3 references existing docker-compose infra that isn't present

CLAUDE.md says redis/worker/scheduler containers already exist and instructs preserving them. The repo directory contains only `CLAUDE.md` — no compose file, no services, no `.git`. Need confirmation from the user:

- Is there a prior version of this project elsewhere (different path, different machine, not yet cloned/pulled) that should be brought in before M0 scaffolding starts?
- Or is CLAUDE.md describing the *target* state prematurely and M0 should genuinely bootstrap from zero?

Until answered, M0 work proceeds as a from-zero bootstrap (see `docs/current-state.md`).

## 2. platform_watcher has no AI summarization (M1)

CLAUDE.md §5.1 asks platform-watcher to "topla[yıp] özetle[sin]" (collect and summarize). M1 only collects and stores raw RSS entries (title/link/date) — no summarization model is wired up because no LLM API key is provisioned for this service yet. Revisit once we decide which model/key to use for that (likely Claude, given the rest of this project runs through Claude Code).

## 3. Neal Mohan's annual letters/speeches aren't tracked

CLAUDE.md §5.1 names these as a platform-watcher source. There's no dedicated RSS/API feed for them (unlike the YouTube Official Blog or Creator Insider's channel). Left out of M1's automated collection; would need manual tracking or ad-hoc scraping if this becomes important.

## 4. pytrends (Google Trends) may get rate-limited from the VPS

`services/trend_collector` uses `pytrends`, an unofficial scraper of Google Trends. Datacenter/VPS IPs are commonly rate-limited or CAPTCHA'd by Google for this. M1 handles failures gracefully (log + skip per keyword) but doesn't solve the underlying fragility — if `trend_snapshots` looks thin on `google_trends` rows, check `trend_collector` logs before assuming there's no demand signal.

**Confirmed on 2026-07-24:** the Contabo VPS's IP is consistently 429'd by Google Trends (retried directly, still blocked). This flatlined every niche's `demand_score` at the same neutral default, which meant no candidate could differentiate enough to clear the 70-point pilot threshold. Fixed in `services/niche_analyzer/scorer.py`: when there's no fresh `google_trends` data for a niche, demand now falls back to a YouTube search-volume proxy (average view count of the niche's top search results, from the same `search.list` call already made for competition scoring — no extra 100-unit cost) instead of a flat number. Real Google Trends data should still be preferred when it's flowing; this is a degraded-mode fallback, not a replacement. If pytrends keeps getting blocked long-term, consider a paid Trends-alternative API or a proxy/residential IP.

## 5. niche_analyzer's RPM/producibility/policy-risk/multilingual figures are heuristic

`config/rpm-benchmarks.yaml` is grounded in web-searched 2026 industry estimates (cited in the file), not our own Analytics data — there is no history to measure yet. `config/niches.yaml`'s producibility/policy_risk/multilingual_scalability fields are hand-estimated, documented as revisable. Once channels are live, CLAUDE.md §5.4's feedback loop should replace these with real measured figures.

As of ADR 0003 (2026-07-24), RPM is further approximated as base-US-RPM × a per-country multiplier rather than an independently researched figure per (category, country) pair — see the ADR for why, and revisit once real Analytics data exists.

## 6. Category redesign (ADR 0003) may still not clear the pilot threshold — that's expected, not a bug

The 4 trend-reactive categories × 6 countries give the scoring model a much bigger surface than the original 8-niche, US-only run, but there's no guarantee a combination clears 70 either. CLAUDE.md §5.2's threshold is a decision aid for launching a 10-video pilot, not a hard gate — if nothing clears it after this redesign, the next step is a human call (pick the top-ranked candidate anyway, or expand/adjust the category list further), not more automatic model tweaking.
