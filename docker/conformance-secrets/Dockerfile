FROM --platform=linux/arm64 alpine:3.21@sha256:1832327faf048390adc33852575d37c7ba155e064a339e78b9bd81983a8c7a00

RUN apk add --no-cache openssl
COPY scripts/generate-conformance-tls.sh /usr/local/bin/generate-conformance-tls
RUN chmod 0555 /usr/local/bin/generate-conformance-tls

ENTRYPOINT ["/usr/local/bin/generate-conformance-tls"]
