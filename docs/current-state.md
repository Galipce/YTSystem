# Current State

> What exists right now. The newest snapshot is authoritative; older sections are history and
> lose where they conflict with it. Rules and architecture live in `AGENTS.md` and `docs/`.

## Snapshot (2026-12-06) — refreshed from the code and git history

Source: the code on `master` @ 6ca5d89 and git history up to 2026-09-17 (no commits between
2026-09-17 and 2026-12-06). **Live state is not visible from the repo**; every field marked
*unknown* is for the owner to fill from the dashboard (`/videos`, `/channels/<slug>/diagnosis`).

**Live (owner, 2026-12-07): the VPS subscription has ended — the VPS, its Postgres data (channels,
video states, analytics, niche scores, per-channel YouTube tokens) and Dokploy are gone; no dump
exists.** Production is now the owner's home Linux server (`docs/open-questions.md` #10), run with
plain `docker compose` from `~/ytsystem`; it is updated only by an explicit `git pull` (merging to
`master` deploys nothing by itself). Running there since 2026-12-07: `postgres` (fresh, migrated to
0029), `redis`, `claude_text` (live smoke call passed). Every pipeline service, the uploader and the
dashboard are stopped. The channels are re-created with `scripts/bootstrap_channels.py` and
re-authorised once specs 0004 (Kokoro TTS) and 0005 (vision) ship; the YouTube channels and their
videos themselves are unaffected.

**Deploy note, spec 0002 (Claude text + spend cap).** On the next server (VPS or the owner's home
Linux machine, `docs/open-questions.md` #10), before any channel is un-paused:
1. `.env`: `TEXT_PROVIDER=anthropic`, `CLAUDE_TEXT_MODEL=claude-haiku-5-5`,
   `ANTHROPIC_MONTHLY_CAP_USD=15`, a real `ANTHROPIC_API_KEY` (prepaid credit, auto-reload off in
   the Console), `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID`. Any other `TEXT_PROVIDER` value stops
   the services at startup.
2. `alembic upgrade head` (creates `llm_spend_months`, migration 0028).
3. One live smoke call — `generate_json` at effort `low` — must answer and add a row to
   `llm_spend_months` (~$0.001); it also confirms Haiku 5.5 accepts adaptive thinking + effort.
4. Channels stay paused until specs 0004 (Kokoro TTS) and 0005 (vision) ship: narration and the
   vision checks still use build.nvidia.com.

**Deploy note, spec 0003 (text on the Claude subscription, ADR 0023)** — the owner's home Linux
server, `docker compose` from `~/ytsystem` (replaces the spec 0002 API path):
1. `.env`: `TEXT_PROVIDER=claude_code`, `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`, run by
   the owner on a machine with a browser), `CLAUDE_DAILY_REQUEST_CAP=100`, Telegram values.
   `ANTHROPIC_API_KEY` stays **empty** — `claude_text` refuses to start with one.
2. `alembic upgrade head` (migration 0029: `llm_usage_days`, `llm_pauses`).
3. `docker compose up -d --build claude_text`, then one live smoke call through it (one JSON task
   at effort `low`): it must answer, add 1 to today's `llm_usage_days` row, and confirm the model id
   `claude-haiku-5-5` and the CLI's JSON fields (plan 0003, R-2/R-6).
4. Channels stay paused until specs 0004 (Kokoro TTS) and 0005 (vision) ship.

**Deploy note, spec 0004 (Kokoro narration)** — home server:
1. `.env`: `TTS_PROVIDER=kokoro`, `KOKORO_URL=http://kokoro:8880`; `docker compose up -d kokoro`
   (image `ghcr.io/remsky/kokoro-fastapi-cpu:v0.10.0`, ~1.3 GB RAM idle).
2. Samples: `docker compose run --rm --no-deps dashboard python -m scripts.kokoro_samples` writes one
   `.wav` per American / British English voice to `/mnt/data/ytsystem/data/voice_samples/`.
3. The owner picks one voice per channel (never the same voice twice); it goes into `KOKORO_VOICES`
   in `scripts/bootstrap_channels.py` in its own commit, before the channels are re-created.
4. Until then narration refuses for a channel without a voice — by design (spec 0004, AC-2).

**Deploy note, spec 0005 (vision on the subscription)** — home server:
1. `.env`: `VISION_PROVIDER=claude_code`, `COHERENCE_CHECK_ENABLED=false`. Nothing visual goes to
   build.nvidia.com any more; the stock-relevance check is off on this provider.
2. Benchmark 2026-12-07 (Mind Patterns, 20 cases, 20 requests): **claude-haiku-5-5 FAILED** —
   11/20 correct; mismatched 10/10 rejected, but own-narration cases only 1/10 accepted
   (`config/benchmarks/vision-2026-12-07-claude-haiku-5-5.json`). So the edit-coherence check stays
   off; every video's history says `edit_coherence=SKIPPED (...)` and human review is the visual
   check. Haiku's reasons name concrete weak matches in the published videos; the benchmark also
   pairs frames with 3–5-word auto-caption fragments, not whole narration lines (B-14).
3. Re-run: `docker compose --profile tools run --rm vision_bench python -m scripts.vision_benchmark
   --channel <url>`; copy the result into `config/benchmarks/`, commit it, rebuild quality_gate, and
   only then set `COHERENCE_CHECK_ENABLED=true`.

**Deploy note, spec 0007 (channels re-created)** — home server:
1. `docker compose run --rm --no-deps dashboard alembic upgrade head` (only the dashboard image carries `alembic.ini`) (migration 0030,
   `published_videos`).
2. Per channel, "YouTube access on the home server" in `docs/youtube-channel-setup.md`: own Google
   Cloud project, consent screen **In production**, Desktop OAuth client, token tool in Docker on the
   owner's computer, `<SLUG>_YOUTUBE_*` keys typed into `.env` by the owner.
3. `docker compose --profile tools run --rm channel_setup python -m scripts.bootstrap_channels
   --import-published`; on "verified", the same with `--activate mind_patterns`.
4. Delta Ledger stays placeholder until its own channel and OAuth client exist.

**Deploy note, spec 0008 (metadata validation + channel audit)** — home server:
1. `docker compose run --rm --no-deps dashboard alembic upgrade head` (migration 0031,
   `videos.metadata_validation`); rebuild `metadata_gen`, `uploader`, `dashboard`, `channel_setup`.
2. `docker compose --profile tools run --rm channel_setup python -m scripts.audit_channel mind_patterns`
   — read the checklist; every `attention` line is the owner's decision before activation.

