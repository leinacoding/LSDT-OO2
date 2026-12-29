#!/usr/bin/env bash
set -o errexit
set -o nounset
set -o pipefail

: "${DATABASE_URL:?DATABASE_URL is required during Render build}"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate --no-input
python manage.py createcachetable lsdt_cache
