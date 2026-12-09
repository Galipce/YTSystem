FROM python:3.12-slim

WORKDIR /app

COPY requirements-common.txt ./
COPY services/quality_gate/requirements.txt ./quality_gate-requirements.txt
RUN pip install --no-cache-dir -r requirements-common.txt -r quality_gate-requirements.txt

COPY shared/ ./shared/
# shared/concepts.py reads config/channels/<slug>/concepts.yaml (spec 0013)
COPY config/channels/ ./config/channels/
COPY prompts/quality_gate/ ./prompts/quality_gate/
# Spec 0005: the kept vision-benchmark results gate the coherence check.
COPY config/benchmarks/ ./config/benchmarks/
COPY services/__init__.py ./services/__init__.py
COPY services/quality_gate/ ./services/quality_gate/

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import os,sys,redis; sys.exit(0 if redis.Redis.from_url(os.environ.get('REDIS_URL','redis://redis:6379/0')).ping() else 1)"

CMD ["arq", "services.quality_gate.main.WorkerSettings"]
