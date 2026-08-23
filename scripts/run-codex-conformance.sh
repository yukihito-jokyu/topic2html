#!/usr/bin/env bash
set -euo pipefail

root_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
readonly root_dir
state_file="${TMPDIR:-/tmp}/topic2html-codex-conformance-state"
docker_mount_tmp_root="$root_dir"
readonly docker_mount_tmp_root
readonly conformance_project_prefix="topic2html-conformance-"
active=0
readonly conformance_origin="https://localhost:5173"
readonly conformance_port="5173"

assert_arm64() {
	case "$1" in
		arm64|aarch64) ;;
		*) echo "native linux/arm64 verification is required" >&2; exit 1 ;;
	esac
}

native_gate() {
	assert_arm64 "$(uname -m)"
	assert_arm64 "$(docker version --format '{{.Server.Arch}}')"
	assert_arm64 "$(docker run --rm --platform linux/arm64 alpine:3.21 uname -m)"
}

assert_conformance_port_available() {
	if ! command -v lsof >/dev/null 2>&1; then
		echo "lsof is required to verify that ${conformance_origin} is not already in use" >&2
		exit 1
	fi
	if lsof -nP -iTCP:"$conformance_port" -sTCP:LISTEN >/dev/null 2>&1; then
		echo "${conformance_origin} is already in use; stop task dev or the other listener before starting isolated conformance" >&2
		exit 1
	fi
}

require_google_configuration() {
	local name placeholder_name
	for name in TOPIC2HTML_GOOGLE_CLIENT_ID TOPIC2HTML_GOOGLE_CLIENT_SECRET TOPIC2HTML_ALLOWED_EMAIL; do
		if ! (
			export TOPIC2HTML_CONFORMANCE_PROJECT="topic2html-conformance-configuration-check"
			export TOPIC2HTML_CONFORMANCE_DIR="$root_dir/.topic2html-conformance-configuration-check"
			export TOPIC2HTML_CONFORMANCE_ORIGIN="$conformance_origin"
			export TOPIC2HTML_CONFORMANCE_PORT="$conformance_port"
			export TOPIC2HTML_CONFORMANCE_POSTGRES_PASSWORD="configuration-check-password"
			export TOPIC2HTML_CONFORMANCE_PROTECTION_KEY="configuration-check-key"
			for placeholder_name in TOPIC2HTML_GOOGLE_CLIENT_ID TOPIC2HTML_GOOGLE_CLIENT_SECRET TOPIC2HTML_ALLOWED_EMAIL; do
				if [[ "$placeholder_name" != "$name" ]]; then export "$placeholder_name=configuration-check"; fi
			done
			docker compose --project-directory "$root_dir" -f "$root_dir/docker-compose.conformance.yml" config --quiet >/dev/null 2>&1
		); then
			echo "Codex conformance requires ${name} in the shell environment or project .env" >&2
			exit 1
		fi
	done
}

write_runtime_environment() {
	local directory="$1"
	umask 077
	printf 'TOPIC2HTML_CONFORMANCE_POSTGRES_PASSWORD=%q\n' "$(openssl rand -hex 24)" >"$directory/runtime.env"
	printf 'TOPIC2HTML_CONFORMANCE_PROTECTION_KEY=%q\n' "$(openssl rand -hex 32)" >>"$directory/runtime.env"
}

assert_no_host_tls_material() {
	if find "$TOPIC2HTML_CONFORMANCE_DIR" -type f \( -name '*.pem' -o -name '*.csr' -o -name '*.srl' \) -print -quit | grep -q .; then
		echo "conformance TLS material must remain inside Docker volumes" >&2
		return 1
	fi
}

