"""Licensed photos of real people from Wikimedia Commons (spec 0023, requirement 5; plan R-4).

A real person appears on a thumbnail only in a photo whose licence allows the use: public domain,
CC0, CC BY or CC BY-SA. Non-commercial (NC), no-derivatives (ND), GFDL-only and "fair use" files
are refused, and so is any file that carries a use restriction (e.g. personality rights) -
guardrails outrank coverage. The licence, author and source page are kept with the video and
the credit line goes into the uploaded description (shared/youtube_metadata.py).

No person found = None: the variant then does not show the person (the name in type, a number
or a chart instead). A generated likeness is never the fallback.

API: https://commons.wikimedia.org/w/api.php (action=query, generator=search in the File
namespace, prop=imageinfo with extmetadata), checked 2026-12-14. Wikimedia asks automated
clients for a descriptive User-Agent; a generic one is sent (no personal details).
"""

import html
import logging
import re
from dataclasses import asdict, dataclass

import httpx

logger = logging.getLogger(__name__)

API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "thumbnail-photo-lookup/1.0 (automated; python-httpx)"
TIMEOUT_S = 30.0
SEARCH_LIMIT = 15
IMAGE_WIDTH = 1600
PHOTO_MIMES = {"image/jpeg", "image/png", "image/webp"}

_TAG = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class CommonsPhoto:
    title: str  # "File:..."
    image_url: str  # a scaled rendition (IMAGE_WIDTH wide)
    page_url: str  # the file's Commons page - the source recorded with the video
    author: str
    licence: str  # short name as Commons states it, e.g. "CC BY-SA 4.0"
    licence_url: str

    @property
    def credit(self) -> str:
        """The credit line for the uploaded description."""
        return f"Thumbnail photo: {self.author} / Wikimedia Commons, {self.licence} - {self.page_url}"

    def record(self) -> dict:
        return {**asdict(self), "credit": self.credit}


def _text(value) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", str(value or ""))).split())


def _meta(ext: dict, key: str) -> str:
    return _text((ext.get(key) or {}).get("value"))


def licence_ok(code: str, short_name: str) -> bool:
    """PD, CC0, CC BY, CC BY-SA - nothing NC or ND, no GFDL-only, no fair use (plan R-4)."""
    c = (code or "").strip().lower()
    s = (short_name or "").strip().lower()
    joined = f"{c} {s}"
    if any(bad in joined for bad in ("-nc", " nc", "-nd", " nd", "fair use", "non-free", "gfdl")):
        return False
    if c.startswith("pd") or s.startswith("public domain") or c == "cc0" or s == "cc0":
        return True
    return bool(re.fullmatch(r"cc-by(-sa)?(-\d(\.\d)?)?([a-z-]*)?", c)) or bool(
        re.fullmatch(r"cc by(-sa)? \d(\.\d)?.*", s)
    )


def _mentions(name: str, *texts: str) -> bool:
    want = name.casefold()
    return any(want in t.casefold().replace("_", " ") for t in texts)


class CommonsClient:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=TIMEOUT_S, transport=self._transport,
                                 headers={"User-Agent": USER_AGENT}, follow_redirects=True)

    async def find_person_photo(self, name: str) -> CommonsPhoto | None:
        """The first freely licensed, unrestricted photo whose file name or description names
        `name`; None when there is none or Commons cannot be reached."""
        name = " ".join((name or "").split())
        if not name:
            return None
        params = {
            "action": "query", "format": "json", "formatversion": "2",
            "generator": "search", "gsrsearch": f'"{name}" filetype:bitmap', "gsrnamespace": "6",
            "gsrlimit": str(SEARCH_LIMIT),
            "prop": "imageinfo", "iiprop": "url|mime|extmetadata", "iiurlwidth": str(IMAGE_WIDTH),
        }
        try:
            async with self._client() as client:
                resp = await client.get(API, params=params)
                resp.raise_for_status()
                pages = (resp.json().get("query") or {}).get("pages") or []
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("commons: search for %r failed: %r", name, exc)
            return None
        for page in sorted(pages, key=lambda p: p.get("index", 0)):
            info = (page.get("imageinfo") or [{}])[0]
            ext = info.get("extmetadata") or {}
            if info.get("mime") not in PHOTO_MIMES:
                continue
            code, short = _meta(ext, "License"), _meta(ext, "LicenseShortName")
            if not licence_ok(code, short):
                continue
            if _meta(ext, "Restrictions"):
                continue
            title = page.get("title") or ""
            if not _mentions(name, title, _meta(ext, "ImageDescription"), _meta(ext, "ObjectName")):
                continue
            author = _meta(ext, "Artist") or _meta(ext, "Credit")
            image_url = info.get("thumburl") or info.get("url")
            page_url = info.get("descriptionurl") or ""
            if not (author and image_url and page_url):
                continue
            return CommonsPhoto(title, image_url, page_url, author[:120], short or code,
                                _meta(ext, "LicenseUrl"))
        return None

    async def fetch(self, photo: CommonsPhoto) -> bytes:
        async with self._client() as client:
            resp = await client.get(photo.image_url)
            resp.raise_for_status()
            return resp.content
