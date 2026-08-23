package ginadapter

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/gin-gonic/gin"
	"github.com/yukihito-jokyu/topic2html/backend/domain/auth"
	"github.com/yukihito-jokyu/topic2html/backend/observability"
	usecaseauth "github.com/yukihito-jokyu/topic2html/backend/usecase/auth"
)

const codexAttemptID = "11111111-1111-4111-8111-111111111111"

type codexHandlerSessionService struct {
	readDecision     usecaseauth.GuardDecision
	readErr          error
	mutationDecision usecaseauth.GuardDecision
	mutationErr      error
	mutationInput    usecaseauth.SessionInput
}

func (s *codexHandlerSessionService) Bootstrap(context.Context, string) (usecaseauth.SessionBootstrapOutput, error) {
	return usecaseauth.SessionBootstrapOutput{}, nil
}
func (s *codexHandlerSessionService) AuthorizeRead(context.Context, string) (usecaseauth.GuardDecision, error) {
	return s.readDecision, s.readErr
}
func (s *codexHandlerSessionService) AuthorizeMutation(_ context.Context, input usecaseauth.SessionInput) (usecaseauth.GuardDecision, error) {
	s.mutationInput = input
	return s.mutationDecision, s.mutationErr
}
func (*codexHandlerSessionService) Logout(context.Context, usecaseauth.SessionInput) (usecaseauth.GuardDecision, error) {
	return usecaseauth.GuardUnauthenticated, nil
}
func (*codexHandlerSessionService) RunAuthorizedAdminStateChange(context.Context, usecaseauth.SessionInput, usecaseauth.AdminStateChangeOperation) (usecaseauth.GuardDecision, error) {
	return usecaseauth.GuardUnauthenticated, nil
}

type codexHandlerBroker struct {
	status       usecaseauth.CodexAuthenticationStatus
	startAuth    usecaseauth.DeviceAuthorization
	startStatus  usecaseauth.CodexAuthenticationStatus
	startOK      bool
	attempt      usecaseauth.CodexAuthenticationStatus
	attemptOK    bool
	cancel       usecaseauth.CodexAuthenticationStatus
	cancelOK     bool
	reconcile    []usecaseauth.TerminalAuthenticationEvent
	acknowledged bool
}

func (b *codexHandlerBroker) AuthenticationStatus(context.Context) usecaseauth.CodexAuthenticationStatus {
	return b.status
}
func (b *codexHandlerBroker) StartAuthentication(_ context.Context, id string) (usecaseauth.DeviceAuthorization, usecaseauth.CodexAuthenticationStatus, bool) {
	status := b.startStatus
	if b.startOK && status.State == usecaseauth.CodexAuthenticationAuthenticating && status.AttemptID == "" {
		status.AttemptID = id
	}
	return b.startAuth, status, b.startOK
}

func TestCodexAuthenticationHandlerHeadUsesReadGuardWithoutBody(t *testing.T) {
	for _, testCase := range []struct {
		name   string
		path   string
		broker codexHandlerBroker
	}{
		{
			name: "status",
			path: "/admin/codex-authentication",
			broker: codexHandlerBroker{status: usecaseauth.CodexAuthenticationStatus{
				State: usecaseauth.CodexAuthenticationReady,
			}},
		},
		{
			name: "attempt",
			path: "/admin/codex-authentication/device-authentications/" + codexAttemptID,
			broker: codexHandlerBroker{
				attemptOK: true,
				attempt: usecaseauth.CodexAuthenticationStatus{
					AttemptID: codexAttemptID,
					State:     "completed",
				},
			},
		},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			session := codexHandlerSessionService{readDecision: usecaseauth.GuardAllowed}
			request := codexRequest(http.MethodHead, testCase.path)
			request.Header.Del("Origin")
			request.Header.Del("X-CSRF-Token")
			response := httptest.NewRecorder()
			broker := testCase.broker
			newCodexHandlerRouter(t, &session, &broker, nil).ServeHTTP(response, request)
			if response.Code != http.StatusOK || response.Body.Len() != 0 || response.Header().Get("Cache-Control") != "no-store" {
				t.Fatalf("status/body/cache = %d/%q/%q", response.Code, response.Body.String(), response.Header().Get("Cache-Control"))
			}
			if session.mutationInput.SessionReference != "" || session.mutationInput.CSRFToken != "" || len(session.mutationInput.Origins) != 0 {
				t.Fatalf("mutation input = %+v", session.mutationInput)
			}
		})
	}
}
func (b *codexHandlerBroker) AuthenticationAttempt(context.Context, string) (usecaseauth.CodexAuthenticationStatus, bool) {
	return b.attempt, b.attemptOK
}
func (b *codexHandlerBroker) CancelAuthentication(context.Context, string) (usecaseauth.CodexAuthenticationStatus, bool) {
	return b.cancel, b.cancelOK
}
func (b *codexHandlerBroker) ReconcileAuthentication(context.Context) []usecaseauth.TerminalAuthenticationEvent {
	return b.reconcile
}
func (b *codexHandlerBroker) AcknowledgeAuthentication(context.Context, string, string) bool {
	b.acknowledged = true
	return true
}