compose() {
	# runtime.envはこのscriptだけが生成し、終了時に破棄する。mTLS素材はhostへ生成せず、
	# Composeのtls-initがDocker volume内で生成する。
	# shellcheck disable=SC1090
	source "$TOPIC2HTML_CONFORMANCE_DIR/runtime.env"
	export TOPIC2HTML_CONFORMANCE_PROJECT TOPIC2HTML_CONFORMANCE_DIR
	export TOPIC2HTML_CONFORMANCE_ORIGIN TOPIC2HTML_CONFORMANCE_PORT
	export TOPIC2HTML_CONFORMANCE_POSTGRES_PASSWORD TOPIC2HTML_CONFORMANCE_PROTECTION_KEY
	if [[ "${1:-}" == "down" ]]; then
		: "${TOPIC2HTML_GOOGLE_CLIENT_ID:=cleanup-client-id}"
		: "${TOPIC2HTML_GOOGLE_CLIENT_SECRET:=cleanup-client-secret}"
		: "${TOPIC2HTML_ALLOWED_EMAIL:=admin@example.test}"
		export TOPIC2HTML_GOOGLE_CLIENT_ID TOPIC2HTML_GOOGLE_CLIENT_SECRET TOPIC2HTML_ALLOWED_EMAIL
	fi
	docker compose --project-directory "$root_dir" --project-name "$TOPIC2HTML_CONFORMANCE_PROJECT" -f "$root_dir/docker-compose.conformance.yml" "$@"
}

write_state() {
	umask 077
	{
		printf 'TOPIC2HTML_CONFORMANCE_PROJECT=%q\n' "$TOPIC2HTML_CONFORMANCE_PROJECT"
		printf 'TOPIC2HTML_CONFORMANCE_DIR=%q\n' "$TOPIC2HTML_CONFORMANCE_DIR"
		printf 'TOPIC2HTML_CONFORMANCE_ORIGIN=%q\n' "$TOPIC2HTML_CONFORMANCE_ORIGIN"
		printf 'TOPIC2HTML_CONFORMANCE_PORT=%q\n' "$TOPIC2HTML_CONFORMANCE_PORT"
	} >"$state_file"
}

load_state() {
	if [[ ! -r "$state_file" ]]; then echo "No isolated Codex conformance environment is running" >&2; exit 1; fi
	local key value
	TOPIC2HTML_CONFORMANCE_PROJECT=""
	TOPIC2HTML_CONFORMANCE_DIR=""
	TOPIC2HTML_CONFORMANCE_ORIGIN=""
	TOPIC2HTML_CONFORMANCE_PORT=""
	while IFS='=' read -r key value; do
		case "$key" in
			TOPIC2HTML_CONFORMANCE_PROJECT|TOPIC2HTML_CONFORMANCE_DIR|TOPIC2HTML_CONFORMANCE_ORIGIN|TOPIC2HTML_CONFORMANCE_PORT)
				printf -v "$key" '%s' "$value"
				;;
		esac
	done <"$state_file"
	if ! is_runner_project "$TOPIC2HTML_CONFORMANCE_PROJECT"; then
		echo "isolated conformance state has an invalid project identifier" >&2
		exit 1
	fi
}

is_runner_project() {
	[[ "$1" =~ ^topic2html-conformance-[0-9]+$ ]]
}

project_has_running_containers() {
	[[ -n "$(docker container ls --quiet --filter "label=com.docker.compose.project=$1" --filter status=running)" ]]
}

remove_project_resources() {
	local project="$1" resource
	while IFS= read -r resource; do
		[[ -n "$resource" ]] && docker container rm "$resource" >/dev/null
	done < <(docker container ls -aq --filter "label=com.docker.compose.project=$project")
	while IFS= read -r resource; do
		[[ -n "$resource" ]] && docker network rm "$resource" >/dev/null
	done < <(docker network ls -q --filter "label=com.docker.compose.project=$project")
	while IFS= read -r resource; do
		[[ -n "$resource" ]] && docker volume rm "$resource" >/dev/null
	done < <(docker volume ls -q --filter "label=com.docker.compose.project=$project")
}

prune_unused_images() {
	docker image prune --all --force >/dev/null
}

