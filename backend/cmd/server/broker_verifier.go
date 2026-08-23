//go:build !e2e

package main

import (
	"context"
	"crypto/tls"
	"errors"
	"net"

	"github.com/yukihito-jokyu/topic2html/backend/repository/codex"
)

var dialBroker = defaultDialBroker

func defaultDialBroker(ctx context.Context, endpoint string, config *tls.Config) (net.Conn, error) {
	return (&tls.Dialer{NetDialer: &net.Dialer{}, Config: config}).DialContext(ctx, "tcp", endpoint)
}

func brokerVerifier() func(context.Context, codex.ClientConfig) error {
	return verifyBrokerEndpoint
}

func verifyBrokerEndpoint(ctx context.Context, configuration codex.ClientConfig) error {
	broker, err := codex.NewClient(configuration)
	if err != nil {
		return err
	}
	connection, err := dialBroker(ctx, broker.Endpoint(), broker.TLSConfig())
	if err != nil {
		return errors.New("broker mTLS verification failed")
	}

	return connection.Close()
}