type codexHandlerAuditStore struct{ err error }

func (s codexHandlerAuditStore) RecordCodexAuthenticationAuditEvent(context.Context, auth.AuthenticationAuditEvent) (bool, error) {
	return true, s.err
}

func newCodexHandlerRouter(t *testing.T, session *codexHandlerSessionService, broker *codexHandlerBroker, auditErr error) *gin.Engine {
	t.Helper()
	service, err := usecaseauth.NewCodexAuthenticationService(broker, codexHandlerAuditStore{err: auditErr})
	if err != nil {
		t.Fatal(err)
	}
	return NewRouterWithGenerationAndCodexAuthentication(noOpOAuthService{}, session, nil, service, observability.NewDiscardLogger())
}

func codexRequest(method, path string) *http.Request {
	request := httptest.NewRequest(method, path, nil)
	request.AddCookie(&http.Cookie{Name: adminSessionCookie, Value: "session"})
	request.Header.Set("Origin", "https://admin.example.test")
	request.Header.Set("X-CSRF-Token", "csrf")
	return request
}

func TestCodexAuthenticationHandlerAuthorization(t *testing.T) {
	t.Parallel()
	for _, tt := range []struct {
		name     string
		method   string
		path     string
		session  codexHandlerSessionService
		wantCode int
		wantBody string
	}{
		{name: "status unavailable", method: http.MethodGet, path: "/admin/codex-authentication", session: codexHandlerSessionService{readErr: errors.New("db")}, wantCode: http.StatusServiceUnavailable, wantBody: "authentication_unavailable"},
		{name: "status anonymous", method: http.MethodGet, path: "/admin/codex-authentication", session: codexHandlerSessionService{readDecision: usecaseauth.GuardUnauthenticated}, wantCode: http.StatusUnauthorized, wantBody: "authentication_required"},
		{name: "attempt anonymous", method: http.MethodGet, path: "/admin/codex-authentication/device-authentications/" + codexAttemptID, session: codexHandlerSessionService{readDecision: usecaseauth.GuardUnauthenticated}, wantCode: http.StatusUnauthorized, wantBody: "authentication_required"},
		{name: "start unavailable", method: http.MethodPost, path: "/admin/codex-authentication/device-authentications", session: codexHandlerSessionService{mutationErr: errors.New("db")}, wantCode: http.StatusServiceUnavailable, wantBody: "authentication_unavailable"},
		{name: "start anonymous", method: http.MethodPost, path: "/admin/codex-authentication/device-authentications", session: codexHandlerSessionService{mutationDecision: usecaseauth.GuardUnauthenticated}, wantCode: http.StatusUnauthorized, wantBody: "authentication_required"},
		{name: "start forbidden", method: http.MethodPost, path: "/admin/codex-authentication/device-authentications", session: codexHandlerSessionService{mutationDecision: usecaseauth.GuardForbidden}, wantCode: http.StatusForbidden, wantBody: "forbidden"},
		{name: "cancel anonymous", method: http.MethodDelete, path: "/admin/codex-authentication/device-authentications/" + codexAttemptID, session: codexHandlerSessionService{mutationDecision: usecaseauth.GuardUnauthenticated}, wantCode: http.StatusUnauthorized, wantBody: "authentication_required"},
	} {
		t.Run(tt.name, func(t *testing.T) {
			response := httptest.NewRecorder()
			newCodexHandlerRouter(t, &tt.session, &codexHandlerBroker{}, nil).ServeHTTP(response, codexRequest(tt.method, tt.path))
			if response.Code != tt.wantCode || !strings.Contains(response.Body.String(), tt.wantBody) || response.Header().Get("Cache-Control") != "no-store" {
				t.Fatalf("status/body/cache = %d/%q/%q", response.Code, response.Body.String(), response.Header().Get("Cache-Control"))
			}
		})
	}
}

