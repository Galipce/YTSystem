"""Regression guard for backlog B-1: every dependency carries a version specifier.

An unpinned `openai` moved a major version between deploys and turned a test red with no code
change; the same drift can change production behavior silently on the next Dokploy rebuild.
This guard checks that every requirement has a version specifier; docs/security.md asks for at
least `x.y.*`, and tightening the guard to that (with an exception for yt-dlp) is backlog B-10.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUIREMENT_FILES = sorted(
    [ROOT / "requirements-common.txt", ROOT / "requirements-dev.txt", ROOT / "dashboard" / "requirements.txt"]
    + list((ROOT / "services").glob("*/requirements.txt"))
)
SPECIFIER = re.compile(r"(==|>=|<=|~=|<|>)")


def _requirement_lines(path: Path) -> list[str]:
    lines = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if line:
            lines.append(line)
    return lines


def test_requirement_files_are_found():
    assert len(REQUIREMENT_FILES) > 3


def test_every_requirement_has_a_version_specifier():
    unpinned = [
        f"{path.relative_to(ROOT).as_posix()}: {line}"
        for path in REQUIREMENT_FILES
        for line in _requirement_lines(path)
        if not SPECIFIER.search(line)
    ]
    assert unpinned == []
