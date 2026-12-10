# Spec 0007: channel setup + import of a channel's published videos
# (scripts/bootstrap_channels.py, scripts/import_published.py). Compose
# profile "tools" - built and run on demand, never started by `up`.
FROM python:3.12-slim

WORKDIR /app

COPY requirements-common.txt ./
COPY services/channel_setup/requirements.txt ./channel_setup-requirements.txt
RUN pip install --no-cache-dir -r requirements-common.txt -r channel_setup-requirements.txt

COPY shared/ ./shared/
COPY config/ ./config/
COPY scripts/bootstrap_channels.py scripts/import_published.py scripts/audit_channel.py scripts/map_concepts.py scripts/map_actors.py ./scripts/
