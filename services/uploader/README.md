# uploader

Picks the oldest `APPROVED` video (human-approved via the dashboard's
`/review` gate) and uploads it to YouTube for real:

- Real resumable upload (`shared/youtube_client.py`'s `upload_video`) of
  the assembled `video.mp4`.
- Title = the first of `metadata_gen`'s two A/B title variants (YouTube's
  Test & Compare experiment itself is a Studio-side feature set up
  manually after upload, not something `videos.insert` can configure).
- Description = `metadata_description` + the real chapter timestamps
  formatted into YouTube's auto-chapter convention (ascending timestamps
  starting at 0:00, one per line — YouTube detects chapters from this
  text, there's no separate API field for it).
- Tags = `metadata_tags`. Category = Education (27).
- `status.containsSyntheticMedia` is always `true` on both uploads (BR-6:
  every video has a synthetic voice; spec 0006). The video's
  `contains_synthetic_media` column is only metadata_gen's record.
- Custom thumbnail (`thumbnail_gen`'s output) applied via
  `thumbnails/set`.
- **Privacy defaults to `unlisted`** — per explicit user direction, this
  pipeline never makes anything public automatically. Flipping a video
  to public is a manual decision in YouTube Studio.

Writes `youtube_video_id` and moves state to `UPLOADED`.

Publish times (spec 0015, BR-23): a channel with `config/channels/<slug>/calendar.yaml` (Mind
Patterns: Mon/Wed/Fri 19:00 New York time; Delta Ledger: Tue/Thu 19:00, spec 0017) gives its long-form the next calendar slot and its Short
the day after that long-form; a Short whose long-form is not on YouTube yet is stopped before any
YouTube call (`ShortWithoutLongForm`, a history line and a Telegram alert, the video otherwise
untouched). Any other channel keeps one long-form and one Short a day at its hour. Every Short
uploaded sets `videos.related_video = 'pending'` for the scheduler's "Related video" reminder.
Spec 0016: every slot, on both paths, is at least `PUBLISH_LEAD_MINUTES` (default 60) after the
moment it is picked; a closer slot is skipped for the next one.
Spec 0017 (BR-24): metadata validated under Delta Ledger's actor rules (`"topic": "0017"`) is
checked again before sending - each long-form title names the main actor within its first 4
words, no title says "quietly", every description ends with the script's "Sources:" block - and a
break never uploads. The 15-title window is not re-checked (newer videos enter it after review).

`videos.insert` costs 1,600 quota units (of the 10,000/day budget) — by
far the single biggest line item, tracked through `shared/quota.py` like
every other YouTube API call.

Runs as its own arq worker on the `uploader` queue; `scheduler` enqueues
`upload_video` after the human review gate would realistically have had
time to review something.

Spec 0024: both uploads send `defaultAudioLanguage: en`; a sub-niche playlist created by an
approved channel-change list is read from `sub_niche_playlists` first, then the yaml's
`playlist_id`. Shorts go into "all episodes" only. Titles of a video with a search term are
checked again against the term rules before sending.

Run locally: `docker compose up uploader`
