"""Spec 0023, AC-4 — a real person appears only in a freely licensed Commons photo, with its
licence, author and source recorded and a credit line; no photo found = None. No network:
httpx.MockTransport answers like the Commons API."""

import httpx
import pytest

from shared.commons_client import USER_AGENT, CommonsClient, licence_ok


def page(index, title, licence="cc-by-sa-4.0", short="CC BY-SA 4.0", artist='<a href="//x">Jane Doe</a>',
         mime="image/jpeg", restrictions="", description="Portrait of Sam Altman in 2023"):
    return {
        "index": index,
        "title": title,
        "imageinfo": [{
            "mime": mime,
            "url": f"https://upload.wikimedia.org/{index}.jpg",
            "thumburl": f"https://upload.wikimedia.org/thumb/{index}.jpg",
            "descriptionurl": f"https://commons.wikimedia.org/wiki/{title.replace(' ', '_')}",
            "extmetadata": {
                "License": {"value": licence},
                "LicenseShortName": {"value": short},
                "LicenseUrl": {"value": "https://creativecommons.org/licenses/by-sa/4.0"},
                "Artist": {"value": artist},
                "Restrictions": {"value": restrictions},
                "ImageDescription": {"value": description},
            },
        }],
    }


def client_for(pages, seen=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(200, json={"query": {"pages": pages}})

    return CommonsClient(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize(
    "code,short,ok",
    [
        ("pd", "Public domain", True),
        ("cc0", "CC0", True),
        ("cc-by-2.0", "CC BY 2.0", True),
        ("cc-by-sa-4.0", "CC BY-SA 4.0", True),
        ("cc-by-sa-3.0-de", "CC BY-SA 3.0 de", True),
        ("cc-by-nc-2.0", "CC BY-NC 2.0", False),
        ("cc-by-nd-4.0", "CC BY-ND 4.0", False),
        ("cc-by-nc-sa-4.0", "CC BY-NC-SA 4.0", False),
        ("gfdl", "GFDL", False),
        ("", "Fair use", False),
        ("arr", "All rights reserved", False),
        ("", "", False),
    ],
)
def test_only_free_licences_are_accepted(code, short, ok):
    assert licence_ok(code, short) is ok


async def test_the_first_usable_photo_is_returned_with_its_credit():
    seen = []
    pages = [
        page(3, "File:Sam Altman 2023.jpg"),
        page(1, "File:Sam Altman NC.jpg", licence="cc-by-nc-2.0", short="CC BY-NC 2.0"),
        page(2, "File:Sam Altman restricted.jpg", restrictions="personality"),
    ]
    photo = await client_for(pages, seen).find_person_photo("Sam Altman")
    assert photo is not None
    assert photo.title == "File:Sam Altman 2023.jpg"
    assert photo.author == "Jane Doe" and photo.licence == "CC BY-SA 4.0"
    assert photo.page_url == "https://commons.wikimedia.org/wiki/File:Sam_Altman_2023.jpg"
    assert photo.credit == (
        "Thumbnail photo: Jane Doe / Wikimedia Commons, CC BY-SA 4.0 - "
        "https://commons.wikimedia.org/wiki/File:Sam_Altman_2023.jpg"
    )
    record = photo.record()
    assert record["licence"] == "CC BY-SA 4.0" and record["credit"] == photo.credit
    assert seen[0].headers["user-agent"] == USER_AGENT and "@" not in USER_AGENT
    assert seen[0].url.params["gsrnamespace"] == "6"


async def test_a_photo_that_does_not_name_the_person_is_not_used():
    pages = [page(1, "File:Conference stage.jpg", description="A stage at a tech conference")]
    assert await client_for(pages).find_person_photo("Sam Altman") is None


async def test_drawings_and_svgs_are_not_photos():
    pages = [page(1, "File:Sam Altman logo.svg", mime="image/svg+xml")]
    assert await client_for(pages).find_person_photo("Sam Altman") is None


async def test_nothing_found_or_commons_down_is_none():
    assert await client_for([]).find_person_photo("Nobody Here") is None
    assert await client_for([]).find_person_photo("  ") is None

    def boom(request):
        raise httpx.ConnectError("down", request=request)

    assert await CommonsClient(transport=httpx.MockTransport(boom)).find_person_photo("Sam Altman") is None
