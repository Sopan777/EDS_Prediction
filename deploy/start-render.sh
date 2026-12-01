#!/bin/sh
set -eu

export DJANGO_SETTINGS_MODULE=config.settings_render
mkdir -p media/uploads
python manage.py migrate --noinput
python manage.py migrate --database=crin --noinput
python manage.py collectstatic --noinput

exec gunicorn config.wsgi:application \
    --bind "0.0.0.0:${PORT:-10000}" \
    --workers 1 --threads 2 --timeout 180 --access-logfile -
