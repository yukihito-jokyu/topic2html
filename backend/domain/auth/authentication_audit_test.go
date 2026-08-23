package auth

import (
	"strings"
	"testing"
	"time"
)

func TestAuthenticationAuditEventValidate(t *testing.T) {
	now := time.Date(2026, 8, 22, 0, 0, 0, 0, time.UTC)
	attemptID := "00000000-0000-0000-0000-000000000001"
	classification := "device_authorization_failed"
	for _, testCase := range []struct {
		name  string
		event AuthenticationAuditEvent
		valid bool
	}{
		{
			name: "attempt event with a safe classification",
			event: AuthenticationAuditEvent{
				ID:                      "00000000-0000-0000-0000-000000000002",
				AuthenticationAttemptID: &attemptID,
				EventCode:               AuthenticationAuditEventFailed,
				SafeClassification:      &classification,
				OccurredAt:              now,
			},
			valid: true,
		},
		{
			name: "attempt independent reauthentication event",
			event: AuthenticationAuditEvent{
				ID:         "00000000-0000-0000-0000-000000000003",
				EventCode:  AuthenticationAuditEventReauthRequired,
				OccurredAt: now,
			},
			valid: true,
		},
		{
			name: "unknown event code",
			event: AuthenticationAuditEvent{
				ID:         "00000000-0000-0000-0000-000000000004",
				EventCode:  "other",
				OccurredAt: now,
			},
		},
		{
			name: "empty attempt identifier",
			event: AuthenticationAuditEvent{
				ID:                      "00000000-0000-0000-0000-000000000005",
				AuthenticationAttemptID: new(string),
				EventCode:               AuthenticationAuditEventStarted,
				OccurredAt:              now,
			},
		},
		{
			name: "unsafe classification",
			event: AuthenticationAuditEvent{
				ID:                      "00000000-0000-0000-0000-000000000006",
				AuthenticationAttemptID: &attemptID,
				EventCode:               AuthenticationAuditEventFailed,
				SafeClassification:      stringPointer("provider output"),
				OccurredAt:              now,
			},
		},
		{
			name: "long classification",
			event: AuthenticationAuditEvent{
				ID:                      "00000000-0000-0000-0000-000000000007",
				AuthenticationAttemptID: &attemptID,
				EventCode:               AuthenticationAuditEventFailed,
				SafeClassification:      stringPointer(strings.Repeat("a", 65)),
				OccurredAt:              now,
			},
		},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			if got := testCase.event.Validate() == nil; got != testCase.valid {
				t.Fatalf("valid=%t, want %t", got, testCase.valid)
			}
		})
	}
}

func stringPointer(value string) *string { return &value }
