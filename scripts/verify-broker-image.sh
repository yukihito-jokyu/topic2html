#!/usr/bin/env bash
set -euo pipefail

root_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
readonly root_dir
image="topic2html-broker-cli-verify:arm64"

assert_arm64() {
	local value="$1"
	case "$value" in
		arm64|aarch64) ;;
		*)
			echo "native linux/arm64 verification is required, got: $value" >&2
			exit 1
			;;
	esac
}

build_image() {
	docker build \
		--platform linux/arm64 \
		--build-arg TARGETOS=linux \
		--build-arg TARGETARCH=arm64 \
		--tag "$image" \
		--file "$root_dir/docker/broker/Dockerfile" \
		"$root_dir"
}

assert_build_fails() {
	local description="$1"
	local dockerfile="$2"
	if docker build \
		--platform linux/arm64 \
		--build-arg TARGETOS=linux \
		--build-arg TARGETARCH=arm64 \
		--target codex-cli \
		--file "$dockerfile" \
		"$root_dir"; then
		echo "$description unexpectedly built" >&2
		exit 1
	fi
}

# Apple Silicon host, selected Docker Server, and a Linux container must all be native arm64.
assert_arm64 "$(uname -m)"
assert_arm64 "$(docker version --format '{{.Server.Arch}}')"
assert_arm64 "$(docker run --rm --platform linux/arm64 alpine:3.21 uname -m)"

build_image

[[ "$(docker image inspect --format '{{.Config.User}}' "$image")" == "broker:broker" ]]
docker run --rm --platform linux/arm64 --entrypoint /usr/local/bin/codex "$image" --version | grep -F "0.149.0"
docker run --rm --platform linux/arm64 --entrypoint /usr/local/bin/codex "$image" app-server --stdio </dev/null >/dev/null

if docker build --platform linux/arm64 --build-arg TARGETOS=linux --build-arg TARGETARCH=unsupported --target runtime --file "$root_dir/docker/broker/Dockerfile" "$root_dir"; then
	echo "unsupported architecture unexpectedly built" >&2
	exit 1
fi

if docker build --platform linux/arm64 --build-arg TARGETOS=darwin --build-arg TARGETARCH=arm64 --target runtime --file "$root_dir/docker/broker/Dockerfile" "$root_dir"; then
	echo "unsupported operating system unexpectedly built" >&2
	exit 1
fi

negative_dir="$(mktemp -d "${TMPDIR:-/tmp}/topic2html-broker-dockerfiles.XXXXXX")"
trap 'rm -rf "$negative_dir"' EXIT

sed 's/1cc3eb4c2fbab048c8afae0bebb1e54745f88d91e5249a448765d34a2a2ba9bb/0000000000000000000000000000000000000000000000000000000000000000/' \
	"$root_dir/docker/broker/Dockerfile" >"$negative_dir/checksum-mismatch.Dockerfile"
assert_build_fails "checksum mismatch" "$negative_dir/checksum-mismatch.Dockerfile"

sed 's/grep -F "0.149.0"/grep -F "0.0.0"/' \
	"$root_dir/docker/broker/Dockerfile" >"$negative_dir/version-mismatch.Dockerfile"
assert_build_fails "version mismatch" "$negative_dir/version-mismatch.Dockerfile"

sed 's/tar -xzf codex.tar.gz;/tar -xzf codex.tar.gz; rm -f "$artifact_name";/' \
	"$root_dir/docker/broker/Dockerfile" >"$negative_dir/missing-cli.Dockerfile"
assert_build_fails "missing CLI" "$negative_dir/missing-cli.Dockerfile"

sed 's/tar -xzf codex.tar.gz;/tar -xzf codex.tar.gz; chmod 0644 "$artifact_name";/' \
	"$root_dir/docker/broker/Dockerfile" >"$negative_dir/non-executable-cli.Dockerfile"
assert_build_fails "non-executable CLI" "$negative_dir/non-executable-cli.Dockerfile"
