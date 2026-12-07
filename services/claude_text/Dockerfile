FROM python:3.12-slim

# Pinned Claude Code CLI (plan 0003, R-5): upgrading is a deliberate change.
ARG CLAUDE_CODE_VERSION=2.1.332

RUN apt-get update \
 && apt-get install -y --no-install-recommends curl ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 10001 claude

WORKDIR /app

COPY requirements-common.txt ./
COPY services/claude_text/requirements.txt ./claude_text-requirements.txt
RUN pip install --no-cache-dir -r requirements-common.txt -r claude_text-requirements.txt

USER claude
# Official native installer, version argument; lands in ~/.local/bin.
RUN curl -fsSL https://claude.ai/install.sh | bash -s "${CLAUDE_CODE_VERSION}" \
 && /home/claude/.local/bin/claude --version
ENV PATH="/home/claude/.local/bin:${PATH}" \
    DISABLE_AUTOUPDATER=1 \
    DISABLE_TELEMETRY=1 \
    CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 \
    CLAUDE_TEXT_WORKDIR=/home/claude/work

# Empty work dir: no CLAUDE.md, no .claude/ settings for the CLI to pick up (plan 0003, R-4).
RUN mkdir -p /home/claude/work

COPY --chown=claude shared/ ./shared/
COPY --chown=claude config/ ./config/
COPY --chown=claude services/__init__.py ./services/__init__.py
COPY --chown=claude services/claude_text/ ./services/claude_text/

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8100/health', timeout=3).status == 200 else 1)"

CMD ["uvicorn", "services.claude_text.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8100"]
