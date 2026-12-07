"""The vision benchmark's bar and its kept results (spec 0005).

Haiku may run quality_gate's edit-coherence check only for a model that
passed a benchmark built from the owner's own published videos: 20 cases,
10 frames-with-their-own-narration (should pass) and 10 frames-with-another-
video's-narration (should fail). Results are kept in config/benchmarks/;
quality_gate's image copies that folder explicitly (plan 0005, A-1) - most
images do not carry config/ at all.

The bar (spec 0005, requirement 4): at least 85% correct overall AND at
least 80% "passes" on the matching cases AND at least 80% "fails" on the
mismatched ones - a judge that rejects everything, or accepts everything,
cannot pass by riding one side.
"""

import json
import logging
import re
from datetime import date
from pathlib import Path

logger = logging.getLogger(__name__)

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


def _read(path: Path) -> dict | None:
    """A kept result, or None for a file that is not one (never raises)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        cases = data["cases"]
        if not isinstance(data, dict) or not isinstance(cases, list):
            raise ValueError("not a result object")
        if not all(isinstance(c, dict) and isinstance(c.get("expected"), bool) for c in cases):
            raise ValueError("malformed cases")
        return data
    except Exception as exc:  # a bad file must not stall quality_gate (review round 1, L-1)
        logger.warning("vision_benchmark: ignoring %s: %s", path.name, exc)
        return None


def passed_for(model: str, folder: Path = BENCH_DIR) -> bool:
    """True when the NEWEST kept result for exactly this model passed.

    The newest result decides (review round 1, M-1): an older pass never
    outvotes a later failure. Re-runs themselves are governed by backlog
    B-14 and stay visible in git history. The bar is re-checked from the
    cases, so a hand-edited "passed": true does not count.

    Fails closed (review round 2, L-1): a file named for this model that
    cannot be read, or any result for it without a valid ISO date, keeps
    the gate off - a broken newest file must never hand the decision back
    to an older pass."""
    if not folder.is_dir():
        return False
    results = []
    for path in folder.glob("vision-*.json"):
        data = _read(path)
        if data is None:
            if path.name.endswith(f"-{_slug(model)}.json"):
                return False
            continue
        if data.get("model") != model:
            continue
        try:
            day = date.fromisoformat(data["date"])
        except (KeyError, TypeError, ValueError):
            logger.warning("vision_benchmark: %s has no valid date - gate stays off", path.name)
            return False
        results.append((day, path.name, data))
    if not results:
        return False
    newest = max(results, key=lambda r: (r[0], r[1]))[2]
    return newest.get("passed") is True and verdict(newest["cases"])["passed"]
