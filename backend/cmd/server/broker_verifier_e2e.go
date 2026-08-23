//go:build e2e

package main

import "context"

import "github.com/yukihito-jokyu/topic2html/backend/repository/codex"

func brokerVerifier() func(context.Context, codex.ClientConfig) error {
	return func(context.Context, codex.ClientConfig) error { return nil }
}
