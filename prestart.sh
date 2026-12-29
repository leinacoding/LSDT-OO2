#!/usr/bin/env bash
set -o errexit
set -o nounset
set -o pipefail

: "${DATABASE_URL:?DATABASE_URL is required before Django starts}"

python manage.py migrate --no-input
python manage.py check --deploy
python -m gunicorn config.wsgi:application --bind 0.0.0.0:${PORT:-10000}