remove_state_directory() {
	local directory="${TOPIC2HTML_CONFORMANCE_DIR:-}"
	if [[ "$directory" == "$root_dir"/.topic2html-conformance.* ]] && [[ -d "$directory" ]]; then
		rm -rf "$directory"
	fi
}

cleanup_current() {
	local allow_current_stop="${1:-0}" project="${TOPIC2HTML_CONFORMANCE_PROJECT:-}" resource
	if ! is_runner_project "$project"; then
		echo "isolated conformance state has an invalid project identifier" >&2
		return 1
	fi
	if project_has_running_containers "$project"; then
		if [[ "$allow_current_stop" != "1" ]]; then
			echo "refusing to remove running isolated conformance project: $project" >&2
			return 1
		fi
		while IFS= read -r resource; do
			[[ -n "$resource" ]] && docker container stop "$resource" >/dev/null
		done < <(docker container ls -q --filter "label=com.docker.compose.project=$project" --filter status=running)
	fi
	remove_project_resources "$project"
	prune_unused_images
	rm -f "$state_file"
	remove_state_directory
	active=0
}

cleanup_on_failure() {
	local status="$?"
	trap - EXIT INT TERM
	if [[ "$active" -eq 1 ]]; then cleanup_current 1 || true; fi
	exit "$status"
}

