# Test image for scripts/check (docs/testing.md, Frameworks & layout).
# Built from a tar of the requirement files only (see scripts/check.conf), so the build context
# stays a few KB and a new service's requirements.txt is picked up without editing this file.
FROM python:3.12-slim

# ffmpeg/ffprobe: assembler, metadata_gen and Shorts tests shell out to them.
# fonts-dejavu-core: thumbnail_gen burns text with a real TrueType font.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

COPY . /req/
# sentence-transformers is left out on purpose: it pulls torch (GBs), is imported lazily inside
# services/originality_gate/checker.py, and the tests replace the model with a fake.
RUN cat /req/dashboard/requirements.txt /req/services/*/requirements.txt \
      | grep -v '^[[:space:]]*#' | grep -vi 'sentence-transformers' > /req/services.txt \
 && pip install --no-cache-dir -r /req/requirements-common.txt -r /req/requirements-dev.txt -r /req/services.txt

WORKDIR /app
