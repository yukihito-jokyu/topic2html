package auth

import (
	"context"
	"crypto/rand"
	"fmt"
	"regexp"
	"time"

	"github.com/yukihito-jokyu/topic2html/backend/domain/auth"
)

var readRandom = rand.Read

var authenticationAttemptIDPattern = regexp.MustCompile(`^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$`)

type CodexAuthenticationState string

const (
	CodexAuthenticationReauthRequired CodexAuthenticationState = "reauth_required"
	CodexAuthenticationAuthenticating CodexAuthenticationState = "authenticating"
	CodexAuthenticationReady          CodexAuthenticationState = "ready"
	CodexAuthenticationUnavailable    CodexAuthenticationState = "unavailable"
)

type CodexAuthenticationStatus struct {
	AttemptID string
	State     CodexAuthenticationState
	ChangedAt time.Time
}
type DeviceAuthorization struct {
	VerificationURL string
	UserCode        string
	ExpiresAt       time.Time
	PollAfter       time.Duration
}
type TerminalAuthenticationEvent struct {
	AttemptID          string
	EventCode          string
	SafeClassification string
	OccurredAt         time.Time
}

// CodexAuthenticationBroker は credential を渡さない broker control-plane 境界です。
type CodexAuthenticationBroker interface {
	AuthenticationStatus(context.Context) CodexAuthenticationStatus
	StartAuthentication(context.Context, string) (DeviceAuthorization, CodexAuthenticationStatus, bool)
	AuthenticationAttempt(context.Context, string) (CodexAuthenticationStatus, bool)
	CancelAuthentication(context.Context, string) (CodexAuthenticationStatus, bool)
	ReconcileAuthentication(context.Context) []TerminalAuthenticationEvent
	AcknowledgeAuthentication(context.Context, string, string) bool
}

type AuthenticationAuditStore interface {
	RecordCodexAuthenticationAuditEvent(context.Context, auth.AuthenticationAuditEvent) (bool, error)
}

// CodexAuthenticationService は安全な control-plane 値だけを扱います。
type CodexAuthenticationService struct {
	broker CodexAuthenticationBroker
	audit  AuthenticationAuditStore
	now    func() time.Time
	newID  func() string
}

func NewCodexAuthenticationService(broker CodexAuthenticationBroker, audit AuthenticationAuditStore) (*CodexAuthenticationService, error) {
	if broker == nil || audit == nil {
		return nil, fmt.Errorf("codex authentication dependencies are required")
	}
	return &CodexAuthenticationService{broker: broker, audit: audit, now: func() time.Time { return time.Now().UTC() }, newID: newAuthenticationID}, nil
}

func (s *CodexAuthenticationService) Status(ctx context.Context) CodexAuthenticationStatus {
	return publicAuthenticationStatus(s.broker.AuthenticationStatus(ctx))
}

func (s *CodexAuthenticationService) Start(ctx context.Context) (string, DeviceAuthorization, CodexAuthenticationStatus, error) {
	id := s.newID()
	if id == "" {
		return "", DeviceAuthorization{}, unavailableAuthenticationStatus(), fmt.Errorf("codex authentication identifier is unavailable")
	}
	auditID := s.newID()
	if auditID == "" {
		return "", DeviceAuthorization{}, unavailableAuthenticationStatus(), fmt.Errorf("codex authentication audit identifier is unavailable")
	}
	// started は broker 呼出前に最小監査へ確定する。
	if _, err := s.audit.RecordCodexAuthenticationAuditEvent(ctx, auth.AuthenticationAuditEvent{ID: auditID, AuthenticationAttemptID: &id, EventCode: auth.AuthenticationAuditEventStarted, OccurredAt: s.now()}); err != nil {
		return "", DeviceAuthorization{}, CodexAuthenticationStatus{}, err
	}
	authorization, status, ok := s.broker.StartAuthentication(ctx, id)
	if !ok {
		if status.State == CodexAuthenticationAuthenticating || status.State == CodexAuthenticationReady {
			return "", DeviceAuthorization{}, status, nil
		}
		// 開始応答を受信できなかった場合、同じIDで開始済みかを確認し、
		// 開始済みなら短命値を返さず取消して安全側へ収束させる。
		if attempt, started := s.broker.AuthenticationAttempt(ctx, id); started {
			_, _ = s.broker.CancelAuthentication(ctx, id)
			status = attempt
		}
		return "", DeviceAuthorization{}, status, fmt.Errorf("codex authentication start is unavailable")
	}
	if status.State != CodexAuthenticationAuthenticating || status.AttemptID != id || !validDeviceAuthorization(authorization, s.now()) {
		return "", DeviceAuthorization{}, unavailableAuthenticationStatus(), fmt.Errorf("codex authentication start response is invalid")
	}
	return id, authorization, status, nil
}

