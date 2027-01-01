# dashboard

The owner's pages: what waits for review, upload or a related video (`/`, `home.py`), the videos, the channels'
connections and their measurements. Every signed-in page extends `templates/_base.html` (one menu, one stylesheet, nothing
loaded from outside); `/about` and `/privacy` are public and keep their own look (Google verification). Page labels are
Turkish; texts stored by the pipeline's checks are shown as stored. Times are Istanbul time.

Run locally:

```
docker compose up dashboard
```

Apply DB migrations (also runs alembic, bundled in this image):

```
docker compose exec dashboard alembic upgrade head
```

Open http://localhost:8000
