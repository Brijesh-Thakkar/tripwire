#!/usr/bin/env bash
# Runs the load test against the stack that `make up` started, and writes to out/load/.
# Usage: scripts/load-test.sh short|full "what it was measured on"
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

profile="${1:?short or full}"
where="${2:?say what it was measured on}"
mkdir -p out/load

tool() {
  docker compose --profile test run --rm -T --no-deps itest "$@"
}

docker compose --profile test build itest
tool python -m tests.load.payments --profile "$profile"
docker compose --profile load run --rm -T --no-deps k6 | tee out/load/k6.txt
docker compose stats --no-stream --format '{{.Name}} {{.MemUsage}}' | tee out/load/memory.txt

# The raw output comes out even if the check fails. That is when it matters most.
result=0
tool python -m tests.load.check --profile "$profile" --where "$where" |
  tee out/load/report.txt || result=$?
tool cat /load/answers.csv | gzip >out/load/answers.csv.gz
tool cat /load/summary.json >out/load/summary.json
tool cat /load/report.json >out/load/report.json
exit "$result"
