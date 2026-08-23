# syntax=docker/dockerfile:1.7

ARG TARGETOS
ARG TARGETARCH

FROM --platform=linux/arm64 golang:1.26.5-alpine@sha256:787328cefd7937073af18fc4b3a725f47e011ffdde9c2908239a25cae6b2f02b AS build
ARG TARGETOS
ARG TARGETARCH
RUN test "$TARGETOS" = "linux" && test "$TARGETARCH" = "arm64"
WORKDIR /src/backend
COPY backend/go.mod backend/go.sum ./
RUN go mod download
COPY backend/ ./
RUN CGO_ENABLED=0 go build -trimpath -o /out/topic2html-broker ./cmd/codex-broker && \
	CGO_ENABLED=0 go build -trimpath -o /out/topic2html-egress-proxy ./cmd/codex-egress-proxy

FROM build AS codex-cli
RUN set -eux; \
	artifact_url="https://github.com/openai/codex/releases/download/rust-v0.149.0/codex-aarch64-unknown-linux-musl.tar.gz"; \
	artifact_name="codex-aarch64-unknown-linux-musl"; \
	artifact_sha256="1cc3eb4c2fbab048c8afae0bebb1e54745f88d91e5249a448765d34a2a2ba9bb"; \
	apk add --no-cache curl tar; \
	mkdir -p /tmp/codex /out; \
	curl --fail --location --show-error --silent "$artifact_url" --output /tmp/codex/codex.tar.gz; \
	cd /tmp/codex; \
	echo "$artifact_sha256  codex.tar.gz" | sha256sum -c -; \
	tar -xzf codex.tar.gz; \
	test -x "$artifact_name"; \
	install -o root -g root -m 0555 "$artifact_name" /out/codex; \
	/out/codex --version | grep -F "0.149.0"

FROM --platform=linux/arm64 alpine:3.21@sha256:1832327faf048390adc33852575d37c7ba155e064a339e78b9bd81983a8c7a00 AS runtime
ARG TARGETOS
ARG TARGETARCH
RUN test "$TARGETOS" = "linux" && test "$TARGETARCH" = "arm64"
RUN addgroup -S broker && adduser -S broker -G broker && mkdir -p /var/lib/topic2html/codex /var/lib/topic2html/work && chown -R broker:broker /var/lib/topic2html && chmod 0700 /var/lib/topic2html/codex /var/lib/topic2html/work
COPY --from=build --chown=root:root /out/topic2html-broker /usr/local/bin/topic2html-broker
COPY --from=build --chown=root:root /out/topic2html-egress-proxy /usr/local/bin/topic2html-egress-proxy
COPY --from=codex-cli --chown=root:root /out/codex /usr/local/bin/codex
RUN chmod 0555 /usr/local/bin/topic2html-broker /usr/local/bin/topic2html-egress-proxy /usr/local/bin/codex
USER broker:broker
ENTRYPOINT ["/usr/local/bin/topic2html-broker"]
