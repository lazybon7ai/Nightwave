#!/usr/bin/env sh
# Runs every time the container starts: apply schema, then serve the app.
set -eu

echo "Applying database migrations..."
python manage.py migrate --noinput

echo "Starting gunicorn on port ${PORT:-8000}..."
# One worker keeps SQLite writes and the demo rate limit simple. FFmpeg jobs run
# in a background thread, so the web worker stays responsive.
exec gunicorn nightwave.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers "${WEB_CONCURRENCY:-1}" \
  --threads "${GUNICORN_THREADS:-8}" \
  --timeout 120 \
  --control-socket "${TMPDIR:-/tmp}/nightwave-gunicorn.ctl" \
  --access-logfile - \
  --error-logfile -
