//go:build !e2e

package codex

import (
	"errors"
	"net"
	"strings"
)

// InternalTCPEndpoint はDocker内部networkで解決されるDNS endpointだけを受け付ける。
func InternalTCPEndpoint(value string) (string, error) {
	host, port, err := net.SplitHostPort(strings.TrimSpace(value))
	if err != nil || host == "" || port == "" || net.ParseIP(host) != nil || strings.EqualFold(host, "localhost") {
		return "", errors.New("broker endpoint must be an internal DNS TCP endpoint")
	}
	for _, label := range strings.Split(host, ".") {
		if label == "" {
			return "", errors.New("broker endpoint must be an internal DNS TCP endpoint")
		}
	}

	return net.JoinHostPort(host, port), nil
}