assert_isolation() {
	local broker_network broker_egress_network egress_network broker_container proxy_container backend_container tls_init_container broker_volume_init_container container mounts networks
	broker_network="$(docker network ls --filter "label=com.docker.compose.project=${TOPIC2HTML_CONFORMANCE_PROJECT}" --filter 'label=com.docker.compose.network=broker' --format '{{.ID}}')"
	broker_egress_network="$(docker network ls --filter "label=com.docker.compose.project=${TOPIC2HTML_CONFORMANCE_PROJECT}" --filter 'label=com.docker.compose.network=broker-egress' --format '{{.ID}}')"
	egress_network="$(docker network ls --filter "label=com.docker.compose.project=${TOPIC2HTML_CONFORMANCE_PROJECT}" --filter 'label=com.docker.compose.network=egress' --format '{{.ID}}')"
	broker_container="$(compose ps -q broker)"
	proxy_container="$(compose ps -q codex-egress-proxy)"
	backend_container="$(compose ps -q backend)"
	tls_init_container="$(compose ps -aq tls-init)"
	broker_volume_init_container="$(compose ps -aq broker-volume-init)"
	if [[ -z "$broker_network" || -z "$broker_egress_network" || -z "$egress_network" || -z "$broker_container" || -z "$proxy_container" || -z "$backend_container" || -z "$tls_init_container" || -z "$broker_volume_init_container" ]]; then echo "conformance service discovery failed" >&2; return 1; fi
	if docker inspect "$broker_network" --format '{{.Internal}}' | grep -qx true; then :; else echo "broker network is not internal" >&2; return 1; fi
	if docker inspect "$broker_egress_network" --format '{{.Internal}}' | grep -qx true; then :; else echo "broker egress network is not internal" >&2; return 1; fi
	if docker inspect "$egress_network" --format '{{.Internal}}' | grep -qx false; then :; else echo "proxy egress network must be externally reachable" >&2; return 1; fi
	if docker inspect "$broker_container" --format '{{json .NetworkSettings.Ports}}' | grep -qx '{}'; then :; else echo "broker port is exposed" >&2; return 1; fi
	if docker inspect "$proxy_container" --format '{{json .NetworkSettings.Ports}}' | grep -qx '{}'; then :; else echo "proxy port is exposed" >&2; return 1; fi
	if docker inspect "$backend_container" --format '{{json .NetworkSettings.Networks}}' | grep -Fq 'broker'; then :; else echo "browser-facing Backend cannot reach the broker network" >&2; return 1; fi
	if [[ "$(docker inspect "$tls_init_container" --format '{{.State.ExitCode}}')" != "0" ]]; then echo "TLS initializer did not complete successfully" >&2; return 1; fi
	if [[ "$(docker inspect "$broker_volume_init_container" --format '{{.State.ExitCode}}')" != "0" ]]; then echo "broker credential-volume initializer did not complete successfully" >&2; return 1; fi
	if [[ "$(docker inspect "$tls_init_container" --format '{{.HostConfig.NetworkMode}}')" != "none" ]]; then echo "TLS initializer must not have a network" >&2; return 1; fi
	if [[ "$(docker inspect "$broker_volume_init_container" --format '{{.HostConfig.NetworkMode}}')" != "none" ]]; then echo "broker credential-volume initializer must not have a network" >&2; return 1; fi
	if ! docker inspect "$backend_container" --format '{{json .Mounts}}' | grep -Fq 'conformance-backend-tls'; then echo "backend TLS volume is missing" >&2; return 1; fi
	if ! docker inspect "$broker_container" --format '{{json .Mounts}}' | grep -Fq 'conformance-broker-tls'; then echo "broker TLS volume is missing" >&2; return 1; fi
	for container in $(compose ps -q); do
		mounts="$(docker inspect "$container" --format '{{json .Mounts}}')"
		networks="$(docker inspect "$container" --format '{{json .NetworkSettings.Networks}}')"
		if [[ "$container" == "$broker_container" ]]; then
			grep -Fq 'conformance-codex-credential' <<<"$mounts" || { echo "broker credential volume is missing" >&2; return 1; }
			grep -Fq 'broker-egress' <<<"$networks" || { echo "broker cannot reach its fixed proxy network" >&2; return 1; }
			if grep -Fq '_egress"' <<<"$networks"; then echo "broker has direct external egress" >&2; return 1; fi
		elif [[ "$container" == "$proxy_container" ]]; then
			grep -Fq 'broker-egress' <<<"$networks" || { echo "proxy is outside broker egress network" >&2; return 1; }
			grep -Fq '_egress"' <<<"$networks" || { echo "proxy cannot reach external network" >&2; return 1; }
		elif grep -Fq 'conformance-codex-credential' <<<"$mounts"; then
			echo "non-broker container mounted the credential volume" >&2; return 1
		elif grep -Fq 'broker-egress\|"egress"' <<<"$networks"; then
			echo "non-broker component can reach the proxy network" >&2; return 1
		fi
		if [[ "$container" != "$backend_container" ]] && grep -Fq 'conformance-backend-tls' <<<"$mounts"; then echo "non-backend container mounted Backend TLS volume" >&2; return 1; fi
		if [[ "$container" != "$broker_container" ]] && grep -Fq 'conformance-broker-tls' <<<"$mounts"; then echo "non-broker container mounted broker TLS volume" >&2; return 1; fi
	done
	if [[ "$(docker inspect "$broker_container" --format '{{.Config.User}}')" != "broker:broker" ]]; then echo "broker process is not configured as non-root" >&2; return 1; fi
}

wait_for_ui() {
	local endpoint="$TOPIC2HTML_CONFORMANCE_ORIGIN/admin/auth/session"
	for _ in {1..90}; do
		if curl --fail --silent --show-error --insecure "$endpoint" >/dev/null 2>&1; then return; fi
		sleep 1
	done
	echo "HTTPS management UI did not become ready" >&2
	return 1
}

assert_origin_and_google_redirect() {
	local headers expected
	headers="$(mktemp "${TMPDIR:-/tmp}/topic2html-conformance-headers.XXXXXX")"
	chmod 0600 "$headers"
	curl --insecure --silent --show-error --output /dev/null --dump-header "$headers" \
		--request POST --header "Origin: $TOPIC2HTML_CONFORMANCE_ORIGIN" \
		--header 'Content-Type: application/x-www-form-urlencoded' --data 'return_path=/admin' \
		"$TOPIC2HTML_CONFORMANCE_ORIGIN/admin/auth/google/start" >/dev/null
	expected="redirect_uri=https%3A%2F%2Flocalhost%3A${TOPIC2HTML_CONFORMANCE_PORT}%2Fauth%2Fgoogle%2Fcallback"
	if ! grep -Fqi "$expected" "$headers"; then
		rm -f "$headers"
		echo "Google redirect URI is not the HTTPS localhost management origin" >&2
		return 1
	fi
	rm -f "$headers"
}

