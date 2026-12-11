# Open Questions

## 1. CLAUDE.md §3 references existing docker-compose infra that isn't present

CLAUDE.md says redis/worker/scheduler containers already exist and instructs preserving them. The repo directory contains only `CLAUDE.md` — no compose file, no services, no `.git`. Need confirmation from the user:

- Is there a prior version of this project elsewhere (different path, different machine, not yet cloned/pulled) that should be brought in before M0 scaffolding starts?
- Or is CLAUDE.md describing the *target* state prematurely and M0 should genuinely bootstrap from zero?

Until answered, M0 work proceeds as a from-zero bootstrap (see `docs/current-state.md`).

## 2. ~~platform_watcher has no AI summarization~~ — Resolved 2026-07-27

**Resolved:** every newly-collected `PolicyUpdate` row now gets a real Claude call (`prompts/platform_watcher/v1.md`) producing a Turkish `ai_summary` + `relevance` (`high`/`medium`/`low`, judged against whether it could require a pipeline behavior change). See ADR 0011. Surfaced in both `report_builder`'s weekly bulletin and the dashboard's `/api/policy-updates`.

## 3. Neal Mohan's annual letters/speeches aren't tracked

CLAUDE.md §5.1 names these as a platform-watcher source. There's no dedicated RSS/API feed for them (unlike the YouTube Official Blog or Creator Insider's channel). Left out of M1's automated collection; would need manual tracking or ad-hoc scraping if this becomes important.

## 4. pytrends (Google Trends) may get rate-limited from the VPS

`services/trend_collector` uses `pytrends`, an unofficial scraper of Google Trends. Datacenter/VPS IPs are commonly rate-limited or CAPTCHA'd by Google for this. M1 handles failures gracefully (log + skip per keyword) but doesn't solve the underlying fragility — if `trend_snapshots` looks thin on `google_trends` rows, check `trend_collector` logs before assuming there's no demand signal.

