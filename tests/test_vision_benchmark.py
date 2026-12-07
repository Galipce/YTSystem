"""Spec 0005 — the vision benchmark (AC-3, AC-4, AC-5, AC-8).

The CLI, yt-dlp, ffmpeg and the gateway are all fakes here; the live run is
AC-9's evidence.
"""

import json
from datetime import date
from pathlib import Path

import pytest

from scripts import vision_benchmark as bench
from shared import vision_benchmark as vb


def answers(matched_yes: int, mismatched_no: int, total_each: int = 10) -> list[dict]:
    out = [{"expected": True, "passes": i < matched_yes} for i in range(total_each)]
    out += [{"expected": False, "passes": not (i < mismatched_no)} for i in range(total_each)]
    return out


def test_the_bar():
    assert vb.verdict(answers(9, 8))["passed"] is True  # 17/20, 9 and 8
    assert vb.verdict(answers(8, 9))["passed"] is True  # 17/20, 8 and 9
    assert vb.verdict(answers(10, 7))["passed"] is False  # 17/20 but 7/10 on one side
    assert vb.verdict(answers(8, 8))["passed"] is False  # 16/20
    assert vb.verdict(answers(0, 10))["passed"] is False  # answers "fails" to everything
    assert vb.verdict(answers(10, 10)[:19])["passed"] is False  # fewer than 20 cases never pass
    totals = vb.verdict(answers(9, 8))
    assert (totals["correct"], totals["matched_yes"], totals["mismatched_no"]) == (17, 9, 8)


def test_result_file_keeps_every_case(tmp_path):
    cases = [
        {"video": f"v{i}", "narration_from": f"v{i}", "expected": True, "passes": True, "reason": "fits"}
        for i in range(10)
    ] + [
        {"video": f"v{i}", "narration_from": f"v{(i + 1) % 10}", "expected": False, "passes": False, "reason": "no"}
        for i in range(10)
    ]
    path = vb.write_result(tmp_path, "claude-haiku-5-5", cases, date(2026, 12, 7))
    data = json.loads(path.read_text(encoding="utf-8"))
    assert path.name == "vision-2026-12-07-claude-haiku-5-5.json"
    assert data["model"] == "claude-haiku-5-5" and data["date"] == "2026-12-07"
    assert data["passed"] is True and data["totals"]["correct"] == 20
    assert data["cases"] == cases

    assert vb.passed_for("claude-haiku-5-5", tmp_path) is True
    assert vb.passed_for("claude-sonnet-5-5", tmp_path) is False  # tied to the model id
    failing = [dict(c, passes=not c["passes"]) for c in cases]
    vb.write_result(tmp_path / "f", "claude-haiku-5-5", failing, date(2026, 12, 8))
    assert vb.passed_for("claude-haiku-5-5", tmp_path / "f") is False
    assert vb.passed_for("claude-haiku-5-5", tmp_path / "missing") is False


class FakeSource:
    """Stands in for yt-dlp + ffmpeg: videos with captions at fixed times."""

    def __init__(self, videos):
        self.videos = videos  # list of dicts: id, duration, captions(bool)
        self.downloads = []

    def list_videos(self, channel_url):
        return [{"id": v["id"], "duration": v["duration"]} for v in self.videos]

    def captions(self, video_id):
        v = next(v for v in self.videos if v["id"] == video_id)
        if not v["captions"]:
            return None
        return [(float(t), float(t) + 5, f"{video_id} words at {t}") for t in range(0, v["duration"], 5)]

    def frames(self, video_id, times, workdir: Path):
        self.downloads.append(video_id)
        paths = []
        for n, t in enumerate(times):
            p = workdir / f"{video_id}_{n}.jpg"
            p.write_bytes(b"jpg")
            paths.append(p)
        return paths


def make_videos(n, captions=True):
    return [{"id": f"v{i:02d}", "duration": 300, "captions": captions} for i in range(n)]


