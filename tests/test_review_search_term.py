"""Spec 0024 (User experience, AC-3, AC-3b) - the review card shows the target search term, and
says "arama talebi bulunamadı" or "aranıp aranmadığı denetlenmedi" in words (readable without
colour). A video made before 0024 has no term and no such line."""

import pytest

from tests.test_owner_note import _video
from tests.test_review_thumbnails import card


@pytest.mark.parametrize(
    "demand, words",
    [("found", None), ("not_found", "arama talebi bulunamadı"), ("not_checked", "aranıp aranmadığı denetlenmedi")],
)
def test_the_card_shows_the_term_and_the_demand(demand, words):
    html = card(_video(search_term="temporal discounting", search_demand=demand))
    assert "Arama terimi: temporal discounting" in html
    for phrase in ("arama talebi bulunamadı", "aranıp aranmadığı denetlenmedi"):
        assert (phrase in html) is (phrase == words)


def test_a_video_from_before_0024_has_no_term_line():
    html = card(_video(search_term=None, search_demand=None))
    assert "Arama terimi:" not in html
