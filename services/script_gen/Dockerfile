FROM python:3.12-slim

WORKDIR /app

COPY requirements-common.txt ./
COPY services/script_gen/requirements.txt ./script_gen-requirements.txt
RUN pip install --no-cache-dir -r requirements-common.txt -r script_gen-requirements.txt

COPY shared/ ./shared/
COPY config/ ./config/
COPY prompts/ ./prompts/
COPY services/__init__.py ./services/__init__.py
COPY services/script_gen/ ./services/script_gen/

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import os,sys,redis; sys.exit(0 if redis.Redis.from_url(os.environ.get('REDIS_URL','redis://redis:6379/0')).ping() else 1)"

CMD ["arq", "services.script_gen.main.WorkerSettings"]
