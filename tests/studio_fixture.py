"""A synthetic YouTube Studio "Content" export (spec 0021) - the same files and headers as a real
one, made-up IDs and numbers. Never commit a real export: the repo is public."""

import io
import zipfile

HEADER = (
    "Content,Video title,Video publish time,Duration,Engaged views,Average view duration,"
    "Average percentage viewed (%),Stayed to watch (%),Views,Watch time (hours),Subscribers,"
    "Thumbnail impressions,Thumbnail click-through rate (%)"
)


def row(video_id, title="A title", published="Dec 15, 2026", duration=240, views=100, viewed=35.0,
        impressions=400, ctr=4.0):
    return f'{video_id},{title},"{published}",{duration},0,0:01:20,{viewed},0,{views},1.0,0,{impressions},{ctr}'


def make_zip(rows, *, table="Tablo verileri.csv", totals=("2026-12-14", "2026-12-20"), header=HEADER):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        lines = [header, "Total,,,,0,0:00:00,0,0,0,0,0,0,0", *rows]
        zf.writestr(table, "﻿" + "\n".join(lines) + "\n")
        zf.writestr("Toplamlar.csv", "Date,Engaged views\n" + "".join(f"{d},0\n" for d in totals))
        zf.writestr("Grafik verileri.csv", "Date,Content,Video title,Video publish time,Duration,Engaged views\n")
    return buf.getvalue()


NAME = "İçerik 2026-12-14_2026-12-20 Mind Patterns.zip"
