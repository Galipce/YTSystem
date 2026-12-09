FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements-common.txt ./
COPY services/assembler/requirements.txt ./assembler-requirements.txt
RUN pip install --no-cache-dir -r requirements-common.txt -r assembler-requirements.txt

COPY shared/ ./shared/
COPY config/channels/ ./config/channels/
COPY assets/ ./assets/
COPY services/__init__.py ./services/__init__.py
COPY services/assembler/ ./services/assembler/

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import os,sys,redis; sys.exit(0 if redis.Redis.from_url(os.environ.get('REDIS_URL','redis://redis:6379/0')).ping() else 1)"

CMD ["arq", "services.assembler.main.WorkerSettings"]
