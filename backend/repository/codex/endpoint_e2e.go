//go:build e2e

package codex

import (
	"errors"
	"net"
	"strings"
)

// InternalTCPEndpoint はE2Eの同一host test doubleだけにloopback TCPを許可する。
// production buildではendpoint.goがDocker内部DNSだけを許可する。
func InternalTCPEndpoint(value string) (string, error) {
	host, port, err := net.SplitHostPort(strings.TrimSpace(value))
	if err != nil || host != "127.0.0.1" || port == "" {
		return "", errors.New("E2E broker endpoint must be loopback TCP")
	}

	return net.JoinHostPort(host, port), nil
}
