# Nightwave runs as a small Docker image so the host gets Python + FFmpeg
# in one predictable package.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DJANGO_DEBUG=0

# FFmpeg does the audio work. curl lets the health check work.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg curl \
    && rm -rf /var/lib/apt/lists/*

# uv is a fast Python package manager. Pinning the version keeps builds stable.
COPY --from=ghcr.io/astral-sh/uv:0.9.13 /uv /uvx /bin/

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:$PATH"

# Install dependencies first so Docker can cache this layer.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project

COPY . .

RUN chmod +x /app/entrypoint.sh \
    && mkdir -p /app/data /app/media /app/staticfiles

# Collect static files once at build time, then serve them with WhiteNoise.
RUN SECRET_KEY=build-only-key python manage.py collectstatic --noinput

EXPOSE 8000

CMD ["/app/entrypoint.sh"]
