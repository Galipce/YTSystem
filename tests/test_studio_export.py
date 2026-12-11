"""Spec 0021, Requirement 6 - reading and refusing the Studio "Content" export (AC-4)."""

from datetime import date

import pytest

from shared.studio_export import StudioExportError, parse
from tests.studio_fixture import HEADER, NAME, make_zip, row


def test_reads_rows_range_and_channel_from_the_name():
    export = parse(NAME, make_zip([row("vid1", impressions=420, ctr=3.5), row("vid2", published="Dec 16, 2026")]))
    assert (export.range_start, export.range_end) == (date(2026, 12, 14), date(2026, 12, 20))
    assert export.channel_name == "Mind Patterns"
    assert [r.youtube_video_id for r in export.rows] == ["vid1", "vid2"]  # the Total row is skipped
    first = export.rows[0]
    assert (first.impressions, first.ctr, first.viewed_pct, first.duration_s, first.views) == (420, 3.5, 35.0, 240, 100)
    assert first.published_on == date(2026, 12, 15)


def test_renamed_file_takes_the_range_from_the_totals():
    export = parse("export.zip", make_zip([row("vid1")], table="Table data.csv", totals=("2026-12-14", "2026-12-27")))
    assert (export.range_start, export.range_end, export.channel_name) == (date(2026, 12, 14), date(2026, 12, 27), None)


def test_empty_cells_are_none_not_zero():
    export = parse(NAME, make_zip(["vid1,t,\"Dec 15, 2026\",240,0,0:00:10,,0,5,0,0,,"]))
    assert (export.rows[0].impressions, export.rows[0].ctr, export.rows[0].viewed_pct) == (None, None, None)


@pytest.mark.parametrize(
    "name, data, reason",
    [
        (NAME, b"", "empty"),
        (NAME, b"not a zip", "not a zip"),
        (NAME, make_zip([row("v")], table="Other.csv"), "Tablo verileri.csv"),
        (NAME, make_zip([row("v")], header=HEADER.replace(",Thumbnail impressions", ",Something")), "Thumbnail impressions"),
        (NAME, make_zip([]), "no video rows"),
        ("export.zip", make_zip([row("v")], totals=()), "date range is unknown"),
        ("İçerik 2026-12-20_2026-12-14 Mind Patterns.zip", make_zip([row("v")]), "ends before it starts"),
    ],
)
def test_refusals_name_the_reason(name, data, reason):
    with pytest.raises(StudioExportError, match=reason):
        parse(name, data)


def test_refuses_a_file_that_unpacks_too_large(monkeypatch):
    # Review r1, L-2: the cap is on the unpacked size, checked before anything is read.
    import shared.studio_export as se

    monkeypatch.setattr(se, "MAX_UNZIPPED_BYTES", 100)
    with pytest.raises(StudioExportError, match="unpacks to more than"):
        parse(NAME, make_zip([row("v1"), row("v2")]))
