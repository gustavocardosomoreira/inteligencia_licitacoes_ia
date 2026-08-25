#!/bin/sh
set -e

: "${BACKEND_URL:?BACKEND_URL must be set}"
# Railway web services use 8080 by default. BACKEND_PORT remains overridable
# for deployments that explicitly configure a different backend PORT.
BACKEND_PORT="${BACKEND_PORT:-8080}"
export BACKEND_PORT

# Nginx otherwise resolves backend.railway.internal only once at startup. The
# backend's private IP can change during a Railway replacement deployment, so
# use the container DNS resolver for short-lived runtime lookups instead.
DNS_RESOLVER="$(awk '/^nameserver[[:space:]]+/ { print $2; exit }' /etc/resolv.conf)"
: "${DNS_RESOLVER:?No DNS resolver found in /etc/resolv.conf}"
export DNS_RESOLVER

# Generate the complete Nginx config under /tmp. Railway may run containers
# under an arbitrary non-root UID, so image-owned paths under /etc and /var
# cannot be treated as writable at runtime.
envsubst '${BACKEND_URL} ${BACKEND_PORT} ${DNS_RESOLVER}' < /etc/nginx/nginx.conf.template > /tmp/nginx.conf

# Start Nginx in foreground
exec nginx -c /tmp/nginx.conf -g 'daemon off;'
