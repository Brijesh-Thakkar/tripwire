#!/usr/bin/env bash
# The failure drill (FAIL-3): stops each service of the running stack during traffic. At the end
# of each one, every answered payment must be on record once, with the action that was answered.
# Usage: scripts/drill.sh [name...]   Without a name it runs all of them. Needs `make up` first.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

compose() { docker compose "$@"; }
back() { compose up --detach --no-deps --wait "$@"; }
refill() { compose run --rm --no-deps windows python -m consumers.rebuild; }

break_valkey() { compose stop valkey; sleep 6; back valkey; refill; }
break_kafka() { compose stop kafka; sleep 6; back kafka; }
break_postgres() { compose stop postgres; sleep 6; back postgres; }
# A backlog first, so that the kill comes in the middle of a batch.
break_storage() {
  compose stop storage; sleep 8; compose start storage; sleep 2
  compose kill --signal SIGKILL storage; compose start storage
}
break_api() { compose kill --signal SIGKILL api; compose start api; }
break_everything() {
  compose restart --no-deps api storage kafka valkey postgres
  compose up --detach --wait --wait-timeout 200 api storage
}

drill() {
  local name="$1" traffic
  echo "== $name"
  compose --profile test run --rm -T --no-deps itest \
    python -m tests.integration.drill --name "$name" --seconds 25 &
  traffic=$!
  sleep 8
  "break_$name"
  wait "$traffic"
}

[ "$#" -gt 0 ] || set -- valkey kafka postgres storage api everything
for name in "$@"; do
  declare -F "break_$name" >/dev/null || { echo "drill: no drill called $name" >&2; exit 2; }
done
compose --profile test build itest
for name in "$@"; do drill "$name"; done
