"""Vision benchmark for quality_gate's edit-coherence check (spec 0005).

Builds 20 cases from the owner's own published videos - 10 where a video's
frames meet their own narration (should pass), 10 where they meet the next
video's narration (should fail) - and asks Claude Haiku through claude_text
exactly what the real check asks: one contact sheet of 6 frames, the caption
line spoken at each frame, quality_gate's own prompt and schema. Uses yt-dlp
(no YouTube Data API quota), at most 40 requests, and writes the result file
only when all 20 cases were scored.

Run on the server (tools profile, never started by `up`):
  docker compose --profile tools run --rm vision_bench \\
      python -m scripts.vision_benchmark --channel https://www.youtube.com/@mindpatternspsych
Then copy the result file into config/benchmarks/ and commit it.
"""

import argparse
import asyncio
import json
import subprocess
import sys
from collections.abc import Awaitable, Callable
from datetime import date
from pathlib import Path

from shared import vision_benchmark

FRAMES = 6
VIDEOS = 10
MIN_DURATION_S = 120  # Shorts are not what the check judges
MAX_REQUESTS = 40
ATTEMPTS_PER_CASE = 2


def pick_times(duration: float) -> list[float]:
    """6 evenly spaced moments, away from the intro and the end card."""
    return [round(duration * (k + 1) / (FRAMES + 1), 2) for k in range(FRAMES)]


def line_at(captions: list[tuple[float, float, str]], t: float) -> str:
    """The caption cue spoken at t, else the nearest one."""
    for start, end, text in captions:
        if start <= t < end:
            return text
    return min(captions, key=lambda c: min(abs(c[0] - t), abs(c[1] - t)))[2]


def _lines(captions, times) -> list[str]:
    # The exact line shape quality_gate sends: Frame N: "<narration>"
    return [f'Frame {n + 1}: "{line_at(captions, t)}"' for n, t in enumerate(times)]


def build_cases(source, channel_url: str, workdir: Path, sheet: Callable[[list[Path]], bytes]) -> list[dict]:
    workdir.mkdir(parents=True, exist_ok=True)
    usable = []
    for video in source.list_videos(channel_url):
        if len(usable) == VIDEOS:
            break
        if (video.get("duration") or 0) < MIN_DURATION_S:
            continue
        # A page that times out or refuses is skipped, not fatal: there are
        # more videos than the benchmark needs (seen live 2026-12-07: a
        # caption download timed out and ended the first run).
        try:
            captions = source.captions(video["id"])
            if not captions:
                continue
            times = pick_times(video["duration"])
            frames = source.frames(video["id"], times, workdir)
        except Exception as exc:
            print(f"skipping {video['id']}: {exc}")
            continue
        usable.append({"id": video["id"], "times": times, "captions": captions, "sheet": sheet(frames)})

    cases = []
    for u in usable:
        cases.append({"video": u["id"], "narration_from": u["id"], "expected": True,
                      "image": u["sheet"], "narration_lines": _lines(u["captions"], u["times"])})
    if len(usable) > 1:
        for k, u in enumerate(usable):
            other = usable[(k + 1) % len(usable)]
            cases.append({"video": u["id"], "narration_from": other["id"], "expected": False,
                          "image": u["sheet"], "narration_lines": _lines(other["captions"], u["times"])})
    return cases


def run(source, channel_url: str, workdir: Path, out_dir: Path, *, ask: Callable[[dict], Awaitable[dict]],
        sheet: Callable[[list[Path]], bytes], model: str, today: date, max_requests: int = MAX_REQUESTS) -> int:
    cases = build_cases(source, channel_url, workdir, sheet)
    usable = sum(1 for c in cases if c["expected"])
    if len(cases) < vision_benchmark.CASES:
        print(f"only {usable} usable videos found on {channel_url} (need {VIDEOS}) - no result written")
        return 1

    async def score() -> list[dict] | None:
        requests = 0
        answered = []
        for case in cases:
            for _ in range(ATTEMPTS_PER_CASE):
                if requests >= max_requests:
                    print(f"stopped at the {max_requests}-request cap - no result written")
                    return None
                requests += 1
                try:
                    answer = await ask(case)
                except Exception as exc:
                    if getattr(exc, "kind", None):  # a subscription refusal: no retry helps
                        print(f"claude_text refused ({exc.kind}): {exc} - no result written")
                        return None
                    print(f"unusable answer for {case['video']} vs {case['narration_from']}: {exc}")
                    continue
                answered.append({
                    "video": case["video"], "narration_from": case["narration_from"],
                    "expected": case["expected"], "passes": answer.get("passes") is True,
                    "reason": str(answer.get("reason", "")),
                })
                break
            else:
                print(f"no usable answer for {case['video']} vs {case['narration_from']} - no result written")
                return None
        print(f"{requests} requests used")
        return answered

    answered = asyncio.run(score())
    if answered is None:
        return 1
    path = vision_benchmark.write_result(out_dir, model, answered, today)
    t = vision_benchmark.verdict(answered)
    print(
        f"{model}: {t['correct']}/{t['total']} correct, matching {t['matched_yes']}/{t['matched_total']} passes, "
        f"mismatched {t['mismatched_no']}/{t['mismatched_total']} fails -> {'PASSED' if t['passed'] else 'FAILED'}"
    )
    print(f"result: {path}")
    return 0 if t["passed"] else 2


