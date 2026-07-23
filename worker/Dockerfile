FROM python:3.12-slim

WORKDIR /app

COPY requirements-common.txt ./
COPY worker/requirements.txt ./worker-requirements.txt
RUN pip install --no-cache-dir -r requirements-common.txt -r worker-requirements.txt

COPY shared/ ./shared/
COPY worker/ ./worker/

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import os,sys,redis; sys.exit(0 if redis.Redis.from_url(os.environ.get('REDIS_URL','redis://redis:6379/0')).ping() else 1)"

CMD ["arq", "worker.main.WorkerSettings"]
