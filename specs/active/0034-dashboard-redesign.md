# Spec 0034 — The dashboard shows what waits for the owner (mini)

- Status: Approved
- Mode: lite
- Plan: `specs/plans/0034-plan.md`
- Self-critique: done
- Sensitive area: none (sign-in, review decisions and upload rules are not changed)
- Source: owner, chat 2027-01-01 ("bir de şu sistemin frontendini güzel bir hale getir burada da bana onaya gelme senin tüm önerilerini kabul ediyorum"); approved under that standing delegation

## Intent
The home page opens with niche charts from the research phase and a row of ten links; what the owner has to do
today is spread over three pages, half in English. The owner reads Turkish and does not write code. The
dashboard gets one frame for all pages, a home page that answers "what waits for me, what is being made, what goes
public next", and Turkish labels on the pages used every day.

## Changed behavior
- [ ] CB-1 — The home page lists, grouped by task and oldest first in each group, each video waiting for review, each approved video waiting for upload (or that cannot be uploaded), each video uploaded in the last 30 days whose Short is missing, and each Short waiting for its related video, with a link to the page where it is done; with nothing waiting it says so.
- [ ] CB-2 — The home page shows per active channel how many videos stand at each production step, and the publications YouTube will make next, in Istanbul time.
- [ ] CB-3 — The home page shows today's Claude requests against the daily cap and this month's spend. Without a database it still opens and says what it cannot show.
- [ ] CB-4 — Every signed-in page except the channel diagnosis report shares one frame: the same menu with the current page marked, usable by keyboard and on a phone. The research charts have their own page, `/research`.
- [ ] CB-5 — Home, videos, video page, review, related videos and YouTube connections are in Turkish. Texts that come from the system's checks stay as they are stored, and so do the messages of `shared/youtube_oauth.py`.

## Preserved behavior
- [ ] PB-1 — Every form, address, button action and confirmation rule works as before: approve, reject, note, thumbnail choice, upload, late reject, connection renewal.
- [ ] PB-2 — Sign-in covers every page as before; the public about and privacy pages look as before.
- [ ] PB-3 — A state or a verdict is always said in words, never by colour only.

## Out of scope
The scorecard and channel-change pages keep their English wording (the scorecard shares it with the Telegram message); the diagnosis report keeps its own design; no new data is collected.

## Definition of Done
- [ ] `scripts/check` green
- [ ] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [ ] Criterion ↔ evidence table complete for CB-* **and** PB-* (UI: before/after screenshots, agent-captured, judged at SHIP)
- [ ] Spec moved to `specs/done/` (immutable there)
