#!/bin/sh
set -e

# Substitute environment variables in nginx config template
# Only replace BACKEND_URL to avoid expanding nginx's own $host, $uri, etc.
envsubst '${BACKEND_URL}' < /etc/nginx/nginx.conf.template > /etc/nginx/conf.d/default.conf

# Start Nginx in foreground
exec nginx -g 'daemon off;'
