FROM python:3.12-slim

WORKDIR /app

COPY requirements-common.txt ./
COPY services/platform_watcher/requirements.txt ./platform_watcher-requirements.txt
RUN pip install --no-cache-dir -r requirements-common.txt -r platform_watcher-requirements.txt

COPY shared/ ./shared/
COPY prompts/ ./prompts/
COPY services/__init__.py ./services/__init__.py
COPY services/platform_watcher/ ./services/platform_watcher/

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import os,sys,redis; sys.exit(0 if redis.Redis.from_url(os.environ.get('REDIS_URL','redis://redis:6379/0')).ping() else 1)"

CMD ["arq", "services.platform_watcher.main.WorkerSettings"]
