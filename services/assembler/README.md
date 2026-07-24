# assembler

Picks the oldest `ASSETS_READY` video and renders real mp4s from its
`assets_manifest` (written by `asset_gen`) using ffmpeg:

- Each scene's still image gets a Ken-Burns-style pan/zoom (`zoompan`
  filter) for the duration of its narration audio, output as
  `clip_N.mp4` (1920x1080).
- All scene clips are concatenated (ffmpeg concat demuxer) into
  `video.mp4` — the long-form primary product.
- The Shorts image/audio pair gets the same pan/zoom treatment rendered
  directly as `shorts.mp4` (1080x1920, vertical).

Writes `video_path`/`shorts_video_path` (relative to `data/media/`) and
moves state to `ASSEMBLED`. The dashboard serves these files under
`/media/` for human review.

No motion-video generation model is used (per `config/models.yaml`'s
empty `video_generation` — still-image + pan/zoom is the chosen visual
style for `psychology_behavior_daily`).

Runs as its own arq worker on the `assembler` queue; `scheduler` enqueues
`assemble_video` after `asset_gen`.

Run locally: `docker compose up assembler`