**Deploy note, spec 0033 (the channel Line Item)** - home server, no migration, after spec 0032 and 0034:
1. Build one at a time: `scene_render`, `idea_gen`, `script_gen`, `asset_gen`, `quality_gate`, `metadata_gen`, `thumbnail_gen`, `assembler`, `originality_gate`,
   `scheduler`, `dashboard`, `channel_setup`; `up -d --no-deps` for all but `channel_setup`. `uploader` stays stopped.
2. `docker compose --profile tools run --rm channel_setup python -m scripts.bootstrap_channels` creates the channel as `placeholder`.
   It checks the other channels too and pauses one whose YouTube access fails: read the status line of each after the run.
3. The owner's steps: `docs/youtube-channel-setup-line-item.md`. Rollback: the previous images; a `placeholder` row is ignored.

**Deploy note, spec 0032 (drawn scenes)** - home server, no migration, from the branch of spec 0032 (it holds 0030 and 0031). Needs
Docker Engine 28 or newer (the isolated network):
1. Build `scene_render`, `claude_text`, `asset_gen`, `script_gen` (new script and fact-check prompts) one at a time; `up -d --no-deps` in that order, while no video is in
   ORIGINALITY_PASSED. `.env` may set `CLAUDE_SCENE_MODEL`, `CLAUDE_SCENE_REQUEST_CEILING`; the defaults are fine.
2. Inside `scene_render`: no route to the internet, Postgres, Redis or the host, and no secret in `env`.
3. Off switch for a channel: delete its `scenes.yaml` and rebuild `asset_gen`. Rollback: the previous images.

**Deploy note, spec 0031 (a second Claude key)** - home server, no migration, from the branch of spec 0031 (it
holds 0030):
1. `.env` (the owner): `CLAUDE_CODE_OAUTH_TOKEN` is the key to use first, `CLAUDE_CODE_OAUTH_TOKEN_2` the spare one.
   Both come from `claude setup-token`, on accounts of the owner's own.
2. `docker compose build claude_text`, then `docker compose up -d --no-deps claude_text` while no request is
   running. No other service changes.
3. One live call must answer. The log line `the key in ... was refused` and the Telegram message name a refused key.
4. Rollback: the previous image; it reads the first key only.

**Deploy note, spec 0030 (fact check before narration)** — home server: no `.env` change; migration 0041.
1. Build all services one at a time (`shared/` changed; all at once exhausts the memory), stop `asset_gen` first, then `alembic upgrade head`, then start
   `claude_text`, `script_gen`, `originality_gate`, `asset_gen`, `quality_gate`, `metadata_gen`,
   `thumbnail_gen`, `scheduler`, `dashboard`. `uploader` and `competitor_scout` stay stopped.
2. A video in ORIGINALITY_PASSED without narration is checked like a new one; one with narration goes on.
3. AC-14: `docker compose exec -T script_gen python - bde28f6c 1ea43edd < scripts/fact_check_probe.py` (two
   counted requests, writes nothing) must name the wrong Shopify headcount and the outdated Meta guidance.
4. Rollback: the previous image, then `alembic downgrade 0040`.

**Deploy note, spec 0024 (search-first topics and titles, number-first opening, audio language,
channel hygiene)** - home server:
**Done from the branch on 2026-12-17. Deploy `master` only when it holds the specs that run in production:**
since 2027-01-01 production runs the branch of spec 0034 (migration 0041), which also holds 0032 (drawn scenes); a `master` without
them does not know that migration, goes back to older prompts or reads the first Claude key only. The steps below are the record of that deploy.
1. `git pull`, `docker compose build` (idea_gen, script_gen, metadata_gen, uploader, scheduler,
   dashboard and every image that reads `shared/`).
2. **No upload from here until step 4a:** do not press Upload on `/videos` (uploads run only from
   that button, inside the dashboard - the `uploader` container does not upload on its own) until
   the AC-16 compare in 4a. An upload adds its video to playlists and would show up in the AC-16
   state below. Then, before the migration
   and before `up -d` (the backfill starts with the new scheduler), from the NEW image (read-only,
   reads no table of 0039) - define the shortcut in every shell you use for steps 2-4:
   `R="docker compose run --rm --no-deps -v /tmp:/tmp dashboard python -m scripts.channel_readback"`
   - AC-12 snapshot: `$R --snapshot /tmp/before-0024.json`;
   - AC-16 state (playlists, their videos, keywords): `$R --state-save /tmp/state-0024.json`;
   - write down one video whose title the owner edited in Studio **and that has no audio language
     yet** (`"audio": null` in `/tmp/before-0024.json`) - AC-12 names it below.
   Then migration to **0039**, `docker compose up -d`, then
   `docker compose stop uploader competitor_scout` (as before 0024). **The migration day
   is the restart day:** it records the deploy day (Europe/Istanbul) in `measurement_windows`, and
   the spec 0021 window starts again on the first Monday after it (a Monday deploy: the next
   Monday). Scorecards already sent stay as sent; no old-window scorecard is sent after the
   migration. AC-1 live line: `SELECT start, recorded_on FROM measurement_windows` - `start` is the
   first Monday strictly after `recorded_on`.
3. What changes: new ideas carry a search term (review card line); titles lead with it; openings
   follow the 0024 rules; every upload declares English audio; the scheduler's 11:00 UTC backfill
   sets English on older videos (100 per channel per day, 7,000-unit floor) and its 11:30 UTC job
   applies an approved channel-change list. **Still no Upload on `/videos` until step 4a.** Open
   `/channel-changes`, press "Build a new list" and check it. **Before pressing
   Approve**, with `R=...` as in step 2: `$R --state-compare /tmp/state-0024.json` must read
   "AC-16 since the saved state: nothing changed" on both channels. Then approve (or decline). If
   you decline: run the same compare again **once the next 11:30 UTC job has run** - it must still
   read "nothing changed" (the job left the declined list alone).
