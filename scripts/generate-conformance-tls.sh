#!/bin/sh
set -eu

backend_dir=/out/backend
broker_dir=/out/broker

umask 077
mkdir -p "$backend_dir" "$broker_dir"

openssl req -x509 -newkey rsa:2048 -sha256 -nodes -days 1 \
	-subj "/CN=localhost" -addext "subjectAltName=DNS:localhost,IP:127.0.0.1" \
	-keyout "$backend_dir/trusted-app-key.pem" -out "$backend_dir/trusted-app-cert.pem" >/dev/null 2>&1

openssl req -x509 -newkey rsa:2048 -sha256 -nodes -days 1 \
	-subj "/CN=topic2html-conformance-broker-ca" \
	-keyout "$broker_dir/broker-server-ca-key.pem" -out "$backend_dir/broker-server-ca.pem" >/dev/null 2>&1
openssl req -newkey rsa:2048 -sha256 -nodes -subj "/CN=topic2html-broker" \
	-addext "subjectAltName=DNS:topic2html-broker" \
	-keyout "$broker_dir/broker-server-key.pem" -out "$broker_dir/broker-server.csr" >/dev/null 2>&1
openssl x509 -req -sha256 -days 1 -in "$broker_dir/broker-server.csr" \
	-CA "$backend_dir/broker-server-ca.pem" -CAkey "$broker_dir/broker-server-ca-key.pem" \
	-CAcreateserial -copy_extensions copy -out "$broker_dir/broker-server-cert.pem" >/dev/null 2>&1

openssl req -x509 -newkey rsa:2048 -sha256 -nodes -days 1 \
	-subj "/CN=topic2html-conformance-backend-ca" \
	-keyout "$backend_dir/backend-client-ca-key.pem" -out "$broker_dir/backend-client-ca.pem" >/dev/null 2>&1
openssl req -newkey rsa:2048 -sha256 -nodes -subj "/CN=topic2html-backend" \
	-addext "subjectAltName=DNS:topic2html-backend" \
	-keyout "$backend_dir/backend-client-key.pem" -out "$backend_dir/backend-client.csr" >/dev/null 2>&1
openssl x509 -req -sha256 -days 1 -in "$backend_dir/backend-client.csr" \
	-CA "$broker_dir/backend-client-ca.pem" -CAkey "$backend_dir/backend-client-ca-key.pem" \
	-CAcreateserial -copy_extensions copy -out "$backend_dir/backend-client-cert.pem" >/dev/null 2>&1

rm -f "$backend_dir/backend-client-ca-key.pem" "$backend_dir/backend-client.csr" "$backend_dir/backend-client-ca.srl" \
	"$broker_dir/broker-server-ca-key.pem" "$broker_dir/broker-server.csr" "$broker_dir/broker-server-ca.srl"
chmod 0444 "$backend_dir"/*.pem "$broker_dir"/*.pem
