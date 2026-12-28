# The bot's image (#35): Python 3.13 slim, the package installed, run as a non-root user.
# No secrets are baked in: .dockerignore lets in only the package and the page's sources, and the
# settings come from the environment that compose gives the container at run time.

# The monitor's page (#27, ADR 0008): built to static files here; no Node in the final image.
FROM node:24-slim AS page
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# #372: the Help page bundles the guide's chapters (frontend/src/lib/guideFiles.ts: ../docs/guide)
COPY docs/guide /docs/guide
RUN npm run build

FROM python:3.13-slim AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
# The dependencies first, in their own layer: a code change then rebuilds in seconds, not minutes.
COPY pyproject.toml README.md LICENSE /src/
# The package's dependencies and the monitor extra's (FastAPI, uvicorn).
RUN python -c "import tomllib; p = tomllib.load(open('/src/pyproject.toml', 'rb'))['project']; print('\n'.join(p['dependencies'] + p['optional-dependencies']['monitor']))" > /src/requirements.txt \
    && /opt/venv/bin/pip install -r /src/requirements.txt
COPY src /src/src
RUN /opt/venv/bin/pip install --no-deps /src

FROM python:3.13-slim
# scripts/deploy.sh reads the source label (#240): an untagged image is this project's, and may be
# pruned, only when it carries exactly this repository's URL. Keep it as it is.
LABEL org.opencontainers.image.source="https://github.com/rchau73/agentic-daytrade-lab" \
      org.opencontainers.image.description="Agentic Day-Trade Lab: the market-data recorders and the monitor" \
      org.opencontainers.image.licenses="MIT"
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN useradd --create-home --uid 10001 adl \
    && mkdir -p /app/data /app/bot /app/settings /app/reports /app/cases /app/manual && chown adl:adl /app/data /app/bot /app/settings /app/reports /app/cases /app/manual
COPY --from=build /opt/venv /opt/venv
COPY --from=page /frontend/dist /app/frontend/dist
# The studies' reports and their JSON summaries, which the analyst reads (#180): text, no secrets.
COPY docs/research /app/docs/research
WORKDIR /app
USER adl
# A named volume mounted here starts with this directory's owner, so the recorders (and, in
# /app/bot, the bot's journal, #109; in /app/settings, the wall ranges' widths, #166; in
# /app/reports, the analyst's reports, #180; in /app/cases, the owner's cases, #203) can write.
VOLUME ["/app/data", "/app/bot"]
CMD ["adl-candles", "--help"]
