#!/bin/sh
# Apply database migrations, then start the API.
set -e

echo "Running database migrations..."
alembic upgrade head

exec "$@"
