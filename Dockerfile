# The recorders' image (#35): Python 3.13 slim, the package installed, run as a non-root user.
# No secrets are baked in: .dockerignore lets in only the package, and the settings come from the
# environment that compose gives the container at run time.

FROM python:3.13-slim AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
# The dependencies first, in their own layer: a code change then rebuilds in seconds, not minutes.
COPY pyproject.toml README.md LICENSE /src/
RUN python -c "import tomllib; print('\n'.join(tomllib.load(open('/src/pyproject.toml', 'rb'))['project']['dependencies']))" > /src/requirements.txt \
    && /opt/venv/bin/pip install -r /src/requirements.txt
COPY src /src/src
RUN /opt/venv/bin/pip install --no-deps /src

FROM python:3.13-slim
LABEL org.opencontainers.image.source="https://github.com/rchau73/agentic-daytrade-lab" \
      org.opencontainers.image.description="Agentic Day-Trade Lab: the market-data recorders" \
      org.opencontainers.image.licenses="MIT"
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN useradd --create-home --uid 10001 adl \
    && mkdir -p /app/data && chown adl:adl /app/data
COPY --from=build /opt/venv /opt/venv
WORKDIR /app
USER adl
# A named volume mounted here starts with this directory's owner, so the recorders can write.
VOLUME ["/app/data"]
CMD ["adl-candles", "--help"]
