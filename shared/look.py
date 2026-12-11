"""A channel's look (spec 0019, requirement 1).

config/channels/<slug>/look.yaml sets the channel's thumbnail system and on-screen style, so two
channels never look like one template and a look changes with an edit, not a code change. Only
fonts from `fonts-dejavu-core` (already in the assembler and thumbnail_gen images) can be named.
"""

from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
FONT_DIR = "/usr/share/fonts/truetype/dejavu"
FONTS = {
    "dejavu-sans-bold": f"{FONT_DIR}/DejaVuSans-Bold.ttf",
    "dejavu-serif-bold": f"{FONT_DIR}/DejaVuSerif-Bold.ttf",
    "dejavu-sans-mono-bold": f"{FONT_DIR}/DejaVuSansMono-Bold.ttf",
}
LAYOUTS = ("bottom_left_box", "top_band")
HOOK_POSITIONS = {"lower": "h*0.72", "upper": "h*0.12"}


@dataclass(frozen=True)
class ThumbnailLook:
    box: str  # "#RRGGBB" behind the text
    text: str  # "#RRGGBB"
    font: str  # a key of FONTS
    layout: str  # one of LAYOUTS

    @property
    def font_path(self) -> str:
        return FONTS[self.font]


@dataclass(frozen=True)
class VideoLook:
    font: str
    text: str  # "#RRGGBB"
    box: str  # "#RRGGBB"
    box_opacity: float
    hook_position: str  # a key of HOOK_POSITIONS
    reminder_clip: str | None  # a file under assets/, chroma-keyed (the animated subscribe clip)
    reminder_card: str | None  # or a text card drawn over the video

    @property
    def font_path(self) -> str:
        return FONTS[self.font]


@dataclass(frozen=True)
class Look:
    thumbnail: ThumbnailLook
    video: VideoLook


# Today's look, kept as the default for a renderer call with no channel (and Mind Patterns' own).
DEFAULT_VIDEO_LOOK = VideoLook("dejavu-sans-bold", "#FFFFFF", "#000000", 0.55, "lower", "cta.mp4", None)


def look_path(slug: str, root: Path = ROOT) -> Path:
    return root / "config" / "channels" / slug / "look.yaml"


def _colour(value, where: str) -> str:
    text = str(value)
    if len(text) != 7 or not text.startswith("#") or any(c not in "0123456789abcdefABCDEF" for c in text[1:]):
        raise ValueError(f"{where}: {text!r} is not a #RRGGBB colour")
    return text.upper()


def _font(value, where: str) -> str:
    if value not in FONTS:
        raise ValueError(f"{where}: font {value!r} is not one of {sorted(FONTS)}")
    return value


def load_look(slug: str, root: Path = ROOT) -> Look:
    """The channel's look. A missing config/channels/ is an image built without it (known trap,
    spec 0013 fix round 1), and a channel without look.yaml has no look of its own - both raise."""
    path = look_path(slug, root)
    if not path.parent.parent.is_dir():
        raise RuntimeError(f"{path.parent.parent} is missing from this image - copy config/channels/ into it (spec 0019)")
    if not path.exists():
        raise FileNotFoundError(f"{path}: every channel needs its own look (spec 0019)")
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    t, v = doc["thumbnail"], doc["video"]
    if t["layout"] not in LAYOUTS:
        raise ValueError(f"{path}: thumbnail layout {t['layout']!r} is not one of {LAYOUTS}")
    if v["hook_position"] not in HOOK_POSITIONS:
        raise ValueError(f"{path}: hook_position {v['hook_position']!r} is not one of {sorted(HOOK_POSITIONS)}")
    reminder = v["reminder"]
    clip, card = reminder.get("clip"), reminder.get("card")
    if bool(clip) == bool(card):
        raise ValueError(f"{path}: reminder needs exactly one of clip or card")
    opacity = float(v["box_opacity"])
    if not 0 <= opacity <= 1:
        raise ValueError(f"{path}: box_opacity must be 0-1")
    return Look(
        ThumbnailLook(_colour(t["box"], path), _colour(t["text"], path), _font(t["font"], path), t["layout"]),
        VideoLook(_font(v["font"], path), _colour(v["text"], path), _colour(v["box"], path), opacity,
                  v["hook_position"], clip, (str(card).strip() or None) if card else None),
    )


def shared_look(a: Look, b: Look) -> list[tuple[str, str]]:
    """What two channels' looks share (requirement 6): (item, detail) per shared element."""
    out = []
    if a.thumbnail.box == b.thumbnail.box:
        out.append(("thumbnail system", f"same box colour {a.thumbnail.box}"))
    if a.thumbnail.layout == b.thumbnail.layout:
        out.append(("thumbnail system", f"same layout {a.thumbnail.layout}"))
    if (a.video.font, a.video.text) == (b.video.font, b.video.text):
        out.append(("on-screen style", f"same hook text font and colour ({a.video.font}, {a.video.text})"))
    if (a.video.reminder_clip or a.video.reminder_card) == (b.video.reminder_clip or b.video.reminder_card):
        out.append(("on-screen style", "same subscribe reminder"))
    return out


def compare_channels(a, b, root: Path = ROOT) -> list[tuple[str, str, str]]:
    """Spec 0019, requirement 6: for two channels (rows with `slug` and `tts_voice_id`), one
    (status, item, detail) line per element - narration voice, thumbnail system, on-screen style,
    episode structure, publishing hour. Anything shared is `attention`."""
    from shared.calendar import load_calendar
    from shared.structures import load_structures, shared_structures

    pair = f"{a.slug} / {b.slug}"
    out = []
    voice_a, voice_b = (a.tts_voice_id or "").strip(), (b.tts_voice_id or "").strip()
    if voice_a and voice_a == voice_b:
        out.append(("attention", "voice", f"{pair}: same narration voice {voice_a}"))
    else:
        out.append(("ok", "voice", f"{pair}: {voice_a or 'not set'} / {voice_b or 'not set'}"))
    shared = shared_look(load_look(a.slug, root), load_look(b.slug, root))
    for item in ("thumbnail system", "on-screen style"):
        details = [d for i, d in shared if i == item]
        out += ([("attention", item, f"{pair}: {d}") for d in details]
                or [("ok", item, f"{pair}: nothing shared")])
    common = shared_structures(load_structures(a.slug, root), load_structures(b.slug, root))
    out += ([("attention", "structure", f"{pair}: both use {c}") for c in common]
            or [("ok", "structure", f"{pair}: nothing shared")])
    cal_a, cal_b = load_calendar(a.slug, root), load_calendar(b.slug, root)
    hour_a = f"{cal_a.hour:02d}:00" if cal_a else "no calendar"
    hour_b = f"{cal_b.hour:02d}:00" if cal_b else "no calendar"
    if cal_a and cal_b and cal_a.hour == cal_b.hour:
        out.append(("attention", "publishing hour", f"{pair}: both publish at {hour_a} New York"))
    else:
        out.append(("ok", "publishing hour", f"{pair}: {hour_a} / {hour_b} New York"))
    return out
