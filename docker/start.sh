#!/bin/sh
# Brings the database up to date, then starts the API on the port the host gives (PORT).
set -e
alembic -c api/alembic.ini upgrade head
exec python -m api --host 0.0.0.0 --port "${PORT:-8000}"
