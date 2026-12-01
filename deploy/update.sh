#!/usr/bin/env bash
# Run ON THE SERVER as root after pushing new code to GitHub:   bash /srv/sugana/deploy/update.sh
# Pulls the latest code, installs packages, migrates the database, rebuilds static files and restarts the site.
set -euo pipefail
APP=/srv/sugana
cd "$APP"
runuser -u sugana -- git pull --ff-only
runuser -u sugana -- venv/bin/pip install -q -r requirements.txt
runuser -u sugana -- venv/bin/python manage.py migrate --noinput
runuser -u sugana -- venv/bin/python manage.py collectstatic --noinput | tail -1
restorecon -R "$APP/staticfiles" "$APP/media" 2>/dev/null || true
systemctl restart sugana
sleep 2
systemctl is-active sugana
curl -s -o /dev/null -w "site answers: HTTP %{http_code}\n" http://127.0.0.1:8000/ -H "X-Forwarded-Proto: https"