**Confirmed on 2026-07-24:** the Contabo VPS's IP is consistently 429'd by Google Trends (retried directly, still blocked). This flatlined every niche's `demand_score` at the same neutral default, which meant no candidate could differentiate enough to clear the 70-point pilot threshold. Fixed in `services/niche_analyzer/scorer.py`: when there's no fresh `google_trends` data for a niche, demand now falls back to a YouTube search-volume proxy (average view count of the niche's top search results, from the same `search.list` call already made for competition scoring — no extra 100-unit cost) instead of a flat number. Real Google Trends data should still be preferred when it's flowing; this is a degraded-mode fallback, not a replacement. If pytrends keeps getting blocked long-term, consider a paid Trends-alternative API or a proxy/residential IP.

## 5. niche_analyzer's RPM/producibility/policy-risk/multilingual figures are heuristic

`config/rpm-benchmarks.yaml` is grounded in web-searched 2026 industry estimates (cited in the file), not our own Analytics data — there is no history to measure yet. `config/niches.yaml`'s producibility/policy_risk/multilingual_scalability fields are hand-estimated, documented as revisable. Once channels are live, CLAUDE.md §5.4's feedback loop should replace these with real measured figures.

As of ADR 0003 (2026-07-24), RPM is further approximated as base-US-RPM × a per-country multiplier rather than an independently researched figure per (category, country) pair — see the ADR for why, and revisit once real Analytics data exists.

## 6. Category redesign (ADR 0003) may still not clear the pilot threshold — that's expected, not a bug

**Resolved 2026-07-24:** after ADR 0004 broadened to 6 categories, `psychology_behavior_daily` cleared 70 decisively in all 6 countries (71.4-75.2, not a borderline call like finance's 69.3 was). Decision: `psychology_behavior_daily` / US, per `docs/current-state.md`. Kept here as a reminder for future category/geo expansions: the threshold is a decision aid, not a hard gate — if a future redesign still doesn't clear it, that's a human call (pick top-ranked anyway, or expand further), not more automatic model tweaking.

**Update 2026-08-04:** `niche_analyzer` runs daily and the picture has since shifted — `finance_markets_daily`/US scored 75.6-76.7 for two straight days (2026-08-01/02) while `psychology_behavior_daily`/US had settled to 58-60 (below 70) every run since 2026-07-26. The original 74.9 looks like it may have been an outlier rather than the steady-state score. Not acted on yet — flagged mid-session, deprioritized in favor of the inauthentic-content-policy pipeline work (ADR 0019). Revisit: is finance's lead durable over a longer window before considering a second channel/niche.

## 7. Pixabay attribution requirement is ambiguously sourced

Pixabay's Content License page states attribution is not legally required for commercial use of images/video from the API. At least one third-party API-integration guide (surfaced via web search, not Pixabay's own docs) claims the API's separate *Terms of Use* expect attribution (photographer name + link) displayed next to each image. `shared/pixabay_client.py`/`services/asset_gen/generator.py` store `pixabay_id`/`page_url` per stock scene regardless (docs/decisions/0019) so attribution could be added to the video description later without re-fetching, but whether it's actually required has not been independently confirmed against Pixabay's primary Terms of Use document.

## 8. asset_gen re-generates near-duplicate AI images instead of reusing a library

User note (2026-08-04): the Kie.ai fallback path in `services/asset_gen/generator.py` calls `generate_image` fresh for every scene with no AI-generated fallback, every time - even when a very similar or effectively identical image (same concept/keyword) was already generated for a prior scene or a prior video. This wastes Kie.ai credits/quota and time. Proposed direction (not implemented yet): a reusable asset library keyed by `stock_search_query`/`image_prompt` (or an embedding of it) so a close-enough existing image gets reused instead of regenerated - needs a similarity threshold (too loose and scenes start looking repetitive again, which is exactly what CLAUDE.md section 2's originality requirement and ADR 0019 are trying to avoid) and a storage/lookup mechanism (a new table, or a local file-based index under `data/media/`). Scoped out of ADR 0019; revisit as a follow-up once the current stock-sourcing pipeline is confirmed working end-to-end.

## 9. ~~Are build.nvidia.com's free models allowed for production use?~~ — Answered 2026-12-06: NO

Text (`nvidia/nemotron-3-super-120b-a12b`), vision and Magpie TTS run on a free nvapi- key from
build.nvidia.com, which is governed by the "NVIDIA API Trial Terms". On NVIDIA's developer forum
(https://forums.developer.nvidia.com/t/clarification-on-trial-api-use/334275) an NVIDIA representative
reportedly said production use needs an NVIDIA AI Enterprise license. The terms text itself was not
verified (strategy report 2026-12-06, §3). This affects both existing channels' text/TTS path, not only
a new channel. Unresolved: read the current trial terms; if production use is excluded, decide between
a licensed path, a self-hosted open model, or another free provider (cost principle, `docs/domain.md`).

**Answer (2026-12-06, read from the official PDF
https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf):**
§1.2 "NVIDIA will provide you access to the API Service for limited trial purposes only and without use
of the API Service or Generated Content in production." §1.4 "Unless you purchase a Subscription from
NVIDIA or a Service Provider (as applicable), you may only use the API Service for internal testing and
evaluation purposes, not in production." §6.3: Generated Content is owned by the user unless the model's
own license says otherwise. → The current text, vision and Magpie TTS path for monetized channels is
outside these terms. Replacing it (a compliant free or capped-paid path) is an owner decision; the
document carries no version/date line.

**Decision (2026-12-07):** ADR 0022 — Claude Haiku 5.5 + self-hosted Kokoro-82M, $15/month prepaid cap.

## 10. Home Linux machine instead of the VPS

Owner decision (2026-12-07): the VPS stays off; one of the owner's own computers is converted to Linux and
used as the server. Unresolved before the first deploy there:
- Hardware: CPU cores, RAM, disk — Kokoro, ffmpeg assembly, Postgres, redis, live streaming and VidPulse
  share it (the stack runs 20 containers today).
- Deploy path: keep Dokploy (merge to `master` = deploy, `.env` wipe trap) or plain `docker compose`
  from a checkout.
- Reachability: the dashboard needs HTTPS (`docs/security.md`); a home IP is usually not public →
  tunnel (Cloudflare Tunnel or Tailscale, both free) instead of opening router ports.
- Uptime: power/network outages stop crons and uploads; arq jobs must resume after a reboot
  (`restart: unless-stopped`).
- Upside: a residential IP may stop the Google Trends 429s and yt-dlp blocks seen from the VPS.

## 11. Thumbnail impressions without the weekly Studio upload

Spec 0021 (plan R-2): the Analytics API rejects `impressions` / `impressionsClickThroughRate`
("Unknown identifier", `dashboard/app/diagnosis.py`), so the scorecard reads them from the Studio
"Content" export the owner uploads weekly. Unverified: whether the YouTube **Reporting** API's
reach reports carry per-video thumbnail impressions. If they do, they are bulk daily jobs that
start on the day the job is created (no history), need a job manager in the sensitive
`shared/youtube_client.py`, and must stay free. Decide after the 2027-02-08 report.
