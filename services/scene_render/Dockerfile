FROM node:22.23.5-bookworm-slim

# Spec 0032 / ADR 0026: both pinned; upgrading either one is a deliberate change.
ARG HYPERFRAMES_VERSION=0.10.85
ARG CHROME_VERSION=158.0.8127.107

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates unzip ffmpeg python3 python3-venv libgbm1 \
      libnss3 libatk-bridge2.0-0 libdrm2 libxcomposite1 libxdamage1 libxrandr2 libcups2 libasound2 \
      libpangocairo-1.0-0 libxshmfence1 fonts-dejavu-core fontconfig \
 && rm -rf /var/lib/apt/lists/*

RUN npx --yes @puppeteer/browsers install chrome-headless-shell@${CHROME_VERSION} --path /opt/chrome \
 && ln -s "$(find /opt/chrome -name chrome-headless-shell -type f | head -1)" /usr/local/bin/chrome-headless-shell \
 && npm install -g hyperframes@${HYPERFRAMES_VERSION} \
 && mkdir -p /opt/scene \
 && cp "$(npm root -g)/hyperframes/dist/vendor/npm/gsap@3.15.0/dist/gsap.min.js" /opt/scene/ \
 && cp /usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf /opt/scene/

WORKDIR /app
COPY services/scene_render/requirements.txt ./requirements.txt
RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt
COPY assets/fonts/ArchivoBlack-Regular.ttf assets/fonts/AlfaSlabOne-Regular.ttf /opt/scene/
COPY services/__init__.py ./services/__init__.py
COPY services/scene_render/ ./services/scene_render/

ENV PRODUCER_HEADLESS_SHELL_PATH=/usr/local/bin/chrome-headless-shell \
    PUPPETEER_EXECUTABLE_PATH=/usr/local/bin/chrome-headless-shell \
    CONTAINER=true HYPERFRAMES_TELEMETRY_DISABLED=1 DO_NOT_TRACK=1 HOME=/tmp PYTHONDONTWRITEBYTECODE=1
USER node

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD /opt/venv/bin/python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8200/health', timeout=3).status == 200 else 1)"

CMD ["/opt/venv/bin/uvicorn", "services.scene_render.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8200"]
