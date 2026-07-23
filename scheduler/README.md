# scheduler

arq cron-only worker. Runs periodic triggers (nothing consumes the job
queue here — that's `worker`). Register new cron jobs in
`WorkerSettings.cron_jobs` in `main.py`.

Run locally:

```
docker compose up scheduler
```

M0 ships one placeholder cron job (`heartbeat`, every 5 minutes) that
writes a timestamp to the `scheduler:heartbeat` redis key, proving the
container's cron wiring end-to-end.
