#!/bin/sh
# Pings the hosted healthchecks.io check that watches this Healthchecks
# instance, but only when the instance answers its own status endpoint (which
# reads the database). If the instance does not answer, the /fail ping makes
# the hosted check alert at once; if this host or its network is down, the pings
# stop and the check alerts when its period and grace run out.
#
# STATUS_URL and HEARTBEAT_URL come from the unit's environment file.
set -u

if curl -fsS --max-time 10 -o /dev/null "$STATUS_URL"; then
    exec curl -fsS --retry 3 --max-time 10 -o /dev/null "$HEARTBEAT_URL"
fi

echo "Healthchecks did not answer at its status endpoint" >&2
curl -fsS --retry 3 --max-time 10 -o /dev/null --data-raw "status endpoint did not answer" "$HEARTBEAT_URL/fail" || true
exit 1