def test_cases_from_own_videos_without_data_api(tmp_path, monkeypatch):
    import shared.youtube_client as yt

    def tripwire(*args, **kwargs):
        raise AssertionError("the YouTube Data API was called")

    for name in dir(yt):
        obj = getattr(yt, name)
        if isinstance(obj, type):
            monkeypatch.setattr(yt, name, tripwire)

    videos = make_videos(10) + [{"id": "short", "duration": 40, "captions": True},
                                {"id": "silent", "duration": 300, "captions": False}]
    source = FakeSource(videos)
    cases = bench.build_cases(source, "https://www.youtube.com/@mindpatternspsych", tmp_path, sheet=lambda paths: b"sheet")
    assert len(cases) == 20
    own = [c for c in cases if c["expected"]]
    other = [c for c in cases if not c["expected"]]
    assert len(own) == 10 and len(other) == 10
    assert all(c["narration_from"] == c["video"] for c in own)
    assert all(c["narration_from"] != c["video"] for c in other)
    assert {c["video"] for c in cases} == {v["id"] for v in videos[:10]}  # no Short, no caption-less video
    for c in cases:
        assert c["image"] == b"sheet"
        assert len(c["narration_lines"]) == 6
        assert all(line.startswith(f"Frame {n + 1}: ") for n, line in enumerate(c["narration_lines"]))


def test_fewer_than_20_cases_scores_nothing(tmp_path, monkeypatch, capsys):
    asked = []

    async def ask(case):
        asked.append(case)
        return {"passes": True, "reason": "x"}

    source = FakeSource(make_videos(7))
    code = bench.run(source, "https://www.youtube.com/@mindpatternspsych", tmp_path / "work", tmp_path / "out",
                     ask=ask, sheet=lambda paths: b"sheet", model="claude-haiku-5-5", today=date(2026, 12, 7))
    assert code == 1
    assert asked == []
    assert "7 usable videos" in capsys.readouterr().out
    assert not (tmp_path / "out").exists() or list((tmp_path / "out").iterdir()) == []


def test_at_most_40_requests(tmp_path, capsys):
    asked = []

    async def always_unusable(case):
        asked.append(case)
        raise ValueError("no structured output")

    source = FakeSource(make_videos(10))
    code = bench.run(source, "https://www.youtube.com/@mindpatternspsych", tmp_path / "work", tmp_path / "out",
                     ask=always_unusable, sheet=lambda paths: b"sheet", model="claude-haiku-5-5",
                     today=date(2026, 12, 7))
    assert code == 1
    assert len(asked) <= 40
    assert not (tmp_path / "out").exists() or list((tmp_path / "out").iterdir()) == []

    asked.clear()

    async def honest(case):
        asked.append(case)
        return {"passes": case["expected"], "reason": "ok"}

    code = bench.run(source, "https://www.youtube.com/@mindpatternspsych", tmp_path / "work", tmp_path / "out",
                     ask=honest, sheet=lambda paths: b"sheet", model="claude-haiku-5-5", today=date(2026, 12, 7))
    assert code == 0 and len(asked) == 20
    assert vb.passed_for("claude-haiku-5-5", tmp_path / "out")


def test_a_video_that_fails_to_download_is_skipped(tmp_path, capsys):
    # Seen live 2026-12-07: a caption download timed out and ended the run.
    class Flaky(FakeSource):
        def captions(self, video_id):
            if video_id == "v00":
                raise RuntimeError("The read operation timed out")
            return super().captions(video_id)

    source = Flaky(make_videos(11))
    cases = bench.build_cases(source, "https://www.youtube.com/@mindpatternspsych", tmp_path, sheet=lambda p: b"s")
    assert len(cases) == 20
    assert "v00" not in {c["video"] for c in cases}
    assert "skipping v00" in capsys.readouterr().out


def test_the_newest_result_decides(tmp_path):
    # Review round 1, M-1: an older pass never outvotes a later failure.
    good = [{"video": "a", "narration_from": "a", "expected": e, "passes": e, "reason": ""}
            for e in [True] * 10 + [False] * 10]
    bad = [dict(c, passes=not c["passes"]) for c in good]
    vb.write_result(tmp_path, "claude-haiku-5-5", good, date(2026, 12, 7))
    assert vb.passed_for("claude-haiku-5-5", tmp_path) is True
    vb.write_result(tmp_path, "claude-haiku-5-5", bad, date(2026, 12, 8))
    assert vb.passed_for("claude-haiku-5-5", tmp_path) is False
    vb.write_result(tmp_path, "claude-haiku-5-5", good, date(2026, 12, 9))
    assert vb.passed_for("claude-haiku-5-5", tmp_path) is True


