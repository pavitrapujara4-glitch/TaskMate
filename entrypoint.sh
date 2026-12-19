#!/bin/bash
set -e

# Apply only the migrations shipped with the release.
python manage.py migrate --noinput
python manage.py collectstatic --noinput

exec "$@"
