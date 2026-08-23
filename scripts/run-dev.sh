#!/usr/bin/env bash
set -euo pipefail

root_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
runner="$root_dir/scripts/run-codex-conformance.sh"

cleanup() {
	bash "$runner" cleanup >/dev/null 2>&1 || true
}

trap cleanup EXIT INT TERM
bash "$runner" start
while :; do
	sleep 1
done
