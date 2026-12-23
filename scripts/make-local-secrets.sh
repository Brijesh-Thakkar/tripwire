#!/usr/bin/env bash
# Creates random passwords for the local Docker Compose stack in .secrets/. Prints no secret.
# Usage: scripts/make-local-secrets.sh
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
target="$root/.secrets"

fail() {
  echo "make-local-secrets: $*" >&2
  exit 1
}

[ ! -e "$target" ] && [ ! -L "$target" ] || fail ".secrets already exists, nothing changed"

# Build in a temporary folder, then rename, so .secrets is either complete or missing.
umask 077
work="$(mktemp -d "$root/.secrets.tmp.XXXXXX")"
trap 'rm -rf "$work"' EXIT

# 256 random bits as hex, which needs no escaping in any of the files below.
password() {
  local value
  value="$(od -An -v -N32 -tx1 /dev/urandom | tr -d ' \n')"
  [ "${#value}" -eq 64 ] || fail "could not read enough random bytes"
  printf '%s' "$value"
}

sha256() {
  printf '%s' "$1" | sha256sum | cut -d ' ' -f 1
}

# Kafka: the broker's list of logins, and one client file for each login.
kafka_client() {
  cat >"$work/kafka-$1.properties" <<EOF
security.protocol=SASL_PLAINTEXT
sasl.mechanism=PLAIN
sasl.jaas.config=org.apache.kafka.common.security.plain.PlainLoginModule required username="$1" password="$2";
EOF
}

kafka_admin="$(password)"
kafka_api="$(password)"
kafka_storage="$(password)"
kafka_client admin "$kafka_admin"
kafka_client api "$kafka_api"
kafka_client storage "$kafka_storage"
cat >"$work/kafka-jaas.conf" <<EOF
KafkaServer {
  org.apache.kafka.common.security.plain.PlainLoginModule required
  username="admin"
  password="$kafka_admin"
  user_admin="$kafka_admin"
  user_api="$kafka_api"
  user_storage="$kafka_storage";
};
EOF

# Valkey: the server gets hashes only. Rules apply left to right, so the removals come last.
# The api login may read the clock, because live windows use the server's time (API-3).
valkey_api="$(password)"
valkey_health="$(password)"
printf '%s' "$valkey_api" >"$work/valkey-api.password"
printf '%s' "$valkey_health" >"$work/valkey-health.password"
cat >"$work/valkey-users.acl" <<EOF
user default off resetpass resetkeys resetchannels -@all
user api on #$(sha256 "$valkey_api") resetchannels ~tw:* -@all +@read +@write +@scripting +@transaction +ping +time -@dangerous -@admin
user health on #$(sha256 "$valkey_health") resetkeys resetchannels -@all +ping
EOF

for role in superuser migrator pipeline api; do
  password >"$work/postgres-$role.password"
done

# Containers run as other users and must read their own files, so the files are readable. On this
# computer the folder's 0700 mode keeps everyone else out.
chmod 0444 "$work"/*
chmod 0700 "$work"
mv -T "$work" "$target"
echo "Created local passwords in .secrets/"
