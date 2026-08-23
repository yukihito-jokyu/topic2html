package main

import (
	"context"

	"github.com/yukihito-jokyu/topic2html/backend/repository/codex"
	usecaseauth "github.com/yukihito-jokyu/topic2html/backend/usecase/auth"
)

type codexAuthenticationClient interface {
	AuthenticationStatus(context.Context) codex.AuthenticationStatus
	StartAuthentication(context.Context, string) (codex.DeviceAuthorization, codex.AuthenticationStatus, bool)
	AuthenticationAttempt(context.Context, string) (codex.AuthenticationStatus, bool)
	CancelAuthentication(context.Context, string) (codex.AuthenticationStatus, bool)
	ReconcileAuthentication(context.Context) []codex.TerminalAuthenticationEvent
	AcknowledgeAuthentication(context.Context, string, string) bool
}

type codexAuthenticationAdapter struct{ client codexAuthenticationClient }

func (a codexAuthenticationAdapter) AuthenticationStatus(ctx context.Context) usecaseauth.CodexAuthenticationStatus {
	return authenticationStatus(a.client.AuthenticationStatus(ctx))
}
func (a codexAuthenticationAdapter) StartAuthentication(ctx context.Context, id string) (usecaseauth.DeviceAuthorization, usecaseauth.CodexAuthenticationStatus, bool) {
	authorization, status, ok := a.client.StartAuthentication(ctx, id)
	return usecaseauth.DeviceAuthorization{VerificationURL: authorization.VerificationURL, UserCode: authorization.UserCode, ExpiresAt: authorization.ExpiresAt, PollAfter: authorization.PollAfter}, authenticationStatus(status), ok
}
func (a codexAuthenticationAdapter) AuthenticationAttempt(ctx context.Context, id string) (usecaseauth.CodexAuthenticationStatus, bool) {
	status, ok := a.client.AuthenticationAttempt(ctx, id)
	return authenticationStatus(status), ok
}
func (a codexAuthenticationAdapter) CancelAuthentication(ctx context.Context, id string) (usecaseauth.CodexAuthenticationStatus, bool) {
	status, ok := a.client.CancelAuthentication(ctx, id)
	return authenticationStatus(status), ok
}
func (a codexAuthenticationAdapter) ReconcileAuthentication(ctx context.Context) []usecaseauth.TerminalAuthenticationEvent {
	events := a.client.ReconcileAuthentication(ctx)
	result := make([]usecaseauth.TerminalAuthenticationEvent, 0, len(events))
	for _, event := range events {
		result = append(result, usecaseauth.TerminalAuthenticationEvent{AttemptID: event.AttemptID, EventCode: event.EventCode, SafeClassification: event.SafeClassification, OccurredAt: event.OccurredAt})
	}
	return result
}
func (a codexAuthenticationAdapter) AcknowledgeAuthentication(ctx context.Context, id, event string) bool {
	return a.client.AcknowledgeAuthentication(ctx, id, event)
}
func authenticationStatus(status codex.AuthenticationStatus) usecaseauth.CodexAuthenticationStatus {
	return usecaseauth.CodexAuthenticationStatus{AttemptID: status.AttemptID, State: usecaseauth.CodexAuthenticationState(status.State), ChangedAt: status.ChangedAt}
}
