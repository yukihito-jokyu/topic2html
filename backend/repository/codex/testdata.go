package codex

import _ "embed"

//go:embed testdata/client.pem
var codexClientCertificate []byte

//go:embed testdata/server.pem
var codexServerCertificate []byte
