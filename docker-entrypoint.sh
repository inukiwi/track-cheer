#!/bin/sh
set -eu

# If POSTGRES_HOST is set, wait for database connection
if [ -n "${POSTGRES_HOST:-}" ]; then
    echo "Waiting for PostgreSQL at ${POSTGRES_HOST}:${POSTGRES_PORT:-5432}..."
    python -c "
import os, socket, sys, time
host = os.environ['POSTGRES_HOST']
port = int(os.environ.get('POSTGRES_PORT', 5432))
for _ in range(30):
    try:
        with socket.create_connection((host, port), timeout=2):
            print('PostgreSQL is ready!')
            sys.exit(0)
    except OSError:
        time.sleep(1)
print('Timed out waiting for PostgreSQL', file=sys.stderr)
sys.exit(1)
"
fi

# Run database migrations (fail fast if migration cannot be applied)
echo "Applying database migrations..."
alembic upgrade head

# Start single-worker uvicorn server (required for in-memory WebSocket fan-out)
PORT="${PORT:-8196}"
FORWARDED_ALLOW_IPS="${FORWARDED_ALLOW_IPS:-127.0.0.1}"
echo "Starting Track & Cheer server on port ${PORT}..."
exec uvicorn app.main:app \
    --host 0.0.0.0 \
    --port "$PORT" \
    --no-access-log \
    --proxy-headers \
    --forwarded-allow-ips "$FORWARDED_ALLOW_IPS" \
    --timeout-graceful-shutdown 15