func (s *CodexAuthenticationService) Attempt(ctx context.Context, id string) (CodexAuthenticationStatus, bool) {
	status, ok := s.broker.AuthenticationAttempt(ctx, id)
	if !ok {
		return CodexAuthenticationStatus{}, false
	}
	if !validAuthenticationAttemptID(id) || !validAuthenticationAttemptStatus(status, id) {
		return unavailableAuthenticationStatus(), true
	}
	return status, true
}
func (s *CodexAuthenticationService) Cancel(ctx context.Context, id string) (CodexAuthenticationStatus, bool) {
	return s.broker.CancelAuthentication(ctx, id)
}

func validDeviceAuthorization(authorization DeviceAuthorization, now time.Time) bool {
	return authorization.VerificationURL != "" && authorization.ExpiresAt.After(now) && authorization.PollAfter > 0
}

func publicAuthenticationStatus(status CodexAuthenticationStatus) CodexAuthenticationStatus {
	switch status.State {
	case CodexAuthenticationReauthRequired, CodexAuthenticationReady, CodexAuthenticationUnavailable:
		if status.AttemptID == "" {
			return status
		}
	case CodexAuthenticationAuthenticating:
		if validAuthenticationAttemptID(status.AttemptID) {
			return status
		}
	}
	return unavailableAuthenticationStatus()
}

func validAuthenticationAttemptStatus(status CodexAuthenticationStatus, id string) bool {
	if status.AttemptID != id {
		return false
	}
	switch status.State {
	case CodexAuthenticationAuthenticating, "completed", "expired", "cancelled", "failed", "interrupted":
		return true
	default:
		return false
	}
}

func validAuthenticationAttemptID(id string) bool {
	return authenticationAttemptIDPattern.MatchString(id)
}

func unavailableAuthenticationStatus() CodexAuthenticationStatus {
	return CodexAuthenticationStatus{State: CodexAuthenticationUnavailable}
}

func (s *CodexAuthenticationService) Reconcile(ctx context.Context) {
	if s == nil || s.broker == nil || s.audit == nil {
		return
	}
	for _, event := range s.broker.ReconcileAuthentication(ctx) {
		attemptID := event.AttemptID
		_, err := s.audit.RecordCodexAuthenticationAuditEvent(ctx, auth.AuthenticationAuditEvent{ID: s.newID(), AuthenticationAttemptID: &attemptID, EventCode: auth.AuthenticationAuditEventCode(event.EventCode), SafeClassification: &event.SafeClassification, OccurredAt: event.OccurredAt})
		if err == nil {
			_ = s.broker.AcknowledgeAuthentication(ctx, event.AttemptID, event.EventCode)
		}
	}
}

func newAuthenticationID() string {
	b := make([]byte, 16)
	if _, err := readRandom(b); err != nil {
		return ""
	}
	b[6] = b[6]&0x0f | 0x40
	b[8] = b[8]&0x3f | 0x80
	return fmt.Sprintf("%08x-%04x-%04x-%04x-%012x", b[0:4], b[4:6], b[6:8], b[8:10], b[10:16])
}
