# dashboard

FastAPI app serving the live niche-score table / pipeline status /
channel metrics / revenue views described in CLAUDE.md section 5.4.
M0 ships the skeleton only: `/health`, empty `/api/niches` and
`/api/pipeline` endpoints, and a placeholder page. Real data appears as
M1 (niche-analyzer) and M2 (pipeline) land.

Run locally:

```
docker compose up dashboard
```

Apply DB migrations (also runs alembic, bundled in this image):

```
docker compose exec dashboard alembic upgrade head
```

Open http://localhost:8000
