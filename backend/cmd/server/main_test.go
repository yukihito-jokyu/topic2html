//go:build !e2e

package main

import (
	"context"
	"errors"
	"net/http"
	"testing"

	"github.com/yukihito-jokyu/topic2html/backend/repository/codex"
)

func TestRunRejectsBrokerFailure(t *testing.T) {
	dependencies := productionDependencies()
	dependencies.verifyBroker = func(context.Context, codex.ClientConfig) error { return errors.New("unavailable") }
	if err := runWithDependencies(lookup(validEnvironment()), func(*http.Server) error { return nil }, dependencies); err == nil {
		t.Fatal("runWithDependencies() succeeded")
	}
}