4. Each line below goes into plan 0024's Build evidence before AC-10/11/12/14/15/16 are ticked
   (plan R-15); `R=...` as in step 2.
   a. **AC-16, right after the 11:30 UTC job has applied the list** (the page says "applied") and
      before any Upload: `$R --state-compare /tmp/state-0024.json` - every change listed must be
      on the list the page showed (created playlists name their videos), and every item of that
      list must be there. With no Upload since step 2, no change it lists comes from an upload.
   b. From here, upload as usual with the Upload button on `/videos`. An `added <id>` line in any
      later state compare for a video uploaded after 4a is that upload's own playlist add, not the
      list. **AC-10: right after the first new long-form video and its Short are uploaded, and
      before the next 11:00 UTC backfill** (which would set English on any upload without it):
      `$R --video <first new long-form id> --video <its Short id>` - both lines read
      `defaultAudioLanguage='en'`. Record those two lines.
   c. After the backfill has finished (both channels): `$R --compare /tmp/before-0024.json
      --studio <the Studio-edited video>`: AC-11 "N of
      N declare one" with no "missing" and "not English: none"; AC-12 "N of N" and the Studio line
      "unchanged; audio None -> 'en' (backfilled)". A video that was scheduled before the deploy
      and published since then shows as changed (privacy private -> public): YouTube published it
      at its `publishAt`, the backfill sends no privacy - check its `scheduled_publish_at` is past
      and read it as expected, not as an AC-12 failure;
   d. AC-14/AC-15 lines of the same run: no "NO PLAYLIST", no "missing", retired playlists
      `private`, no clinical term.
5. AC-2 (Delta Ledger term kind), AC-5 (the four real December titles) and AC-6b - read-only
   reads; each result goes into plan 0024's Build evidence with the others (plan R-15). A criterion
   that cannot be shown this way is moved out of the spec at SHIP, never ticked (R-08).
   a. AC-5, any time after the deploy: the four December Delta Ledger long-form titles through the
      0024 template check - each line must name a shape, never `None`:
      `docker compose exec -T postgres psql -U <user> -d <db> -At -c "select p.title from
      published_videos p join channels c on c.id = p.channel_id where c.slug = 'delta_ledger' and
      coalesce(p.kind, 'long') not in ('short', 'shorts') and p.published_at >= '2026-12-01' and
      p.published_at < '2027-01-01' order
      by p.published_at" | docker compose exec -T dashboard python -c "import sys; from
      shared.title_rules import template_shape as t; [print(repr(x), '->', t(x)) for x in
      sys.stdin.read().splitlines() if x]"`. If the query does not show exactly the four titles
      the spec means, name them by hand and run them through the same check.
   b. AC-2 and AC-6b, on the first 5 Delta Ledger long-form scripts finished after the spec 0028 deploy
      (2026-12-24 19:55 UTC, plan 0024 A-7; the query needs `and v.created_at > '2026-12-24 19:55'`):
      `docker compose exec -T postgres psql -U <user> -d <db> -c "select v.id, v.search_term,
      v.metadata_titles, left(v.script, 600) from videos v join channels c on c.id = v.channel_id
      where c.slug = 'delta_ledger' and v.search_term is not null and v.script is not null order
      by v.created_at limit 5"`. Per video, record: the term is a company, product or event name
      (AC-2); within the script's first 75 words the actor's claim appears with a figure that is
      its own or tests it, or the script says it came with zero figures (AC-6b, A-7).
**Deploy note, spec 0025 (one thumbnail per video, five designs in rotation)** - home server:
1. Before the deploy (CB-6): render the samples of the two experimental designs per channel from a
   checkout of the branch, as in the 0023 note below (`python -m scripts.thumbnail_samples --out /out
   --designs experiments`, 3 topics × 2 designs per channel, at most 6 images); the owner approves them; the
   approval line goes into plan 0025's Build evidence.
2. No migration, no `.env` change. Rebuild `thumbnail_gen` and `dashboard` (and every image that
   reads `shared/`), `docker compose up -d`, then stop uploader/competitor_scout as usual.
3. What changes: a new long-form video gets one thumbnail, uploaded as is (no picker); per channel
   the designs rotate slot 1→5 (Mind Patterns: left_stack, right_stack, center_low, big_word,
   full_illustration; Delta Ledger: top_banner, left_block, split, big_number, before_after); the
   review card shows the design and slot. Videos with three variants keep them and their picker.
   The per-design views comparison is a later spec (about 30 days of data).

**Deploy note, spec 0023 (strong thumbnails: three variants per long-form video)** - home server:
1. Before the deploy (AC-11): the owner puts `GEMINI_API_KEY` (an AI Studio key on a billing-enabled
   project; Developer Program Cloud credits may cover it, ADR 0024) and `IMAGE_MONTHLY_CAP_USD=10`
   into the server env, then renders the samples from a checkout of the branch mounted over the
   running thumbnail_gen image, with `--no-ledger` (no migration yet; the run counts its own
   spend, budget US$1.5) - exact commands in `scripts/thumbnail_samples.py`'s docstring, output in
   `data/thumbnail_samples/` (about 18 images). The approval line goes into plan 0023's Build evidence.
2. `git pull`, `docker compose build` (idea_gen, thumbnail_gen, dashboard, uploader and every image
   that reads `shared/`), migration to **0038** (`videos.thumbnail_concept`, `thumbnail_variants`,
   `thumbnail_selected`; table `image_spend_months`), `docker compose up -d`, then
   `docker compose stop uploader competitor_scout`.
3. What changes: ideas made after the deploy carry a thumbnail concept (refused without a usable
   one); their long-form videos get three variants, the review card shows them with a picker and
   download links; the home page shows this month's Anthropic and image spend. Videos already in
   production, review, scheduled or published keep their one thumbnail; Shorts keep none.

