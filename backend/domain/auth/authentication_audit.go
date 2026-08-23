package auth

import (
	"errors"
	"strings"
	"time"
)

type AuthenticationAuditEventCode string

const (
	AuthenticationAuditEventStarted        AuthenticationAuditEventCode = "started"
	AuthenticationAuditEventCompleted      AuthenticationAuditEventCode = "completed"
	AuthenticationAuditEventExpired        AuthenticationAuditEventCode = "expired"
	AuthenticationAuditEventCancelled      AuthenticationAuditEventCode = "cancelled"
	AuthenticationAuditEventFailed         AuthenticationAuditEventCode = "failed"
	AuthenticationAuditEventInterrupted    AuthenticationAuditEventCode = "interrupted"
	AuthenticationAuditEventLogout         AuthenticationAuditEventCode = "logout"
	AuthenticationAuditEventReauthRequired AuthenticationAuditEventCode = "reauth_required"
)

// AuthenticationAuditEventは個人・session・外部identityを含まない認証操作の最小監査記録です。
type AuthenticationAuditEvent struct {
	ID                      string
	AuthenticationAttemptID *string
	EventCode               AuthenticationAuditEventCode
	SafeClassification      *string
	OccurredAt              time.Time
}

func (event AuthenticationAuditEvent) Validate() error {
	if event.ID == "" || event.OccurredAt.IsZero() || !validAuthenticationAuditEventCode(event.EventCode) {
		return errors.New("invalid authentication audit event")
	}
	if event.AuthenticationAttemptID != nil && *event.AuthenticationAttemptID == "" {
		return errors.New("invalid authentication audit attempt")
	}
	if event.SafeClassification != nil && !validSafeClassification(*event.SafeClassification) {
		return errors.New("invalid authentication audit classification")
	}

	return nil
}

func validAuthenticationAuditEventCode(code AuthenticationAuditEventCode) bool {
	switch code {
	case AuthenticationAuditEventStarted,
		AuthenticationAuditEventCompleted,
		AuthenticationAuditEventExpired,
		AuthenticationAuditEventCancelled,
		AuthenticationAuditEventFailed,
		AuthenticationAuditEventInterrupted,
		AuthenticationAuditEventLogout,
		AuthenticationAuditEventReauthRequired:
		return true
	default:
		return false
	}
}

func validSafeClassification(value string) bool {
	if value == "" || len(value) > 64 {
		return false
	}
	for _, character := range value {
		if !strings.ContainsRune("abcdefghijklmnopqrstuvwxyz0123456789_", character) {
			return false
		}
	}

	return true
}
