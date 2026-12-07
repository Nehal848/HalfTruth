#!/bin/sh
set -e
python manage.py migrate --noinput
python manage.py run_supervisor &
exec daphne --no-server-name -b 0.0.0.0 -p "${PORT:-8000}" config.asgi:application
