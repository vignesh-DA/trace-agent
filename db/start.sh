#!/bin/sh
set -eu
for dir in "$@"; do
  if [ ! -s "$dir/password" ]; then
    cat /proc/sys/kernel/random/uuid > "$dir/password"
  fi
done
export POSTGRES_PASSWORD="$(cat "$1/password")"
if [ "$#" = 2 ]; then export RO_PASSWORD="$(cat "$2/password")"; fi
exec docker-entrypoint.sh postgres
