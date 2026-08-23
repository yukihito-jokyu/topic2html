package postgres

import (
	"context"
	"errors"
	"strings"
	"testing"
	"time"

	"github.com/yukihito-jokyu/topic2html/backend/domain/auth"
)

func TestRecordCodexAuthenticationAuditEvent(t *testing.T) {
	now := time.Date(2026, 8, 22, 0, 0, 0, 0, time.UTC)
	attemptID := "00000000-0000-0000-0000-000000000001"
	classification := "device_authorization_failed"
	event := auth.AuthenticationAuditEvent{
		ID:                      "00000000-0000-0000-0000-000000000002",
		AuthenticationAttemptID: &attemptID,
		EventCode:               auth.AuthenticationAuditEventFailed,
		SafeClassification:      &classification,
		OccurredAt:              now,
	}
	for _, testCase := range []struct {
		name        string
		store       *Store
		transaction *fakeTx
		event       auth.AuthenticationAuditEvent
		stored      bool
		wantError   bool
	}{
		{
			name:        "stores an event in its own transaction",
			store:       nil,
			transaction: &fakeTx{},
			event:       event,
			stored:      true,
		},
		{
			name:        "treats a replayed attempt event as stored",
			store:       nil,
			transaction: &fakeTx{tag: fakeTag(0)},
			event:       event,
			stored:      false,
		},
		{
			name:        "rejects an invalid event before a transaction",
			store:       nil,
			transaction: &fakeTx{},
			event:       auth.AuthenticationAuditEvent{},
			wantError:   true,
		},
		{
			name:        "rolls back insertion failure",
			store:       nil,
			transaction: &fakeTx{exec: []error{errors.New("boom")}},
			event:       event,
			wantError:   true,
		},
		{
			name:        "reports commit failure",
			store:       nil,
			transaction: &fakeTx{commit: errors.New("boom")},
			event:       event,
			wantError:   true,
		},
		{
			name: "reports begin failure",
			store: &Store{
				pool: fakePool{err: errors.New("boom")},
			},
			event:     event,
			wantError: true,
		},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			store := testCase.store
			if store == nil {
				store = testStore(testCase.transaction)
			}
			stored, err := store.RecordCodexAuthenticationAuditEvent(context.Background(), testCase.event)
			if (err != nil) != testCase.wantError || stored != testCase.stored {
				t.Fatalf("stored=%t err=%v", stored, err)
			}
			if !testCase.wantError && !strings.Contains(testCase.transaction.calls[0], "ON CONFLICT") {
				t.Fatalf("audit insert is not idempotent: %q", testCase.transaction.calls[0])
			}
		})
	}
}
