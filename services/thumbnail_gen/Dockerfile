FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements-common.txt ./
COPY services/thumbnail_gen/requirements.txt ./thumbnail_gen-requirements.txt
RUN pip install --no-cache-dir -r requirements-common.txt -r thumbnail_gen-requirements.txt

COPY shared/ ./shared/
COPY config/ ./config/
COPY prompts/ ./prompts/
# Spec 0023: the OFL display faces the thumbnail hook is set in (shared/look.py FONTS).
COPY assets/fonts/ ./assets/fonts/
COPY services/__init__.py ./services/__init__.py
COPY services/thumbnail_gen/ ./services/thumbnail_gen/

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import os,sys,redis; sys.exit(0 if redis.Redis.from_url(os.environ.get('REDIS_URL','redis://redis:6379/0')).ping() else 1)"

CMD ["arq", "services.thumbnail_gen.main.WorkerSettings"]