def test_bad_or_hand_edited_files_never_switch_the_gate_on(tmp_path):
    # Review round 1, L-1 and L-3.
    (tmp_path / "vision-2026-12-10-a.json").write_text("[]", encoding="utf-8")
    (tmp_path / "vision-2026-12-10-b.json").write_text(
        json.dumps({"model": "claude-haiku-5-5", "date": "2026-12-10", "passed": True, "cases": [{"x": 1}]}),
        encoding="utf-8")
    (tmp_path / "vision-2026-12-10-c.json").write_text("{not json", encoding="utf-8")
    assert vb.passed_for("claude-haiku-5-5", tmp_path) is False  # no crash

    failing = [{"expected": e, "passes": not e} for e in [True] * 10 + [False] * 10]
    (tmp_path / "vision-2026-12-11-d.json").write_text(
        json.dumps({"model": "claude-haiku-5-5", "date": "2026-12-11", "passed": True, "cases": failing}),
        encoding="utf-8")
    assert vb.passed_for("claude-haiku-5-5", tmp_path) is False  # "passed": true by hand does not count


def test_the_request_cap_and_a_refusal_stop_the_run(tmp_path, capsys):
    # Review round 1, M-2: the cap must actually be reached and hold.
    asked = []

    async def second_try_only(case):
        asked.append(case)
        if sum(1 for a in asked if a is case) == 1:
            raise ValueError("no structured output")
        return {"passes": case["expected"], "reason": "ok"}

    source = FakeSource(make_videos(10))
    code = bench.run(source, "https://www.youtube.com/@mindpatternspsych", tmp_path / "work", tmp_path / "out",
                     ask=second_try_only, sheet=lambda p: b"s", model="claude-haiku-5-5",
                     today=date(2026, 12, 7), max_requests=bench.MAX_REQUESTS)
    assert code == 0 and len(asked) == 40  # 20 cases x 2 attempts, exactly at the cap

    asked.clear()
    code = bench.run(source, "https://www.youtube.com/@mindpatternspsych", tmp_path / "work", tmp_path / "out2",
                     ask=second_try_only, sheet=lambda p: b"s", model="claude-haiku-5-5",
                     today=date(2026, 12, 7), max_requests=15)
    assert code == 1 and len(asked) == 15
    assert "15-request cap" in capsys.readouterr().out
    assert not (tmp_path / "out2").exists()

    from shared.llm_client import ClaudeCodeRefused

    refused = []

    async def refuse(case):
        refused.append(case)
        raise ClaudeCodeRefused("allowance", "Claude daily allowance of 100 requests reached")

    code = bench.run(source, "https://www.youtube.com/@mindpatternspsych", tmp_path / "work", tmp_path / "out3",
                     ask=refuse, sheet=lambda p: b"s", model="claude-haiku-5-5", today=date(2026, 12, 7))
    assert code == 1 and len(refused) == 1
    assert "refused (allowance)" in capsys.readouterr().out
    assert not (tmp_path / "out3").exists()


def test_a_broken_or_undated_newer_file_keeps_the_gate_off(tmp_path):
    # Review round 2, L-1: never fall back to an older pass.
    good = [{"video": "a", "narration_from": "a", "expected": e, "passes": e, "reason": ""}
            for e in [True] * 10 + [False] * 10]
    vb.write_result(tmp_path, "claude-haiku-5-5", good, date(2026, 12, 7))
    assert vb.passed_for("claude-haiku-5-5", tmp_path) is True

    trimmed = tmp_path / "vision-2026-12-08-claude-haiku-5-5.json"
    trimmed.write_text(json.dumps({"model": "claude-haiku-5-5", "date": "2026-12-08", "passed": False}),
                       encoding="utf-8")
    assert vb.passed_for("claude-haiku-5-5", tmp_path) is False
    trimmed.unlink()

    odd = tmp_path / "vision-odd-claude-haiku-5-5.json"
    odd.write_text(json.dumps({"model": "claude-haiku-5-5", "date": "2026-12-7", "passed": True, "cases": good}),
                   encoding="utf-8")
    assert vb.passed_for("claude-haiku-5-5", tmp_path) is False
    odd.unlink()
    assert vb.passed_for("claude-haiku-5-5", tmp_path) is True
    # another model's broken file does not concern this one
    (tmp_path / "vision-2026-12-09-claude-sonnet-5-5.json").write_text("{", encoding="utf-8")
    assert vb.passed_for("claude-haiku-5-5", tmp_path) is True