assert_admin_directory_redirect() {
	local headers location status
	headers="$(mktemp "${TMPDIR:-/tmp}/topic2html-conformance-admin-headers.XXXXXX")"
	chmod 0600 "$headers"
	status="$(curl --insecure --silent --show-error --output /dev/null --dump-header "$headers" --write-out '%{http_code}' \
		--header "Host: localhost:${TOPIC2HTML_CONFORMANCE_PORT}" \
		"${TOPIC2HTML_CONFORMANCE_ORIGIN}/admin")"
	location="$(awk 'tolower($1) == "location:" { sub(/^[^:]*:[[:space:]]*/, ""); sub(/\r$/, ""); print; exit }' "$headers")"
	if [[ -z "$location" ]]; then
		cat "$headers" >&2
		echo "management /admin directory redirect did not return Location (status ${status})" >&2
		rm -f "$headers"
		return 1
	fi
	rm -f "$headers"
	if [[ "$location" == *:8443/* ]]; then
		echo "management /admin directory redirect leaked the internal Backend port" >&2
		return 1
	fi
	if [[ "$location" != "/admin/" ]]; then
		echo "management /admin directory redirect must be the relative URI /admin/" >&2
		return 1
	fi
}

assert_spa_route() {
	local path="$1" body status
	body="$(mktemp "${TMPDIR:-/tmp}/topic2html-conformance-spa.XXXXXX")"
	chmod 0600 "$body"
	status="$(curl --insecure --silent --show-error --output "$body" --write-out '%{http_code}' "${TOPIC2HTML_CONFORMANCE_ORIGIN}${path}")"
	if [[ "$status" != "200" ]] || ! grep -Fq '<div id="root"></div>' "$body"; then
		rm -f "$body"
		echo "management SPA route ${path} was not served by the Backend" >&2
		return 1
	fi
	rm -f "$body"
}

assert_backend_operation() {
	local method="$1" path="$2" expected_status="$3" expected_body="${4:-}" body status
	body="$(mktemp "${TMPDIR:-/tmp}/topic2html-conformance-operation.XXXXXX")"
	chmod 0600 "$body"
	if [[ "$method" == "POST" ]]; then
		status="$(curl --insecure --silent --show-error --output "$body" --write-out '%{http_code}' \
			--request "$method" --header "Origin: $TOPIC2HTML_CONFORMANCE_ORIGIN" \
			--header 'Content-Type: application/json' --data '{}' \
			"${TOPIC2HTML_CONFORMANCE_ORIGIN}${path}")"
	elif [[ "$method" == "HEAD" ]]; then
		status="$(curl --insecure --silent --show-error --head --output "$body" --write-out '%{http_code}' \
			--header "Origin: $TOPIC2HTML_CONFORMANCE_ORIGIN" \
			"${TOPIC2HTML_CONFORMANCE_ORIGIN}${path}")"
	else
		status="$(curl --insecure --silent --show-error --output "$body" --write-out '%{http_code}' \
			--request "$method" --header "Origin: $TOPIC2HTML_CONFORMANCE_ORIGIN" \
			"${TOPIC2HTML_CONFORMANCE_ORIGIN}${path}")"
	fi
	if [[ "$status" != "$expected_status" ]] || { [[ -n "$expected_body" ]] && ! grep -Fq "$expected_body" "$body"; }; then
		rm -f "$body"
		echo "Backend operation ${method} ${path} did not reach its expected handler" >&2
		return 1
	fi
	rm -f "$body"
}

assert_backend_callback() {
	local headers location
	headers="$(mktemp "${TMPDIR:-/tmp}/topic2html-conformance-callback.XXXXXX")"
	chmod 0600 "$headers"
	curl --insecure --silent --show-error --output /dev/null --dump-header "$headers" \
		"${TOPIC2HTML_CONFORMANCE_ORIGIN}/auth/google/callback"
	location="$(awk 'tolower($1) == "location:" { sub(/^[^:]*:[[:space:]]*/, ""); sub(/\r$/, ""); print; exit }' "$headers")"
	rm -f "$headers"
	if [[ "$location" != "/admin/login?reason=failed" ]]; then
		echo "Google OAuth callback did not reach the Backend" >&2
		return 1
	fi
}