func TestCodexAuthenticationHandlerOperations(t *testing.T) {
	now := time.Date(2026, 8, 22, 0, 0, 0, 0, time.UTC)
	for _, tt := range []struct {
		name     string
		method   string
		path     string
		broker   codexHandlerBroker
		auditErr error
		wantCode int
		wantBody string
		wantAck  bool
	}{
		{name: "status authenticating exposes valid attempt", method: http.MethodGet, path: "/admin/codex-authentication", broker: codexHandlerBroker{status: usecaseauth.CodexAuthenticationStatus{State: usecaseauth.CodexAuthenticationAuthenticating, AttemptID: codexAttemptID, ChangedAt: now}}, wantCode: http.StatusOK, wantBody: `"attempt_id":"` + codexAttemptID + `"`},
		{name: "status hides malformed attempt and allows unavailable restart", method: http.MethodGet, path: "/admin/codex-authentication", broker: codexHandlerBroker{status: usecaseauth.CodexAuthenticationStatus{State: usecaseauth.CodexAuthenticationUnavailable, AttemptID: "secret", ChangedAt: now}}, wantCode: http.StatusOK, wantBody: `"can_start":true`},
		{name: "start audit unavailable", method: http.MethodPost, path: "/admin/codex-authentication/device-authentications", broker: codexHandlerBroker{}, auditErr: errors.New("db"), wantCode: http.StatusServiceUnavailable, wantBody: "codex_authentication_unavailable"},
		{name: "start broker unavailable", method: http.MethodPost, path: "/admin/codex-authentication/device-authentications", broker: codexHandlerBroker{startStatus: usecaseauth.CodexAuthenticationStatus{State: usecaseauth.CodexAuthenticationUnavailable}}, wantCode: http.StatusServiceUnavailable, wantBody: "codex_authentication_unavailable"},
		{name: "start authenticating conflict", method: http.MethodPost, path: "/admin/codex-authentication/device-authentications", broker: codexHandlerBroker{startStatus: usecaseauth.CodexAuthenticationStatus{State: usecaseauth.CodexAuthenticationAuthenticating}}, wantCode: http.StatusConflict, wantBody: "codex_authentication_in_progress"},
		{name: "start ready conflict", method: http.MethodPost, path: "/admin/codex-authentication/device-authentications", broker: codexHandlerBroker{startStatus: usecaseauth.CodexAuthenticationStatus{State: usecaseauth.CodexAuthenticationReady}}, wantCode: http.StatusConflict, wantBody: "codex_authentication_already_ready"},
		{
			name:   "start mismatched broker identifier is unavailable",
			method: http.MethodPost,
			path:   "/admin/codex-authentication/device-authentications",
			broker: codexHandlerBroker{
				startOK: true,
				startStatus: usecaseauth.CodexAuthenticationStatus{
					AttemptID: "22222222-2222-4222-8222-222222222222",
					State:     usecaseauth.CodexAuthenticationAuthenticating,
				},
				startAuth: usecaseauth.DeviceAuthorization{
					VerificationURL: "https://chatgpt.com/device",
					UserCode:        "CODE",
					ExpiresAt:       time.Now().UTC().Add(time.Hour),
					PollAfter:       5 * time.Second,
				},
			},
			wantCode: http.StatusServiceUnavailable,
			wantBody: "codex_authentication_unavailable",
		},
		{name: "start success", method: http.MethodPost, path: "/admin/codex-authentication/device-authentications", broker: codexHandlerBroker{startOK: true, startStatus: usecaseauth.CodexAuthenticationStatus{State: usecaseauth.CodexAuthenticationAuthenticating}, startAuth: usecaseauth.DeviceAuthorization{VerificationURL: "https://chatgpt.com/device", UserCode: "CODE", ExpiresAt: time.Now().UTC().Add(time.Hour), PollAfter: 5 * time.Second}}, wantCode: http.StatusCreated, wantBody: `"poll_after_seconds":5`},
		{name: "attempt malformed", method: http.MethodGet, path: "/admin/codex-authentication/device-authentications/nope", broker: codexHandlerBroker{}, wantCode: http.StatusNotFound, wantBody: "codex_authentication_attempt_not_found"},
		{name: "attempt missing", method: http.MethodGet, path: "/admin/codex-authentication/device-authentications/" + codexAttemptID, broker: codexHandlerBroker{}, wantCode: http.StatusNotFound, wantBody: "codex_authentication_attempt_not_found"},
		{name: "attempt success", method: http.MethodGet, path: "/admin/codex-authentication/device-authentications/" + codexAttemptID, broker: codexHandlerBroker{attemptOK: true, attempt: usecaseauth.CodexAuthenticationStatus{AttemptID: codexAttemptID, State: "completed", ChangedAt: now}}, wantCode: http.StatusOK, wantBody: `"state":"completed"`},
		{
			name:   "attempt malformed broker response is unavailable",
			method: http.MethodGet,
			path:   "/admin/codex-authentication/device-authentications/" + codexAttemptID,
			broker: codexHandlerBroker{
				attemptOK: true,
				attempt: usecaseauth.CodexAuthenticationStatus{
					AttemptID: codexAttemptID,
					State:     "unexpected",
				},
			},
			wantCode: http.StatusServiceUnavailable,
			wantBody: "codex_authentication_unavailable",
		},
		{name: "cancel malformed", method: http.MethodDelete, path: "/admin/codex-authentication/device-authentications/nope", broker: codexHandlerBroker{}, wantCode: http.StatusNotFound, wantBody: "codex_authentication_attempt_not_found"},
		{name: "cancel not cancellable", method: http.MethodDelete, path: "/admin/codex-authentication/device-authentications/" + codexAttemptID, broker: codexHandlerBroker{}, wantCode: http.StatusConflict, wantBody: "codex_authentication_not_cancellable"},
		{name: "cancel success reconciles", method: http.MethodDelete, path: "/admin/codex-authentication/device-authentications/" + codexAttemptID, broker: codexHandlerBroker{cancelOK: true, reconcile: []usecaseauth.TerminalAuthenticationEvent{{AttemptID: codexAttemptID, EventCode: "cancelled", SafeClassification: "cancelled", OccurredAt: now}}}, wantCode: http.StatusNoContent, wantAck: true},
	} {
		t.Run(tt.name, func(t *testing.T) {
			session := codexHandlerSessionService{readDecision: usecaseauth.GuardAllowed, mutationDecision: usecaseauth.GuardAllowed}
			broker := tt.broker
			response := httptest.NewRecorder()
			newCodexHandlerRouter(t, &session, &broker, tt.auditErr).ServeHTTP(response, codexRequest(tt.method, tt.path))
			if response.Code != tt.wantCode || !strings.Contains(response.Body.String(), tt.wantBody) {
				t.Fatalf("status/body = %d/%q", response.Code, response.Body.String())
			}
			if broker.acknowledged != tt.wantAck {
				t.Fatalf("acknowledged = %t, want %t", broker.acknowledged, tt.wantAck)
			}
			if tt.method != http.MethodGet && (session.mutationInput.SessionReference != "session" || session.mutationInput.CSRFToken != "csrf") {
				t.Fatalf("mutation input = %+v", session.mutationInput)
			}
		})
	}
}

func TestCodexAuthenticationHandlerOmitsAbsentDeviceUserCode(t *testing.T) {
	session := codexHandlerSessionService{
		readDecision:     usecaseauth.GuardAllowed,
		mutationDecision: usecaseauth.GuardAllowed,
	}
	broker := codexHandlerBroker{
		startOK: true,
		startStatus: usecaseauth.CodexAuthenticationStatus{
			State: usecaseauth.CodexAuthenticationAuthenticating,
		},
		startAuth: usecaseauth.DeviceAuthorization{
			VerificationURL: "https://chatgpt.com/device/one-time-session",
			ExpiresAt:       time.Now().UTC().Add(time.Hour),
			PollAfter:       time.Second,
		},
	}
	response := httptest.NewRecorder()
	newCodexHandlerRouter(t, &session, &broker, nil).ServeHTTP(response, codexRequest(http.MethodPost, "/admin/codex-authentication/device-authentications"))
	if response.Code != http.StatusCreated || strings.Contains(response.Body.String(), "device_user_code") {
		t.Fatalf("status/body = %d/%q", response.Code, response.Body.String())
	}
}
