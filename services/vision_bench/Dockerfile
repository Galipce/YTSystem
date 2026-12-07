# Spec 0005: the vision benchmark tool (scripts/vision_benchmark.py). Compose
# profile "tools" - built and run on demand, never started by `up`.
FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements-common.txt ./
COPY services/quality_gate/requirements.txt ./quality_gate-requirements.txt
COPY services/vision_bench/requirements.txt ./vision_bench-requirements.txt
RUN pip install --no-cache-dir -r requirements-common.txt -r quality_gate-requirements.txt \
    -r vision_bench-requirements.txt

COPY shared/ ./shared/
COPY config/ ./config/
COPY prompts/quality_gate/ ./prompts/quality_gate/
COPY services/__init__.py ./services/__init__.py
COPY services/quality_gate/ ./services/quality_gate/
COPY scripts/vision_benchmark.py ./scripts/vision_benchmark.py
