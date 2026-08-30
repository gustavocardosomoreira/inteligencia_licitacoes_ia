#!/bin/sh
set -eu

# Mounted volumes can replace image-layer ownership. Keep this list narrow so
# the app user receives write access only where the application needs it.
mkdir -p /app/data/knowledge_base /app/data/agy /app/storage/downloads
chown app:app /app/data /app/storage
chown -R app:app \
  /app/data/knowledge_base \
  /app/data/agy \
  /app/storage/downloads

exec gosu app "$@"