assert_trusted_app_boundary() {
	local attempt_id="00000000-0000-4000-8000-000000000000"
	assert_spa_route /admin/
	assert_spa_route /admin/login
	assert_spa_route /admin/not-an-api
	assert_spa_route /admin/codex-authentication/not-an-operation
	assert_backend_operation GET /admin/auth/session 200 '"authenticated":false'
	assert_backend_operation POST /admin/auth/logout 200 '"authenticated":false'
	assert_backend_operation GET /admin/codex-authentication 401 '"authentication_required"'
	assert_backend_operation HEAD /admin/codex-authentication 401
	assert_backend_operation POST /admin/codex-authentication/device-authentications 401 '"authentication_required"'
	assert_backend_operation GET "/admin/codex-authentication/device-authentications/${attempt_id}" 401 '"authentication_required"'
	assert_backend_operation HEAD "/admin/codex-authentication/device-authentications/${attempt_id}" 401
	assert_backend_operation DELETE "/admin/codex-authentication/device-authentications/${attempt_id}" 401 '"authentication_required"'
	assert_backend_operation POST /admin/generation-requests 401 '"authentication_required"'
	assert_backend_callback
}

assert_fresh_unauthenticated() {
	if docker exec "${TOPIC2HTML_CONFORMANCE_PROJECT}-broker-1" /usr/local/bin/codex login status >/dev/null 2>&1; then
		echo "fresh credential volume unexpectedly has an authenticated Codex login" >&2
		return 1
	fi
}

dry_run() {
	local directory
	directory="$(mktemp -d "$docker_mount_tmp_root/topic2html-codex-conformance.XXXXXX")"
	trap 'rm -rf "$directory"' RETURN
	TOPIC2HTML_CONFORMANCE_DIR="$directory"
	TOPIC2HTML_CONFORMANCE_PROJECT="topic2html-conformance-dryrun"
	TOPIC2HTML_CONFORMANCE_ORIGIN="$conformance_origin"
	TOPIC2HTML_CONFORMANCE_PORT="$conformance_port"
	TOPIC2HTML_GOOGLE_CLIENT_ID="dryrun-client-id"
	TOPIC2HTML_GOOGLE_CLIENT_SECRET="dryrun-client-secret"
	TOPIC2HTML_ALLOWED_EMAIL="admin@example.test"
	write_runtime_environment "$directory"
	compose config --quiet
	if rg -q '^[[:space:]]*frontend:' "$root_dir/docker-compose.conformance.yml" || rg -q 'nginx' "$root_dir/docker-compose.conformance.yml" "$root_dir/docker-compose.production.yml" "$root_dir/docker/backend/Dockerfile"; then
		echo "trusted application delivery must not use an Nginx container" >&2
		exit 1
	fi
	rg -Fq 'TOPIC2HTML_STATIC_ASSET_DIRECTORY: /srv/topic2html/admin' "$root_dir/docker-compose.conformance.yml"
	rg -Fq 'TOPIC2HTML_TLS_CERTIFICATE_REF: /run/conformance-tls/trusted-app-cert.pem' "$root_dir/docker-compose.conformance.yml"
	rg -Fq 'TOPIC2HTML_TLS_PRIVATE_KEY_REF: /run/conformance-tls/trusted-app-key.pem' "$root_dir/docker-compose.conformance.yml"
	rg -Fq 'HTTP_PROXY=http://codex-egress-proxy:8080' "$root_dir/backend/cmd/codex-broker/main.go"
	rg -Fq 'HTTPS_PROXY=http://codex-egress-proxy:8080' "$root_dir/backend/cmd/codex-broker/main.go"
	rg -Fq 'allowedHost   = "auth.openai.com"' "$root_dir/backend/cmd/codex-egress-proxy/main.go"
	if awk '/^  broker:$/ { inside = 1; next } inside && /^  [[:alnum:]_-]+:$/ { exit } inside && /^[[:space:]]+ports:$/ { found = 1 } END { exit !found }' "$root_dir/docker-compose.conformance.yml"; then
		echo "broker port declaration is invalid" >&2
		exit 1
	fi
	if rg -q '/run/secrets|^[[:space:]]*secrets:|^[[:space:]]*configs:' "$root_dir/docker-compose.conformance.yml"; then
		echo "conformance runtime must not use host-backed Compose secrets or configs" >&2
		exit 1
	fi
	echo "isolated HTTPS conformance configuration check passed"
}

