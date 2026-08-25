#!/bin/sh
set -e

: "${BACKEND_URL:?BACKEND_URL must be set}"
BACKEND_PORT="${BACKEND_PORT:-8000}"
export BACKEND_PORT

# Generate the complete Nginx config under /tmp. Railway may run containers
# under an arbitrary non-root UID, so image-owned paths under /etc and /var
# cannot be treated as writable at runtime.
envsubst '${BACKEND_URL} ${BACKEND_PORT}' < /etc/nginx/nginx.conf.template > /tmp/nginx.conf

# Start Nginx in foreground
exec nginx -c /tmp/nginx.conf -g 'daemon off;'
