"""A channel's episode structures (spec 0019, requirement 3).

config/channels/<slug>/structures.yaml lists how the channel's long-form scripts may open, develop
and close. Each new video gets one: never the structure the channel's previous video used, else the
least recently used, ties in file order - deterministic, so a test can name the next one.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
MIN_STRUCTURES = 4
MAX_ID = 40  # videos.script_structure


@dataclass(frozen=True)
class Structure:
    id: str
    name: str
    outline: str


def structures_path(slug: str, root: Path = ROOT) -> Path:
    return root / "config" / "channels" / slug / "structures.yaml"


def load_structures(slug: str, root: Path = ROOT) -> list[Structure]:
    """The channel's structures. A missing config/channels/ is an image built without it (known
    trap); a channel without the file, with fewer than MIN_STRUCTURES, or with a repeated id or
    outline is refused."""
    path = structures_path(slug, root)
    if not path.parent.parent.is_dir():
        raise RuntimeError(f"{path.parent.parent} is missing from this image - copy config/channels/ into it (spec 0019)")
    if not path.exists():
        raise FileNotFoundError(f"{path}: every channel needs its own structures (spec 0019)")
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out = []
    for item in doc.get("structures") or []:
        sid, name, outline = str(item["id"]).strip(), str(item["name"]).strip(), str(item["outline"]).strip()
        if not sid or len(sid) > MAX_ID or not outline:
            raise ValueError(f"{path}: structure {sid!r} needs an id of 1-{MAX_ID} characters and an outline")
        out.append(Structure(sid, name, outline))
    if len(out) < MIN_STRUCTURES:
        raise ValueError(f"{path}: at least {MIN_STRUCTURES} structures, found {len(out)}")
    if len({s.id for s in out}) != len(out) or len({s.outline for s in out}) != len(out):
        raise ValueError(f"{path}: two structures share an id or an outline")
    return out


def next_structure(available: Sequence[Structure], history: Sequence[str | None]) -> Structure:
    """The structure for the next video. `history` is the channel's earlier structure ids, newest
    first (None for a video made before spec 0019). Never history[0]; otherwise the one used least
    recently (never used counts as oldest), ties in file order."""
    previous = next((sid for sid in history if sid), None)
    candidates = [s for s in available if s.id != previous] or list(available)
    last_seen = {}
    for age, sid in enumerate(history):
        if sid and sid not in last_seen:
            last_seen[sid] = age
    # Larger age = used longer ago; never used = infinitely long ago.
    return max(candidates, key=lambda s: (last_seen.get(s.id, float("inf")), -available.index(s)))


def shared_structures(a: Sequence[Structure], b: Sequence[Structure]) -> list[str]:
    """Structure ids or outlines two channels share (requirement 6)."""
    ids = sorted({s.id for s in a} & {s.id for s in b})
    outlines = {s.outline for s in a} & {s.outline for s in b}
    return ids + [f"an identical outline ({s.id})" for s in a if s.outline in outlines and s.id not in ids]
