#!/usr/bin/env bash
# Creates the Kafka topics and access rules. Runs in the kafka-init container, as `admin`.
# Safe to run again: existing topics are left alone, and adding a rule twice changes nothing.
set -euo pipefail

bin=/opt/kafka/bin
server=(--bootstrap-server kafka:9092 --command-config /run/secrets/kafka-admin.properties)

while read -r topic partitions; do
  case "$topic" in "" | "#"*) continue ;; esac
  "$bin/kafka-topics.sh" "${server[@]}" --create --if-not-exists \
    --topic "$topic" --partitions "$partitions" --replication-factor 1 </dev/null
done </etc/tripwire/kafka-topics.txt

allow() {
  "$bin/kafka-acls.sh" "${server[@]}" --add --allow-principal "$@"
}

# Kafka refuses everything that is not listed here. Read and Write include Describe.
allow User:api --operation Write --topic decisions.v1
allow User:storage --operation Read --topic decisions.v1 --topic labels.v1
allow User:storage --operation Read --group storage --resource-pattern-type prefixed
# Its own dead letters: the consumer puts them aside, and the replay command reads them again.
allow User:storage --operation Write --operation Read --topic storage-dead.v1

echo "Topics and access rules are in place."