class YtDlpSource:
    """Lists, captions and frames from public pages - no Data API quota."""

    def __init__(self, workdir: Path):
        self.workdir = workdir

    def list_videos(self, channel_url: str) -> list[dict]:
        import yt_dlp

        with yt_dlp.YoutubeDL({"quiet": True, "extract_flat": True, "skip_download": True}) as ydl:
            info = ydl.extract_info(channel_url.rstrip("/") + "/videos", download=False)
        return [{"id": e["id"], "duration": e.get("duration") or 0} for e in info.get("entries") or []]

    def captions(self, video_id: str) -> list[tuple[float, float, str]] | None:
        import yt_dlp

        target = self.workdir / video_id
        opts = {"quiet": True, "skip_download": True, "writeautomaticsub": True, "writesubtitles": True,
                "subtitleslangs": ["en"], "subtitlesformat": "json3", "outtmpl": str(target)}
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([f"https://www.youtube.com/watch?v={video_id}"])
        found = sorted(self.workdir.glob(f"{video_id}*.json3"))
        if not found:
            return None
        cues = []
        for event in json.loads(found[0].read_text(encoding="utf-8")).get("events", []):
            text = "".join(seg.get("utf8", "") for seg in event.get("segs") or []).strip()
            if text:
                start = event.get("tStartMs", 0) / 1000
                cues.append((start, start + event.get("dDurationMs", 0) / 1000, " ".join(text.split())))
        return cues or None

    def frames(self, video_id: str, times: list[float], workdir: Path) -> list[Path]:
        import yt_dlp

        video = workdir / f"{video_id}.mp4"
        if not video.exists():
            # Video-only <= 360p: without a JS runtime yt-dlp offers no combined
            # formats, and the frames need no audio (plan 0005, R-2).
            with yt_dlp.YoutubeDL({"quiet": True, "format": "bv[height<=360][ext=mp4]",
                                   "outtmpl": str(video)}) as ydl:
                ydl.download([f"https://www.youtube.com/watch?v={video_id}"])
        paths = []
        for n, t in enumerate(times):
            frame = workdir / f"{video_id}_{n}.jpg"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", str(t), "-i", str(video),
                            "-frames:v", "1", str(frame)], check=True)
            paths.append(frame)
        return paths


def main(argv: list[str] | None = None) -> int:
    from services.quality_gate.generator import COHERENCE_SCHEMA, _coherence_system_prompt, _contact_sheet
    from shared.config import settings
    from shared.llm_client import LLMClient

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--channel", required=True, help="e.g. https://www.youtube.com/@mindpatternspsych")
    parser.add_argument("--slug", default="mind_patterns", help="channel slug for quality_gate's prompt")
    parser.add_argument("--work", type=Path, default=Path("/tmp/vision_bench"))
    parser.add_argument("--out", type=Path, default=Path("data/benchmarks"))
    args = parser.parse_args(argv)

    # The benchmark always measures the subscription path it would switch on.
    settings.vision_provider = "claude_code"
    llm = LLMClient()
    system = _coherence_system_prompt(args.slug)

    async def ask(case: dict) -> dict:
        return await llm.generate_json_vision(
            prompt="## Frames and their narration\n\n" + "\n".join(case["narration_lines"]),
            images=[(case["image"], "image/jpeg")],
            schema=COHERENCE_SCHEMA,
            system=system,
            max_tokens=1024,
        )

    return run(YtDlpSource(args.work), args.channel, args.work, args.out, ask=ask, sheet=_contact_sheet,
               model=settings.claude_text_model, today=date.today())


if __name__ == "__main__":
    sys.exit(main())
