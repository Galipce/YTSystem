"""The vision benchmark's bar and its kept results (spec 0005).

Haiku may run quality_gate's edit-coherence check only for a model that
passed a benchmark built from the owner's own published videos: 20 cases,
10 frames-with-their-own-narration (should pass) and 10 frames-with-another-
video's-narration (should fail). Results are kept in config/benchmarks/,
which every service image carries, so quality_gate can read them.

The bar (spec 0005, requirement 4): at least 85% correct overall AND at
least 80% "passes" on the matching cases AND at least 80% "fails" on the
mismatched ones - a judge that rejects everything, or accepts everything,
cannot pass by riding one side.
"""

import json
import re
from datetime import date
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parents[1] / "config" / "benchmarks"
CASES = 20
OVERALL = 0.85
PER_SIDE = 0.80


def verdict(answers: list[dict]) -> dict:
    """answers: [{"expected": bool, "passes": bool | None}, ...]"""
    matched = [a for a in answers if a["expected"]]
    mismatched = [a for a in answers if not a["expected"]]
    correct = sum(1 for a in answers if a.get("passes") is a["expected"])
    matched_yes = sum(1 for a in matched if a.get("passes") is True)
    mismatched_no = sum(1 for a in mismatched if a.get("passes") is False)
    passed = (
        len(answers) >= CASES
        and correct >= OVERALL * len(answers)
        and bool(matched) and matched_yes >= PER_SIDE * len(matched)
        and bool(mismatched) and mismatched_no >= PER_SIDE * len(mismatched)
    )
    return {
        "correct": correct,
        "total": len(answers),
        "matched_yes": matched_yes,
        "matched_total": len(matched),
        "mismatched_no": mismatched_no,
        "mismatched_total": len(mismatched),
        "passed": passed,
    }


def _slug(model: str) -> str:
    return re.sub(r"[^a-z0-9.-]+", "-", model.lower()).strip("-")


def write_result(folder: Path, model: str, cases: list[dict], today: date) -> Path:
    """Keep every case's answer, the totals, the model id and the date."""
    totals = verdict(cases)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"vision-{today.isoformat()}-{_slug(model)}.json"
    path.write_text(
        json.dumps(
            {"model": model, "date": today.isoformat(), "passed": totals["passed"], "totals": totals, "cases": cases},
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return path


def passed_for(model: str, folder: Path = BENCH_DIR) -> bool:
    """True when a kept result for exactly this model passed the bar."""
    if not folder.is_dir():
        return False
    for path in sorted(folder.glob("vision-*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        cases = data.get("cases") or []
        # Re-check the bar from the cases themselves: a hand-edited "passed": true
        # does not switch the gate on.
        if data.get("model") == model and data.get("passed") is True and verdict(cases)["passed"]:
            return True
    return False
