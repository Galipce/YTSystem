FROM python:3.12-slim

WORKDIR /app

COPY requirements-common.txt ./
COPY services/originality_gate/requirements.txt ./originality_gate-requirements.txt

# CPU-only torch build - the default PyPI wheel pulls CUDA deps that are
# unused (and multiple GB) in this worker; sentence-transformers just needs
# a working torch backend for CPU inference.
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements-common.txt -r originality_gate-requirements.txt

COPY shared/ ./shared/
COPY config/ ./config/
COPY services/__init__.py ./services/__init__.py
COPY services/originality_gate/ ./services/originality_gate/

# Pre-download the embedding model at build time so the first real job
# doesn't pay the download cost (and so it works without network at runtime).
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')"

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import os,sys,redis; sys.exit(0 if redis.Redis.from_url(os.environ.get('REDIS_URL','redis://redis:6379/0')).ping() else 1)"

CMD ["arq", "services.originality_gate.main.WorkerSettings"]
