#!/bin/sh
set -e

: "${BACKEND_URL:?BACKEND_URL must be set}"
BACKEND_PORT="${BACKEND_PORT:-8000}"
export BACKEND_PORT

# Substitute environment variables in nginx config template
# Only replace BACKEND_URL and BACKEND_PORT to avoid expanding nginx's own $host, $uri, etc.
envsubst '${BACKEND_URL} ${BACKEND_PORT}' < /etc/nginx/nginx.conf.template > /etc/nginx/conf.d/default.conf

# Start Nginx in foreground
exec nginx -g 'daemon off;'
