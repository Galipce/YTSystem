FROM python:3.12-slim

WORKDIR /app

COPY requirements-common.txt ./
COPY dashboard/requirements.txt ./dashboard-requirements.txt
RUN pip install --no-cache-dir -r requirements-common.txt -r dashboard-requirements.txt

COPY shared/ ./shared/
COPY config/ ./config/
COPY prompts/ ./prompts/
COPY alembic.ini ./
COPY alembic/ ./alembic/
COPY services/__init__.py ./services/__init__.py
COPY services/uploader/ ./services/uploader/
COPY dashboard/ ./dashboard/
COPY scripts/ ./scripts/

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health', timeout=3).status == 200 else 1)"

CMD ["uvicorn", "dashboard.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
