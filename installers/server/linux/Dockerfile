# Slika servera Dnevnika reklamacija (ADR-030) – gradi se na računaru firme iz paketa servera:
#   docker compose build
# Sadrži samo serverske pakete (grupa „server“ iz uv.lock), bez wxPython-a i desktop paketa.
FROM python:3.14-slim-trixie

# pg_dump / pg_restore iste glavne verzije kao baza (rezervne kopije servera); ffmpeg smanjuje video snimke (ADR-061)
RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client-17 ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/dnevnik/.venv \
    UV_PYTHON_DOWNLOADS=never PYTHONPATH=/opt/dnevnik/src PYTHONUNBUFFERED=1 \
    PATH=/opt/dnevnik/.venv/bin:$PATH
WORKDIR /opt/dnevnik
COPY app/pyproject.toml app/uv.lock ./
RUN uv sync --locked --only-group server --python /usr/local/bin/python3
COPY app/src ./src
RUN printf '#!/bin/sh\nexec python -m reklamacije.apps.server.cli "$@"\n' > /usr/local/bin/dnevnik-server \
    && chmod 755 /usr/local/bin/dnevnik-server \
    && useradd --system --uid 10001 --home-dir /podaci --no-create-home dnevnik

USER dnevnik
EXPOSE 8443
CMD ["dnevnik-server", "pokreni"]
