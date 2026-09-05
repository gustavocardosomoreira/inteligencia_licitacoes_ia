#!/bin/sh
set -e

# Keep this script LF-only; CRLF breaks the container entrypoint shebang.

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
# Nginx requires brackets around an IPv6 resolver address; without them it
# parses the final IPv6 segment as a port and aborts during startup.
case "$DNS_RESOLVER" in
  *:*) DNS_RESOLVER="[$DNS_RESOLVER]" ;;
esac
export DNS_RESOLVER

# Generate the complete Nginx config under /tmp. Railway may run containers
# under an arbitrary non-root UID, so image-owned paths under /etc and /var
# cannot be treated as writable at runtime.
envsubst '${BACKEND_URL} ${BACKEND_PORT} ${DNS_RESOLVER}' < /etc/nginx/nginx.conf.template > /tmp/nginx.conf

# Start Nginx in foreground
exec nginx -c /tmp/nginx.conf -g 'daemon off;'
