# worker

arq worker consuming the video-job queue (redis). Register new job
functions in `WorkerSettings.functions` in `main.py` as M1+ services add
real work (script generation, asset generation, upload, etc.).

Run locally:

```
docker compose up worker
```

Smoke test: `tests/test_worker_noop.py` enqueues the `noop` job and
asserts it completes.
