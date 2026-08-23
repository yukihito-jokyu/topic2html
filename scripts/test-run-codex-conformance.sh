#!/usr/bin/env bash
set -euo pipefail

root_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
readonly root_dir
runner="$root_dir/scripts/run-codex-conformance.sh"
work_dir="$(mktemp -d "${TMPDIR:-/tmp}/topic2html-conformance-test.XXXXXX")"
readonly work_dir
fake_bin="$work_dir/bin"
mkdir -p "$fake_bin"

cleanup_test() {
	rm -rf "$work_dir"
}
trap cleanup_test EXIT

cat >"$fake_bin/docker" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >>"$TEST_WORK/docker.log"
mode="${FAKE_DOCKER_MODE:?}"
project="$(sed -n 's/^TOPIC2HTML_CONFORMANCE_PROJECT=//p' "${TMPDIR}/topic2html-codex-conformance-state" 2>/dev/null || true)"
case "$1" in
	version) printf 'arm64\n' ;;
	run) printf 'aarch64\n' ;;
	compose)
		case " $* " in
			*' config '*) exit 0 ;;
			*' up '*)
				if [[ "$mode" == "start-failure" ]]; then exit 1; fi
				if [[ "$mode" == "interruption" ]]; then printf '%s\n' "$$" >"$TEST_WORK/compose-up.pid"; trap 'exit 1' TERM INT; while :; do sleep 1; done; fi
				exit 0
				;;
		esac
		exit 0
		;;
	container)
		if [[ "$2" != "ls" ]]; then exit 0; fi
		if [[ " $* " == *' --format '* ]]; then
				case "$mode" in recovery) printf 'topic2html-conformance-5846\nuser-project\n' ;; interruption) printf '%s\n' "$project" ;; active) printf 'topic2html-conformance-5846\n' ;; esac
		elif [[ " $* " == *' status=running '* ]]; then [[ "$mode" == "active" || "$mode" == "interruption" ]] && printf 'running-container\n' ; fi
		;;
	network)
		if [[ "$2" == ls && " $* " == *' --format '* && "$mode" == "recovery" ]]; then printf 'topic2html-conformance-5846\nuser-project\n'; fi
		if [[ "$2" == ls && " $* " == *' -q '* && "$mode" == "recovery" ]]; then printf 'conformance-network\n'; fi
		;;
	volume)
		if [[ "$2" == ls && " $* " == *' --format '* && "$mode" == "recovery" ]]; then printf 'topic2html-conformance-5846\nuser-project\n'; fi
		if [[ "$2" == ls && " $* " == *' -q '* && "$mode" == "recovery" ]]; then printf 'conformance-volume\n'; fi
		;;
esac
EOF
chmod +x "$fake_bin/docker"

cat >"$fake_bin/lsof" <<'EOF'
#!/usr/bin/env bash
exit 1
EOF
chmod +x "$fake_bin/lsof"

assert_contains() {
	grep -Fqx "$2" "$1" >/dev/null || { echo "missing expected command: $2" >&2; sed -n '1,160p' "$1" >&2; exit 1; }
}

run_case() {
	local mode="$1"
	shift
	: >"$work_dir/docker.log"
	TEST_WORK="$work_dir" FAKE_DOCKER_MODE="$mode" TMPDIR="$work_dir" PATH="$fake_bin:$PATH" "$@"
}

run_case dry-run bash "$runner" dry-run

if run_case start-failure env \
	TOPIC2HTML_GOOGLE_CLIENT_ID=test-client-id \
	TOPIC2HTML_GOOGLE_CLIENT_SECRET=test-client-secret \
	TOPIC2HTML_ALLOWED_EMAIL=admin@example.test \
	bash "$runner" start; then
	echo "start failure was unexpectedly accepted" >&2
	exit 1
fi
[[ ! -e "$work_dir/topic2html-codex-conformance-state" ]]

: >"$work_dir/docker.log"
TEST_WORK="$work_dir" FAKE_DOCKER_MODE=interruption TMPDIR="$work_dir" PATH="$fake_bin:$PATH" \
	TOPIC2HTML_GOOGLE_CLIENT_ID=test-client-id \
	TOPIC2HTML_GOOGLE_CLIENT_SECRET=test-client-secret \
	TOPIC2HTML_ALLOWED_EMAIL=admin@example.test \
	bash "$runner" start &
runner_pid=$!
for _ in {1..30}; do
	[[ -e "$work_dir/topic2html-codex-conformance-state" && -e "$work_dir/compose-up.pid" ]] && break
	sleep 0.1
done
[[ -e "$work_dir/topic2html-codex-conformance-state" ]]
kill -TERM "$runner_pid"
kill -TERM "$(<"$work_dir/compose-up.pid")"
if wait "$runner_pid"; then
	echo "interrupted start was unexpectedly accepted" >&2
	exit 1
fi
[[ ! -e "$work_dir/topic2html-codex-conformance-state" ]]
grep -Fq 'container stop running-container' "$work_dir/docker.log" || { echo "interruption did not stop its own running container" >&2; exit 1; }

run_case recovery bash "$runner" cleanup
assert_contains "$work_dir/docker.log" 'network rm conformance-network'
assert_contains "$work_dir/docker.log" 'volume rm conformance-volume'
if grep -Fq 'user-project' "$work_dir/docker.log"; then
	echo "cleanup attempted to remove a non-conformance project" >&2
	exit 1
fi

if run_case active bash "$runner" cleanup; then
	echo "cleanup accepted a running project without state" >&2
	exit 1
fi
if grep -Eq ' (rm|stop) ' "$work_dir/docker.log"; then
	echo "cleanup modified a running project without state" >&2
	exit 1
fi

cat >"$work_dir/topic2html-codex-conformance-state" <<'EOF'
TOPIC2HTML_CONFORMANCE_PROJECT=topic2html-conformance-5846
TOPIC2HTML_CONFORMANCE_DIR=/tmp/topic2html-conformance.5846
TOPIC2HTML_CONFORMANCE_ORIGIN=https://localhost:5173
TOPIC2HTML_CONFORMANCE_PORT=5173
EOF
run_case active bash "$runner" cleanup
assert_contains "$work_dir/docker.log" 'container stop running-container'

echo "Codex conformance runner cleanup regression tests passed"