start() {
	if [[ -e "$state_file" ]]; then echo "An isolated Codex conformance environment is already recorded" >&2; exit 1; fi
	assert_conformance_port_available
	require_google_configuration
	native_gate
	TOPIC2HTML_CONFORMANCE_DIR="$(mktemp -d "$docker_mount_tmp_root/.topic2html-conformance.XXXXXX")"
	TOPIC2HTML_CONFORMANCE_PROJECT="topic2html-conformance-$$"
	TOPIC2HTML_CONFORMANCE_PORT="$conformance_port"
	TOPIC2HTML_CONFORMANCE_ORIGIN="$conformance_origin"
	active=1
	trap cleanup_on_failure EXIT INT TERM
	write_runtime_environment "$TOPIC2HTML_CONFORMANCE_DIR"
	write_state
	if ! compose up --build --detach >"$TOPIC2HTML_CONFORMANCE_DIR/compose.log" 2>&1; then
		# 起動前なのでcredentialは存在せず、composeの安全な失敗理由だけを返す。
		tail -n 80 "$TOPIC2HTML_CONFORMANCE_DIR/compose.log" >&2
		compose logs --no-color --tail 60 >&2 || true
		cleanup_current 1
		echo "isolated conformance environment failed to start" >&2
		return 1
	fi
	if ! wait_for_ui || ! assert_isolation || ! assert_origin_and_google_redirect || ! assert_admin_directory_redirect || ! assert_trusted_app_boundary || ! assert_fresh_unauthenticated || ! assert_no_host_tls_material; then
		cleanup_current 1
		echo "isolated conformance environment failed its safety assertions" >&2
		return 1
	fi
	trap - EXIT INT TERM
	active=0
	echo "Management UI is ready at ${TOPIC2HTML_CONFORMANCE_ORIGIN}"
	echo "Google OAuth redirect URI: ${TOPIC2HTML_CONFORMANCE_ORIGIN}/auth/google/callback"
	echo "Complete one UI conformance flow: Google管理ログイン、Codex認証開始、表示されたdevice authorizationの完了、ready確認、最小題材の生成。"
}

status() {
	load_state
	assert_isolation
	wait_for_ui
	assert_origin_and_google_redirect
	assert_admin_directory_redirect
	assert_trusted_app_boundary
	echo "isolated HTTPS conformance environment is running"
}

cleanup() {
	if [[ ! -r "$state_file" ]]; then return; fi
	load_state
	# stateで特定できた自分自身の隔離projectだけは、明示的なcleanupで停止して破棄する。
	# 他の隔離projectの状態に関係なく、Ctrl-Cした自身のprojectだけを破棄する。
	cleanup_current 1
	echo "isolated conformance environment and temporary credential volume were removed"
}

case "${1:-dry-run}" in
	dry-run) native_gate; dry_run ;;
	start) start ;;
	status) status ;;
	cleanup) cleanup ;;
	*) echo "usage: $0 {dry-run|start|status|cleanup}" >&2; exit 2 ;;
esac
