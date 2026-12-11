"""Spec 0021, Requirement 6 - reads the YouTube Studio "Content" export the owner uploads each
week: the only source of per-video thumbnail impressions and click-through (the Analytics API
rejects `impressions`, see dashboard/app/diagnosis.py).

The zip holds `Tablo verileri.csv` / `Table data.csv` (one row per video, plus a `Total` row),
`Grafik verileri.csv` / `Chart data.csv` and `Toplamlar.csv` / `Totals.csv`. Studio's file names
follow the account language; the column headers seen so far are English either way. The date
range comes from the zip's own name (`İçerik 2026-07-26_2026-12-09 Mind Patterns.zip`), or, if
the file was renamed, from the first and last `Date` of the totals file.

Pure: bytes in, a parsed export or a named refusal out - nothing is stored here.
"""

import csv
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime

MAX_BYTES = 5 * 1024 * 1024
MAX_UNZIPPED_BYTES = 20 * 1024 * 1024  # per file inside the zip (review r1, L-2: a small zip can inflate to GBs)

TABLE_FILES = ("Tablo verileri.csv", "Table data.csv")
TOTALS_FILES = ("Toplamlar.csv", "Totals.csv")

COL_ID = "Content"
COL_TITLE = "Video title"
COL_PUBLISHED = "Video publish time"
COL_DURATION = "Duration"
COL_VIEWS = "Views"
COL_VIEWED_PCT = "Average percentage viewed (%)"
COL_IMPRESSIONS = "Thumbnail impressions"
COL_CTR = "Thumbnail click-through rate (%)"
REQUIRED = (COL_ID, COL_PUBLISHED, COL_DURATION, COL_VIEWS, COL_VIEWED_PCT, COL_IMPRESSIONS, COL_CTR)

_NAME_RE = re.compile(r"(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})\s*(.*?)\s*(?:\(\d+\))?\s*\.zip$", re.IGNORECASE)
_PUBLISHED_FORMATS = ("%b %d, %Y", "%d %b %Y", "%Y-%m-%d")


class StudioExportError(ValueError):
    """The upload is refused; the message is the reason shown to the owner."""


@dataclass(frozen=True)
class StudioRow:
    youtube_video_id: str
    title: str
    published_on: date | None
    duration_s: int | None
    views: int | None
    impressions: int | None
    ctr: float | None
    viewed_pct: float | None


@dataclass
class StudioExport:
    range_start: date
    range_end: date
    channel_name: str | None  # from the file name; None when it was renamed
    rows: list[StudioRow] = field(default_factory=list)


def _int(value: str) -> int | None:
    value = (value or "").strip().replace(",", "")
    if not value:
        return None
    try:
        return int(float(value))
    except ValueError:
        return None


def _float(value: str) -> float | None:
    value = (value or "").strip().replace(",", "")
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _published(value: str) -> date | None:
    value = (value or "").strip()
    for fmt in _PUBLISHED_FORMATS:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def _member(zf: zipfile.ZipFile, names: tuple[str, ...]) -> str | None:
    by_base = {n.rsplit("/", 1)[-1]: n for n in zf.namelist()}
    return next((by_base[n] for n in names if n in by_base), None)


def _read_csv(zf: zipfile.ZipFile, member: str) -> list[dict]:
    if zf.getinfo(member).file_size > MAX_UNZIPPED_BYTES:
        raise StudioExportError(
            f"{member} unpacks to more than {MAX_UNZIPPED_BYTES // (1024 * 1024)} MB - not a Studio Content export"
        )
    text = zf.read(member).decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text)))


def parse(file_name: str, data: bytes) -> StudioExport:
    if not data:
        raise StudioExportError("the file is empty")
    if len(data) > MAX_BYTES:
        raise StudioExportError(f"the file is larger than {MAX_BYTES // (1024 * 1024)} MB - not a Studio Content export")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise StudioExportError("not a zip file - upload the zip Studio downloads, unchanged") from None

    with zf:
        table = _member(zf, TABLE_FILES)
        if table is None:
            raise StudioExportError(f"no {' / '.join(TABLE_FILES)} inside - export Analytics > Content as a zip")
        try:
            rows = _read_csv(zf, table)
        except (UnicodeDecodeError, csv.Error) as exc:
            raise StudioExportError(f"{table} cannot be read: {exc}") from None
        if not rows:
            raise StudioExportError(f"{table} holds no rows")
        missing = [c for c in REQUIRED if c not in rows[0]]
        if missing:
            raise StudioExportError(f"{table} lacks the column(s): {', '.join(missing)}")

        match = _NAME_RE.search(file_name or "")
        channel_name = None
        if match:
            range_start = date.fromisoformat(match.group(1))
            range_end = date.fromisoformat(match.group(2))
            channel_name = match.group(3) or None
        else:
            totals = _member(zf, TOTALS_FILES)
            dates = []
            if totals is not None:
                for row in _read_csv(zf, totals):
                    try:
                        dates.append(date.fromisoformat((row.get("Date") or "").strip()))
                    except ValueError:
                        continue
            if not dates:
                raise StudioExportError(
                    "the date range is unknown - keep Studio's file name (…YYYY-MM-DD_YYYY-MM-DD <channel>.zip)"
                )
            range_start, range_end = min(dates), max(dates)
        if range_end < range_start:
            raise StudioExportError("the date range ends before it starts")

    parsed = []
    for row in rows:
        video_id = (row.get(COL_ID) or "").strip()
        if not video_id or video_id.lower() == "total":
            continue
        parsed.append(
            StudioRow(
                youtube_video_id=video_id,
                title=(row.get(COL_TITLE) or "").strip(),
                published_on=_published(row.get(COL_PUBLISHED)),
                duration_s=_int(row.get(COL_DURATION)),
                views=_int(row.get(COL_VIEWS)),
                impressions=_int(row.get(COL_IMPRESSIONS)),
                ctr=_float(row.get(COL_CTR)),
                viewed_pct=_float(row.get(COL_VIEWED_PCT)),
            )
        )
    if not parsed:
        raise StudioExportError(f"{table} holds no video rows")
    return StudioExport(range_start=range_start, range_end=range_end, channel_name=channel_name, rows=parsed)