**Deploy note, spec 0022 (daily cadence: one long-form and one Short a day)** - home server, **before
2026-12-14 00:00 Europe/Istanbul** (spec 0021's window freezes cadence and publishing hours):
1. Config and code only, no migration: `git pull`, `docker compose build` (the dashboard's upload
   button, the uploader and `shared/queue.py` in every worker read `config/channels/<slug>/calendar.yaml`),
   `docker compose up -d`, then `docker compose stop uploader competitor_scout` (upload stays the
   dashboard button). Deployed
   together with 0019 and 0021 when those are still pending: one build, migration to 0037, `up -d`.
2. What changes: every day Mind Patterns publishes a Short at 18:MM and its long-form at 19:MM,
   Delta Ledger at 11:MM and 12:MM New York (MM 0-45, the same minute for both). Slots already on
   YouTube keep their times; the next upload takes the first daily slot after the furthest one
   taken. A long-form whose same-day Short slot is less than `PUBLISH_LEAD_MINUTES` plus 15 minutes
   ahead (room for the button's long-form upload) goes to the next day. After the first real
   button upload, check the gap between the long-form's and the Short's "uploader:
   youtube_video_id=" history lines - if it nears 15 minutes, raise `SHORT_UPLOAD_MARGIN`
   (spec 0022, review r2, I-3). `SCHEDULED_AHEAD_LIMIT` 3 now means three days of slots.
3. Changing an hour later is a `calendar.yaml` edit and a deploy (`shorts_hour` before `hour` when
   `shorts_offset_days` is 0) - but not during the measurement window (spec 0021, requirement 4).

**Deploy note, spec 0021 (eight-week distribution measurement)** - home server, both channels
active (they are; checked 2026-12-12):
1. `git pull`, `docker compose build dashboard scheduler`, then `docker compose run --rm --no-deps
   dashboard alembic upgrade head` (migration 0037: `studio_exports`, `studio_video_stats`,
   `scorecard_sends` - new tables only), then `docker compose up -d dashboard scheduler`. Nothing
   else changes; uploader and competitor_scout stay stopped.
2. The window is fixed: 2026-12-14 to 2027-02-07 (Europe/Istanbul), week-8 report on 2027-02-08
   (`shared/measurement.py`; a change is a spec change). The format is frozen for both channels
   until then - bug, policy and quality fixes only; every merge to master is listed on the next
   scorecard.
3. The owner's weekly routine (~2 min, before Monday 09:00 Istanbul): YouTube Studio → Analytics →
   Content → Advanced mode → a range starting on or before 2026-12-14 → Export → .zip, per channel;
   upload it unchanged on `/scorecard`. Without it the scorecard says "no Studio data this week"
   for impressions, click-through and percentage viewed (the Analytics API has no impressions).
4. The scheduler sends the last completed week once, daily at 06:00 UTC: a failed Monday goes out
   the next day; a failure sends one Telegram line and never touches production.

**Deploy note, spec 0019 (channel separation: look, structures, publishing hour, owner's note)** -
home server, both channels stay paused until the owner un-pauses them:
1. `git pull`, then `docker compose build` **before** the migration (thumbnail_gen, assembler,
   script_gen, uploader and dashboard read the new `config/channels/<slug>/look.yaml`,
   `structures.yaml` and `calendar.yaml`), then `docker compose run --rm --no-deps dashboard
   alembic upgrade head` (migration 0036: `videos.script_structure`, `videos.owner_note` - both
   nullable), then `docker compose up -d` and `docker compose stop uploader competitor_scout`;
   rebuild `channel_setup` too (`--profile tools`, the audit compares the channels).
2. Run the audit: `docker compose --profile tools run --rm channel_setup python -m
   scripts.audit_channel`. Expected in the `== cross-channel (spec 0019)` section: one `attention`
   line, `on-screen style: mind_patterns / delta_ledger: same subscribe reminder` (the owner kept
   the shared animated clip, plan A-3); a `voice` attention means both channels have the same
   `tts_voice_id`.
3. What changes for videos already made (AC-8, plan A-5): videos in review, approved, scheduled
   or published keep their thumbnail, video and metadata; scheduled and published videos keep
   their publish time. A video approved or in review at the deploy is given its slot when it is
   uploaded, so it takes the new calendar: Mind Patterns 19:00-19:45, Delta Ledger 12:00-12:45
   New York. Only videos whose script is written after the deploy get a structure.
4. Before step 1, let the pipeline drain (review r1, I-1): no video between IDEA and
   PENDING_REVIEW. A Delta Ledger video still in production at the deploy would get the new
   thumbnail and on-screen style without a structure; if one is in flight, either wait for it to
   reach review or accept that mix (Mind Patterns' look is unchanged, so only Delta Ledger is
   affected). Also check for a video in review that was never validated (made before spec 0008):
   `docker compose exec postgres psql -U <user> -d <db> -c "select count(*) from videos where
   state = 'PENDING_REVIEW' and metadata_validation is null"` → 0; reject any it finds (the
   review card cannot show a note's break on such a video - the uploader would still stop it).

**Deploy note, spec 0018 (import finishes without page reads; dates from the channel feed)** - home
server, no migration, both channels stay as they are:
1. `git pull`, then rebuild only the setup image: `docker compose --profile tools build channel_setup`.
2. Re-run the import: `docker compose --profile tools run --rm channel_setup python -m
   scripts.bootstrap_channels --import-published`. A kept row with a date is no longer read from
   its page; missing kinds come from the listing's tab, missing dates from the channel's public
   feed (`youtube.com/feeds/videos.xml`, ~15 newest uploads), then one page read at most.
3. Paste the printed lines into the PR (AC-10): for Mind Patterns
   `mind_patterns: 122 published videos found, … without a date; … kinds filled, … dates filled`,
   every `<id>: no publish date` line, and a `date feed unavailable - …` line if one appears (a
   refused feed is a new piece of work, plan 0018 R-3). Then check that all 122 rows have a kind:
   `docker compose exec postgres psql -U <user> -d <db> -c "select count(*) from published_videos p
   join channels c on c.id = p.channel_id where c.slug = 'mind_patterns' and p.kind is null"` → 0.

**Deploy note, spec 0017 (Delta Ledger topic discipline, titles, sources and calendar)** - home
server, Delta Ledger stays placeholder or paused:
1. `git pull`, then `docker compose build` **before** the migration, then
   `docker compose run --rm --no-deps dashboard alembic upgrade head` (migration 0035:
   `videos.sources`, `published_videos.kind`, `.main_actor`, `.main_actor_mapped_by` - all
   nullable), then `docker compose up -d` and `docker compose stop uploader competitor_scout`;
   rebuild `channel_setup` too (`--profile tools`, it now carries `scripts/map_actors.py`).
2. If Delta Ledger's YouTube keys are in place: re-run the import first, so every imported row gets
   its kind (`... channel_setup python -m scripts.bootstrap_channels --import-published`). Then
   `... channel_setup python -m scripts.map_actors delta_ledger --show` - count the long-form rows;
   above 180 (3 requests x 60 titles) tell the owner before the real run. Then
   `... channel_setup python -m scripts.map_actors delta_ledger` (at most 3 Claude requests) and
   `--show` again for the owner's readable mapping. Without the keys the mapping runs at the first
   import instead.
3. The owner's corrections and same-actor groups live in `config/channels/delta_ledger/actors.yaml`;
   the calendar (Tue/Thu 19:00 New York, Short the day after) in `calendar.yaml` - both an edit plus a
   deploy. Delta Ledger videos already in review or approved keep their metadata; a video in
   production without `sources` is rejected at metadata before any Claude request and replaced.

**Deploy note, spec 0016 (lead time before a publish slot)** - home server: no migration.
`git pull`, `docker compose up -d --build`, then `docker compose stop uploader competitor_scout`.
`PUBLISH_LEAD_MINUTES` in `.env` is optional (default 60, whole minutes 0-1440; any other value
stops the services at startup).

**Deploy note, spec 0015 (publishing calendar and the Short link)** — home server, both channels
stay paused:
1. `git pull`, then `docker compose build` **before** the migration (the running dashboard image
   does not carry 0034 yet), then `docker compose run --rm --no-deps dashboard alembic upgrade head`
   (migration 0034: `videos.related_video`, nullable), then `docker compose up -d` and
   `docker compose stop uploader competitor_scout`.
2. Count what YouTube already holds: videos with `scheduled_publish_at` (or
   `shorts_scheduled_publish_at`) in the future keep their daily slots; the calendar starts after the
   furthest one. Shorts uploaded before deploy are never listed or reminded.
3. The calendar lives in `config/channels/<slug>/calendar.yaml`; a change is an edit there plus a
   deploy.

**Deploy note, spec 0029 (Mind Patterns 6 to 8 minutes)** - home server, no migration: **done from the
branch on 2026-12-25, before the measurement window started on 2026-12-28**; the steps are the record. script_gen and quality_gate both carry the range in their image, so they
switch together: fetch and fast-forward, `docker compose build script_gen quality_gate`; when no script job is
running, `docker compose stop script_gen`; when no Mind Patterns video is in SCRIPTED, ORIGINALITY_PASSED,
ASSETS_READY or ASSEMBLED, `docker compose up -d --no-deps script_gen quality_gate` (a video at IDEA is fine; never
pause the channel to drain it, BR-9; if no such moment comes before 2026-12-28, switch anyway and accept one
rejected and replaced video). Read back `load_format("mind_patterns")` in both containers. Watch
`format rules still broken` and `narrated length` lines.

**Deploy note, spec 0028 (Story Diamond), together with 0027** - home server: **done from the
branch on 2026-12-24, the window starts 2026-12-28**; the steps are the record. `git pull`,
`docker compose build script_gen scheduler dashboard`, `docker compose stop script_gen` (B-46),
`docker compose run --rm --no-deps dashboard alembic upgrade head` (migration 0040: one row in
`measurement_windows`, no schema change; **the day it runs is the restart day**), then
`docker compose up -d script_gen scheduler dashboard`. Read back: `SELECT start, recorded_on FROM
measurement_windows ORDER BY start` - the last `start` is the first Monday after `recorded_on`. Watch the
"story diamond:" part of script_gen's history lines.

**Deploy note, spec 0027 (Delta Ledger script length)** - home server, no migration of its own: `git pull`,
`docker compose build script_gen scheduler`, `docker compose up -d script_gen scheduler` (script_gen
is the only reader of the word range; the scheduler waits 30 minutes before it re-triggers one). The
server's `.env` must not set `CLAUDE_CALL_TIMEOUT_MAX_S` under 360. A format change inside the spec 0021 window: the owner
chose on 2026-12-24 to restart the window with the Story Diamond change, so deploy the two together.
Watch for Delta Ledger: `script_gen: format rules still broken` lines (65 of about 77 scripts
between 2026-12-12 and 2026-12-24), failed `generate_script` jobs (67 of 114 in ten days) and
`narrated length` rejections (1,300 words at the fastest measured voice leave only ~5 s above 8:06).

**Deploy note, spec 0026 (renew a YouTube connection from the dashboard)** - home server, no migration:
`docker compose build dashboard scheduler`, `docker compose up -d --no-deps dashboard scheduler`. Optional: the
owner sets `DASHBOARD_PUBLIC_URL` in the server's `.env`; without it the Telegram alert names the page in
words. Read back: `/youtube-connections` shows both channels connected; the first real renewal is the
last proof (all tests use a fake Google).

**Deploy note, spec 0014 (format: length and hooks)** — home server, both channels stay paused:
1. `docker compose run --rm --no-deps dashboard alembic upgrade head` (migration 0033:
   `videos.format_rules`, `.main_actor`, `.narrated_seconds` — all nullable).
2. `docker compose up -d --build` for every service (`shared/` changed; the assembler image now
   carries `config/channels/`), then `docker compose stop uploader competitor_scout`.
3. Nothing else: the ranges live in `config/channels/<slug>/format.yaml` (Mind Patterns 1,100–1,400
   words / 6–8 min since spec 0029, Delta Ledger 1,300–2,300 / 9–13 min since spec 0027); a new range is an edit there plus a
   deploy. Only scripts written after deploy are checked; the old `channels.script_*` length columns
   are not read any more (B-23).

**Deploy note, spec 0013 (topic discipline)** — home server, Mind Patterns stays paused:
1. Before the merge (plan 0013, R-4) — **done 2026-12-10**: migration 0032 is applied on the live
   database (backup `~/ytsystem-pre0032-20261210.dump`), the dry-run mapped all 122 published
   videos (0 left unmapped, 86 unused concepts, 5 Claude requests). How it was run, for a rerun:
   a worktree of the pushed branch (`git -C ~/ytsystem fetch origin feature/0013-topic-discipline &&
   git -C ~/ytsystem worktree add ~/ytsystem-0013 FETCH_HEAD`); in it, `ln -s ~/ytsystem/.env .env`
   (the services' `env_file: .env` is relative to the project folder) and `cp
   ~/ytsystem/docker-compose.override.yml .`; an extra compose file that renames the two images
   (`dashboard`/`channel_setup` → `image: ytsystem-0013-<service>`) — with `-p ytsystem` a `--build`
   would otherwise retag the live `ytsystem-<service>` images with branch code; then `docker compose
   -p ytsystem -f docker-compose.yml -f docker-compose.override.yml -f <extra> run --rm --no-deps
   --build dashboard alembic upgrade head` (0032 only adds nullable columns:
   `published_videos.concept`, `.concept_mapped_by`, `channels.idea_refused_until`,
   `.concept_low_alert_on` — master ignores them) and `… --profile tools run --rm --no-deps --build
   channel_setup python -m scripts.map_concepts mind_patterns --dry-run` (writes nothing). Remove the
   worktree and `docker rmi` the two `ytsystem-0013-*` images afterwards.
2. After the merge: `git pull`, `docker compose up -d --build` for every service (`shared/` changed),
   then `docker compose stop uploader competitor_scout`.
3. `docker compose --profile tools run --rm channel_setup python -m scripts.map_concepts mind_patterns`
   — the real run; the owner reads the table. A wrong mapping is corrected in
   `config/channels/mind_patterns/concept_overrides.yaml` (needs a deploy), then the script is run again.
4. From now on `--import-published` maps new videos itself (one Claude request at most per run).

**Deploy note, spec 0011 (daily production per channel)** — home server: `docker compose up -d --build` for every
service (`shared/queue.py` and `shared/config.py` changed, and each image carries its own copy of
`shared/`); no migration, no `.env` change (the limits default to 1 / 2 / 2). At deploy Mind Patterns already has videos in production and 2 waiting
for the owner, so nothing new starts until they finish and one waiting video is uploaded or rejected;
the scheduler log says `idea_gen held: channel=… waiting limit …` meanwhile. An originality fail or
blocked metadata now rejects the video at once (history names the reason) instead of a rewrite or a
blocked card.

**Deploy note, spec 0010 (longer Claude limit for the scene breakdown, B-19)** — home server:
`docker compose up -d --build claude_text asset_gen`; `.env` may set `CLAUDE_CALL_TIMEOUT_MAX_S`
(default 360). asset_gen now builds one video at a time: until spec 0011, a video waiting its turn there
can trigger a self-heal "stuck … likely a real bug" or stranded Telegram alert although it is only
queued (B-20) — check the asset_gen log before acting on it.

**Deploy note, spec 0009 (thumbnail without Kie.ai)** — home server: no `.env` change
(`KIE_API_KEY` stays empty, owner's decision 2026-12-08); `docker compose up -d --build
thumbnail_gen` (its image now carries ffmpeg). Each thumbnail's history line names its source
(`source=frame scene_N.mp4 (kie: not configured)`).

**Deploy note, VidPulse on the home server (VidPulse ADR 0005, 2026-12-08)** — quality_gate's Pulse
Score comes from VidPulse (`~/vidpulse`, its own compose project, branch with gate mode) on the same
Docker network (`ytsystem_default`, alias `vidpulse`): `LLM_PROVIDER=claude_code` (one request per
analysis through this repo's `claude_text`, counted in the daily allowance), `ANALYSIS_MODE=gate`
(hook frame + first 30 s of words, hook score only), no API key. YTSystem `.env`:
`VIDPULSE_API_BASE=http://vidpulse:8001`. The effective bar is stricter than on the VPS (SEO no
longer counted as 100) — thresholds re-checked in the weekly report reviews. competitor_scout is not
started (B-17).

### Process
- Since 2026-12-06 the repo runs on **ANEW (v1.35 since 2026-12-07), lite mode** (`AGENTS.md`): spec → plan →
  build → independent review → verify; `scripts/check` (pytest in Docker, network off) is the one
  verification command. Shipped: B-1 (pinned SDKs, red tests fixed), spec 0001 (dashboard auth).
- The original project constitution moved from `CLAUDE.md` into `docs/domain.md`,
  `docs/architecture.md`, `docs/conventions.md`.

### Channels (`channels` table, multi-channel since migration 0022)
| Slug | Name | Niche | Status in code | Live status |
|---|---|---|---|---|
| `mind_patterns` | Mind Patterns (`@mindpatternspsych`) | `psychology_behavior_daily` | created `paused` by `scripts/bootstrap_channels.py`; `--activate` after a verified run (spec 0007) | *unknown* |
| `delta_ledger` | Delta Ledger | `ai_tech_reality_check` (AI/tech "reality check", CEP-R structure) | `placeholder` until its own keys verify; channel setup in `docs/youtube-channel-setup-delta-ledger.md` | *unknown* |

Per channel: own OAuth credentials (plain text, backlog B-3), quota, category, TTS voice,
accent color, script length targets. A paused channel spends no capacity at any stage.
Live video counts, published videos, views: *unknown*. Last known signal (diagnosis guide,
`.claude/agents/youtube-kanal-teshis-rehberi.md`): long-form 0–1 views, Shorts slightly better,
no engagement — three weeks after 2026-08-05.

### Models & providers (zero-cost decision, 2026-09)
| Task | Provider (in code) | Cost |
|---|---|---|
| Text (idea, script, metadata, summaries) | **`TEXT_PROVIDER=anthropic` (spec 0002, ADR 0022):** Claude Haiku 5.5 direct, `$15/month` cap in `llm_spend_months`, Telegram at 70%. `legacy`: build.nvidia.com direct `nvidia/nemotron-3-super-120b-a12b` first, then the free-claude-code proxy chain (`TEXT_FALLBACK_MODELS`: deepseek-v4-flash via OpenRouter, gpt-oss-20b via NIM, qwen3-235b via OpenRouter) | ~$2–4/month (anthropic) · free (legacy, not allowed in production) |
| Vision (stock relevance, edit coherence) | `nvidia_vision_models` list + proxy `VISION_FALLBACK_MODELS`; free models are unreliable — see `shared/config.py` comments | free |
| Narration | NVIDIA Magpie TTS (`Magpie-Multilingual.EN-US.Jason`), ElevenLabs only as fallback | free |
| Images | Kie.ai `nano-banana-2` (key empty since spec 0009) | **paid** (credits) |
| Thumbnail focal images (spec 0023) | Gemini `gemini-3.1-flash-lite-image` (ADR 0024), Commons photos for real people | **paid**, US$10/month cap |
| Stock footage | Pixabay | free |
| Quality score | VidPulse (sibling deployment, same VPS) | VPS |
| Hosting | one VPS, Dokploy, 20 containers | **paid** |

### Pipeline additions since the July snapshot
`competitor_scout` (yt-dlp, zero quota) · Shorts cut + separate Shorts upload and metadata ·
metadata localizations · scheduled publish time column · stock-first visuals with relevance and
edit-coherence checks, scene re-sourcing · AI-visual ceiling 0.6 · self-heal, stranded sweep,
coherence-reject revival · one video in production per channel, 2/day and 2 waiting (spec 0011) · daily YouTube refresh-token check, renewed from the dashboard's `/youtube-connections` page (spec 0026; the setup script never overwrites a stored token) ·
Telegram ops alerts · dashboard diagnosis page. Latest migration: `0027` (`alembic/versions/`).
Cadence: a channel's next idea starts when its video reaches review or is dropped, or on the 10-minute
sweep (spec 0011; the 6 h idea cron is a backstop); production stages chain; analytics 21:00;
see `scheduler/main.py`.

### Still not built
`publisher` (unlisted → public at geo prime time) — the owner publishes by hand (BR-5).
`ai_model_scout`. Multi-language audio tracks.

### Open (backlog)
B-3 token encryption · B-4 dashboard→uploader import · B-5 ruff · B-6 integration step ·
B-7 import-boundary test · B-9 very long thumbnail text · B-10 pin guard tightening.

## Snapshot (2026-07-27/28) — history

**Both Phase 1 (Intelligence) and Phase 2 (Production Pipeline) are built end-to-end and deployed live.** A real YouTube channel exists and has taken its first real upload. This section was the "what exists right now" reference in July; the 2026-12-06 snapshot above supersedes it.

### The channel

**"Mind Patterns"**, handle `@mindpatternspsych`, channel ID `UC8XXdy9yjD9D41shuDTrhPQ`. Niche: `psychology_behavior_daily` / US (see "Pilot niche decided" below for how this was chosen). Branding (profile picture, banner, watermark) and channel description/tags are live, generated from `config/sub_niches.yaml`'s 10 long-tail buckets.

**Known real-world account limitations (not code bugs):**
- *(Superseded 2026-12-07 by spec 0007: each channel's consent screen is "In production"; see BR-5.)*
  OAuth consent screen is still in Google's "Testing" publishing status → refresh tokens expire in ~7 days. Explicitly deferred by the user ("publishing'i en sona bırak", reconfirmed 2026-08-04 - verification is enough hassle that the user would rather re-mint manually) — re-mint via `config/get_youtube_token.py` if `uploader`/`analytics_collector` start failing with `invalid_grant`.
- ~~The channel is not phone-verified~~ **Resolved 2026-08-04** — user completed YouTube's phone verification. `thumbnails.set` should now work; `uploader`'s custom thumbnail step no longer needs the fallback tolerance it was written for (still safe to leave the try/except in place - a good defensive default regardless).
- *(Superseded: uploads are `private` with a scheduled `publishAt` — BR-5, specs 0006 and 0007.)*
  **Publish-to-public is a deliberate manual step for the first 10 videos (user decision, 2026-08-04):** `uploader` always uploads `privacyStatus: unlisted` (per its own docstring - unaffected by phone verification, which only blocks the thumbnail call, not the privacy field). Rather than automating the unlisted→public flip, the channel owner reviews each `APPROVED`+uploaded video directly in YouTube Studio and flips it to public themselves. Revisit whether to automate this after the first 10.

### The pipeline (Phase 2), full state machine

`IDEA → SCRIPTED → ORIGINALITY_PASSED → ASSETS_READY → ASSEMBLED → (thumbnail_gen + quality_gate, parallel) → METADATA_READY-equivalent → PENDING_REVIEW → APPROVED/REJECTED → UPLOADED → PUBLISHED → ANALYZED`

| Stage | Service | What it does |
|---|---|---|
| Idea | `idea_gen` | One brief/day: sub-niche rotation (`config/sub_niches.yaml`), trusted-concept grounding (`config/psychology_sources.yaml`), reads recent trend/policy signals **and recent `performance_analyzer` lessons** (closes the feedback loop). |
| Script | `script_gen` | Full narration script from the brief; retention-focused hook + real-life-scenario-but-fictional examples. |
| Originality gate | `originality_gate` | Embeds the script (sentence-transformers, local), rejects if too similar (cosine) to the channel's last N passed scripts. Blocks in place (stays `SCRIPTED`) rather than silently advancing. |
| Assets | `asset_gen` | Scene breakdown, Kie.ai images, ElevenLabs TTS. |
| Assemble | `assembler` | ffmpeg zoompan assembly, on-screen hook text, CTA chroma-key overlay (`assets/cta.mp4`, 10s-18s window, not appended). |
| Thumbnail | `thumbnail_gen` | Kie.ai image + Pillow-burned 1-3 word bold text. |
| **Quality gate** | `quality_gate` | **Hard rule**: submits the real assembled video to VidPulse (sibling deployment), waits for a real Pulse Score (up to ~90 min), and only lets the video continue if `pulse_score >= 65.0`. Failing videos go straight to `REJECTED` — same as a human review rejection. |
| Metadata | `metadata_gen` | A/B title variants, description, tags, real ffprobe-derived chapter timestamps (LLM never invents timestamps). Only picks up videos that already cleared `quality_gate` and have a thumbnail. Sets state to `PENDING_REVIEW`. |
| **Human review** | dashboard `/review` | One-click approve/reject+reason. First 90 days, every video needs this. |
| Upload | `uploader` | Real resumable upload via YouTube Data API, `privacyStatus` always `"unlisted"` — nothing goes public automatically. Sets `youtube_video_id` + `uploaded_at`, commits before attempting the (best-effort) custom thumbnail so a thumbnail failure never desyncs the DB from reality. |
| Analytics | `analytics_collector` | Real YouTube Analytics API pulls at `uploaded_at + 48h` and `+7d`: views, CTR, average view duration/percentage, retention curve, traffic sources, subscriber gain. |
| Performance | `performance_analyzer` | One Claude call over the real `+7d` numbers classifies why a video under/overperformed (`hook`/`thumbnail`/`topic`/`retention_pacing`/`no_significant_issue`/`insufficient_data`), writes a `PerformanceLesson`, moves state to `ANALYZED`. |

**Not yet built:** `publisher` (the unlisted→public promotion step, geo-aware timing per CLAUDE.md §5.3) — the last unbuilt Phase 2 roadmap piece. Until it exists, a human flips a video to public manually in YouTube Studio.

**Real test performed (2026-07-27):** `6ee8eeac-3ff3-42ba-a555-afcdc5919078` ("Why Losing $20 Hurts More Than Finding $20 Feels Good") was uploaded for real — `youtube_video_id=BtYJfWOGzSY`, unlisted, live on the channel. This predates `quality_gate` (built same day) so it didn't go through that gate; every video assembled from here on will.

### VidPulse integration

[VidPulse](https://github.com/Galipce/VidPulse) is a **separate sibling repo/deployment** on the same VPS (`docker.galipbadem.com:8001`, plain `docker compose -p vidpulse`, not Dokploy-managed) — a real video-analysis tool (ffmpeg + faster-whisper ASR + PySceneDetect + one Claude vision call → a 0-100 Pulse Score + timestamped findings). Two integration points from this repo, both through `shared/vidpulse_client.py`:

1. **Automated gate** (`quality_gate`, above) — enforced, no video bypasses it.
2. **Manual/ad-hoc analysis** — dashboard `/vidpulse`: paste a YouTube link or upload a file, VidPulse analyzes it for real, and the result is translated into a Turkish summary (one Claude call, `prompts/vidpulse_dashboard/v1.md`) and shown on the page (with a link out to VidPulse's own full English report).

### Phase 1 (Intelligence) — unchanged in shape since M1, one addition

`trend_collector` / `platform_watcher` / `niche_analyzer` / `report_builder` still run as described in the M1 section below. **New:** `platform_watcher` now runs one real Claude call per newly-collected policy/blog entry, producing a Turkish summary + relevance rating (`high`/`medium`/`low`) — closes the "no AI summarization" gap noted in `docs/open-questions.md`.

### Dashboard

FastAPI + Jinja2, all pages now have a `viewport` meta tag and fluid (`minmax(min(Npx,100%),1fr)`) grid layouts — usable on a phone, not just desktop. Pages: `/` (Phase 1 charts/tables), `/videos` (pipeline videos + playable output), `/review` (human review gate), `/vidpulse` (manual VidPulse analysis, Turkish results). VidPulse's own `/` (upload) and report pages got the same responsive treatment in its own repo.

### Full service list (`docker-compose.yml`, this repo)

`postgres`, `redis`, `dashboard`, `worker` (legacy noop), `scheduler` (cron triggers, no work itself), `trend_collector`, `platform_watcher`, `niche_analyzer`, `report_builder`, `idea_gen`, `script_gen`, `originality_gate`, `asset_gen`, `assembler`, `thumbnail_gen`, `quality_gate`, `metadata_gen`, `uploader`, `analytics_collector`, `performance_analyzer` — 20 containers, all healthy as of the last deploy.

### Known operational gotchas (process, not code)

- **Dokploy wipes `.env` on every git-triggered redeploy**, resetting it to an internal 11-line default and dropping all 6 secrets (`YOUTUBE_CLIENT_ID/SECRET/REFRESH_TOKEN`, `ANTHROPIC_API_KEY`, `ELEVENLABS_API_KEY`, `KIE_API_KEY`). Always check `wc -l .env` after a deploy (18-19 lines = healthy, 11 = wiped) and restore before rebuilding.
- The local dev `.env` on the Windows machine used for this project has **local-only values** for `POSTGRES_HOST` (`localhost`) and `REDIS_URL` (`redis://localhost:6379/0`) that are wrong for the VPS's Docker network (must be `postgres`/`redis://redis:6379/0` there) — if `.env` is ever restored on the VPS from that local copy, fix those two lines immediately after (`sed -i 's|^POSTGRES_HOST=.*|POSTGRES_HOST=postgres|; s|^REDIS_URL=.*|REDIS_URL=redis://redis:6379/0|' .env`) before rebuilding/recreating.
- A full-stack `--force-recreate` can recreate the `postgres` **container** (not the volume — data is safe) if `.env`'s Postgres vars differ from what's currently running; if a genuine password mismatch happens, it can be fixed without data loss via `docker exec <postgres> psql -U ytsystem -d ytsystem -c "ALTER USER ytsystem WITH PASSWORD '<value now in .env>';"` (works passwordless from inside the container).
- Always pass the correct compose project name explicitly (`-p ytsystem-ytsystem-dzhghz` here, `-p vidpulse` for VidPulse) when running `docker compose` manually — omitting `-p` lets Compose default to the directory's basename (`code` for both repos on this VPS), which can create a **second, colliding stack** with fresh empty volumes instead of touching the real one.

## Pilot niche decided (M1)

**`psychology_behavior_daily` / US** (score 74.9, clears the CLAUDE.md §5.2 ≥70 pilot threshold in all 6 scored countries, 71.4-75.2). Daily psychology/human-behavior explainer format (cognitive biases, relationships, social dynamics), AI voiceover + AI-generated visuals, no on-camera talent. See ADR 0002-0004 for the full scoring history (started at 8 static evergreen topics, none cleared 70; redesigned to trend-reactive daily-format categories across 6 top-RPM English countries; broadened to 6 categories; psychology won decisively).

## M1 scaffold (Phase 1 Intelligence)

| Service | Cron cadence | Writes | Notes |
|---|---|---|---|
| `services/trend_collector` | daily 03:00 | `trend_snapshots` | Google Trends (`pytrends`) + YouTube `mostPopular`. pytrends is rate-limited from this VPS's IP (429s) — YouTube half works, Trends half falls back to a search-volume proxy (see `docs/open-questions.md` #4). |
| `services/platform_watcher` | 03:15/15:15 | `policy_updates` | YouTube Official Blog RSS + Creator Insider channel RSS + one real Claude call per new entry (Turkish summary + relevance). |
| `services/niche_analyzer` | daily 04:00 | `niche_scores` | CLAUDE.md §5.2 weighted scoring model, 6 categories × 6 countries. |
| `services/report_builder` | weekly Mon 05:00 | `data/bulletins/<ISO-week>.md` | Weekly bulletin per CLAUDE.md §5.4, now includes AI-summarized policy updates. |

`shared/youtube_client.py`: OAuth-based Data API v3 wrapper (quota-gated via `shared/quota.py`) **plus** a YouTube Analytics API surface (`get_video_analytics`, separate quota system, used by `analytics_collector`). `config/rpm-benchmarks.yaml` + `config/niches.yaml` ground the Phase 1 scoring model.

## M0 scaffold (bootstrap)

Base infra: `postgres` (state+metrics), `redis` (arq queue+cache), `dashboard` (FastAPI), `worker` (legacy noop), `scheduler` (arq cron-only, enqueues onto each service's own queue — see `docs/decisions/0002-phase1-service-topology.md`). Env vars loaded via `shared/config.py` (pydantic-settings) from `.env`. Postgres schema starts at `alembic/versions/0001_initial.py` (`videos` + `state_transitions`); latest migration is `0013` (see `alembic/versions/`) — always run `alembic upgrade head` after a deploy that adds one.

Shared layer (`shared/`): `config.py`, `db.py`, `models.py` (ORM — `Video`, `StateTransition`, `TrendSnapshot`, `PolicyUpdate`, `NicheScore`, `LlmSpendMonth`, `VideoAnalytics`, `PerformanceLesson`), `queue.py`, `quota.py`, `llm_client.py` (Claude adapter), `youtube_client.py`, `vidpulse_client.py`.

**Finding at session start (2026-07-24):** the repo was completely empty except `CLAUDE.md` — no compose file, no git repo, none of the infrastructure CLAUDE.md §3 described as already existing. M0 proceeded as a from-zero bootstrap rather than a migration. (See `docs/open-questions.md` #1 for the original discrepancy note.)

## See also

- `docs/open-questions.md` — anything still genuinely unresolved.
- `docs/decisions/` — one ADR per architectural decision, numbered in order (currently through `0020`; ANEW's own decisions in `docs/decisions/anew/`).
