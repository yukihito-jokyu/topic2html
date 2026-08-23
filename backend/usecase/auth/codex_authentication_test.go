package auth

import (
	"context"
	"errors"
	"strings"
	"testing"
	"time"

	domainauth "github.com/yukihito-jokyu/topic2html/backend/domain/auth"
)

type codexAuthenticationTestBroker struct {
	status             CodexAuthenticationStatus
	startAuthorization DeviceAuthorization
	startStatus        CodexAuthenticationStatus
	startOK            bool
	attemptStatus      CodexAuthenticationStatus
	attemptOK          bool
	cancelStatus       CodexAuthenticationStatus
	cancelOK           bool
	events             []TerminalAuthenticationEvent
	startedIDs         []string
	attemptIDs         []string
	cancelIDs          []string
	acknowledged       []TerminalAuthenticationEvent
}

func (b *codexAuthenticationTestBroker) AuthenticationStatus(context.Context) CodexAuthenticationStatus {
	return b.status
}

func (b *codexAuthenticationTestBroker) StartAuthentication(_ context.Context, id string) (DeviceAuthorization, CodexAuthenticationStatus, bool) {
	b.startedIDs = append(b.startedIDs, id)
	return b.startAuthorization, b.startStatus, b.startOK
}

func (b *codexAuthenticationTestBroker) AuthenticationAttempt(_ context.Context, id string) (CodexAuthenticationStatus, bool) {
	b.attemptIDs = append(b.attemptIDs, id)
	return b.attemptStatus, b.attemptOK
}

func (b *codexAuthenticationTestBroker) CancelAuthentication(_ context.Context, id string) (CodexAuthenticationStatus, bool) {
	b.cancelIDs = append(b.cancelIDs, id)
	return b.cancelStatus, b.cancelOK
}

func (b *codexAuthenticationTestBroker) ReconcileAuthentication(context.Context) []TerminalAuthenticationEvent {
	return b.events
}

func (b *codexAuthenticationTestBroker) AcknowledgeAuthentication(_ context.Context, attemptID string, eventCode string) bool {
	b.acknowledged = append(b.acknowledged, TerminalAuthenticationEvent{
		AttemptID: attemptID,
		EventCode: eventCode,
	})
	return true
}

type codexAuthenticationTestAudit struct {
	events []domainauth.AuthenticationAuditEvent
	err    error
}

func (a *codexAuthenticationTestAudit) RecordCodexAuthenticationAuditEvent(_ context.Context, event domainauth.AuthenticationAuditEvent) (bool, error) {
	a.events = append(a.events, event)
	return true, a.err
}

func TestNewCodexAuthenticationService(t *testing.T) {
	broker := &codexAuthenticationTestBroker{}
	audit := &codexAuthenticationTestAudit{}
	for _, tt := range []struct {
		name   string
		broker CodexAuthenticationBroker
		audit  AuthenticationAuditStore
		wantOK bool
	}{
		{name: "dependencies", broker: broker, audit: audit, wantOK: true},
		{name: "nil broker", audit: audit},
		{name: "nil audit", broker: broker},
	} {
		t.Run(tt.name, func(t *testing.T) {
			service, err := NewCodexAuthenticationService(tt.broker, tt.audit)
			if (err == nil) != tt.wantOK || (service != nil) != tt.wantOK {
				t.Fatalf("service=%v err=%v", service, err)
			}
		})
	}
}

func TestCodexAuthenticationServiceControlPlane(t *testing.T) {
	now := time.Date(2026, 8, 22, 12, 0, 0, 0, time.UTC)
	broker := &codexAuthenticationTestBroker{
		status: CodexAuthenticationStatus{State: CodexAuthenticationReady},
		startAuthorization: DeviceAuthorization{
			VerificationURL: "https://example.test/device",
			UserCode:        "ABCD-EFGH",
			ExpiresAt:       now.Add(time.Minute),
			PollAfter:       time.Second,
		},
		startStatus: CodexAuthenticationStatus{
			AttemptID: "11111111-1111-4111-8111-111111111111",
			State:     CodexAuthenticationAuthenticating,
		},
		startOK:       true,
		attemptStatus: CodexAuthenticationStatus{AttemptID: "11111111-1111-4111-8111-111111111111", State: CodexAuthenticationAuthenticating},
		attemptOK:     true,
		cancelStatus:  CodexAuthenticationStatus{AttemptID: "11111111-1111-4111-8111-111111111111", State: CodexAuthenticationReauthRequired},
		cancelOK:      true,
	}
	audit := &codexAuthenticationTestAudit{}
	service, err := NewCodexAuthenticationService(broker, audit)
	if err != nil {
		t.Fatal(err)
	}
	ids := []string{"11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"}
	service.newID = func() string {
		id := ids[0]
		ids = ids[1:]
		return id
	}
	service.now = func() time.Time { return now }

	if got := service.Status(context.Background()); got != broker.status {
		t.Fatalf("status=%+v", got)
	}
	id, authorization, status, err := service.Start(context.Background())
	if err != nil || id != "11111111-1111-4111-8111-111111111111" || authorization != broker.startAuthorization || status != broker.startStatus {
		t.Fatalf("id=%q authorization=%+v status=%+v err=%v", id, authorization, status, err)
	}
	if len(broker.startedIDs) != 1 || broker.startedIDs[0] != "11111111-1111-4111-8111-111111111111" || len(audit.events) != 1 {
		t.Fatalf("started=%v audit=%+v", broker.startedIDs, audit.events)
	}
	if event := audit.events[0]; event.ID != "22222222-2222-4222-8222-222222222222" || event.AuthenticationAttemptID == nil || *event.AuthenticationAttemptID != "11111111-1111-4111-8111-111111111111" || event.EventCode != domainauth.AuthenticationAuditEventStarted || !event.OccurredAt.Equal(now) {
		t.Fatalf("event=%+v", event)
	}
	if status, ok := service.Attempt(context.Background(), "11111111-1111-4111-8111-111111111111"); !ok || status != broker.attemptStatus {
		t.Fatalf("attempt status=%+v ok=%t", status, ok)
	}
	if status, ok := service.Cancel(context.Background(), "11111111-1111-4111-8111-111111111111"); !ok || status != broker.cancelStatus {
		t.Fatalf("cancel status=%+v ok=%t", status, ok)
	}
	if len(broker.attemptIDs) != 1 || len(broker.cancelIDs) != 1 || broker.attemptIDs[0] != "11111111-1111-4111-8111-111111111111" || broker.cancelIDs[0] != "11111111-1111-4111-8111-111111111111" {
		t.Fatalf("attempts=%v cancels=%v", broker.attemptIDs, broker.cancelIDs)
	}
}

func TestCodexAuthenticationServiceStartsWithURLOnlyAuthorization(t *testing.T) {
	now := time.Date(2026, 8, 23, 0, 0, 0, 0, time.UTC)
	const attemptID = "11111111-1111-4111-8111-111111111111"
	broker := &codexAuthenticationTestBroker{
		startAuthorization: DeviceAuthorization{
			VerificationURL: "https://chatgpt.com/device/one-time-session",
			ExpiresAt:       now.Add(time.Minute),
			PollAfter:       time.Second,
		},
		startStatus: CodexAuthenticationStatus{
			AttemptID: attemptID,
			State:     CodexAuthenticationAuthenticating,
		},
		startOK: true,
	}
	service, err := NewCodexAuthenticationService(broker, &codexAuthenticationTestAudit{})
	if err != nil {
		t.Fatal(err)
	}
	service.now = func() time.Time { return now }
	service.newID = func() string { return attemptID }
	if id, authorization, _, startErr := service.Start(context.Background()); startErr != nil || id != attemptID || authorization.UserCode != "" {
		t.Fatalf("id=%q authorization=%+v err=%v", id, authorization, startErr)
	}
}

func TestCodexAuthenticationServiceStartAuditFailureAndBrokerRefusal(t *testing.T) {
	broker := &codexAuthenticationTestBroker{startStatus: CodexAuthenticationStatus{State: CodexAuthenticationUnavailable}}
	audit := &codexAuthenticationTestAudit{err: errors.New("database")}
	service, _ := NewCodexAuthenticationService(broker, audit)
	service.newID = func() string { return "attempt" }
	if _, _, _, err := service.Start(context.Background()); !errors.Is(err, audit.err) || len(broker.startedIDs) != 0 {
		t.Fatalf("err=%v started=%v", err, broker.startedIDs)
	}

	audit.err = nil
	id, authorization, status, err := service.Start(context.Background())
	if err == nil || id != "" || authorization != (DeviceAuthorization{}) || status != broker.startStatus || len(broker.startedIDs) != 1 {
		t.Fatalf("id=%q authorization=%+v status=%+v err=%v started=%v", id, authorization, status, err, broker.startedIDs)
	}
}

func TestCodexAuthenticationServiceCancelsStartedAttemptWhenResponseIsUncertain(t *testing.T) {
	broker := &codexAuthenticationTestBroker{
		startStatus:   CodexAuthenticationStatus{State: CodexAuthenticationUnavailable},
		attemptStatus: CodexAuthenticationStatus{AttemptID: "attempt", State: CodexAuthenticationAuthenticating},
		attemptOK:     true,
		cancelStatus:  CodexAuthenticationStatus{AttemptID: "attempt", State: CodexAuthenticationReauthRequired},
		cancelOK:      true,
	}
	service, err := NewCodexAuthenticationService(broker, &codexAuthenticationTestAudit{})
	if err != nil {
		t.Fatal(err)
	}
	service.newID = func() string { return "attempt" }
	if id, authorization, _, err := service.Start(context.Background()); err == nil || id != "" || authorization != (DeviceAuthorization{}) {
		t.Fatalf("id=%q authorization=%+v err=%v", id, authorization, err)
	}
	if len(broker.attemptIDs) != 1 || len(broker.cancelIDs) != 1 || broker.attemptIDs[0] != "attempt" || broker.cancelIDs[0] != "attempt" {
		t.Fatalf("attempts=%v cancels=%v", broker.attemptIDs, broker.cancelIDs)
	}
}

func TestCodexAuthenticationServicePreservesConflictAndRejectsMissingShortLivedValues(t *testing.T) {
	for _, testCase := range []struct {
		name    string
		broker  *codexAuthenticationTestBroker
		wantErr bool
	}{
		{name: "structured authenticating conflict", broker: &codexAuthenticationTestBroker{startStatus: CodexAuthenticationStatus{State: CodexAuthenticationAuthenticating}}},
		{name: "missing short lived values", broker: &codexAuthenticationTestBroker{startOK: true, startStatus: CodexAuthenticationStatus{State: CodexAuthenticationUnavailable}}, wantErr: true},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			service, err := NewCodexAuthenticationService(testCase.broker, &codexAuthenticationTestAudit{})
			if err != nil {
				t.Fatal(err)
			}
			service.newID = func() string { return "attempt" }
			id, authorization, _, err := service.Start(context.Background())
			if (err != nil) != testCase.wantErr || id != "" || authorization != (DeviceAuthorization{}) {
				t.Fatalf("id=%q authorization=%+v err=%v", id, authorization, err)
			}
		})
	}
}

func TestCodexAuthenticationServiceRejectsEmptyIDBeforeAuditAndBroker(t *testing.T) {
	broker := &codexAuthenticationTestBroker{}
	audit := &codexAuthenticationTestAudit{}
	service, err := NewCodexAuthenticationService(broker, audit)
	if err != nil {
		t.Fatal(err)
	}
	original := readRandom
	t.Cleanup(func() { readRandom = original })
	readRandom = func([]byte) (int, error) { return 0, errors.New("random unavailable") }
	if id, authorization, status, err := service.Start(context.Background()); err == nil || id != "" || authorization != (DeviceAuthorization{}) || status.State != CodexAuthenticationUnavailable {
		t.Fatalf("id=%q authorization=%+v status=%+v err=%v", id, authorization, status, err)
	}
	if len(audit.events) != 0 || len(broker.startedIDs) != 0 {
		t.Fatalf("audit=%+v started=%v", audit.events, broker.startedIDs)
	}
}

func TestCodexAuthenticationServiceRejectsEmptyAuditIDBeforeAuditAndBroker(t *testing.T) {
	broker := &codexAuthenticationTestBroker{}
	audit := &codexAuthenticationTestAudit{}
	service, err := NewCodexAuthenticationService(broker, audit)
	if err != nil {
		t.Fatal(err)
	}
	ids := []string{"11111111-1111-4111-8111-111111111111", ""}
	service.newID = func() string {
		id := ids[0]
		ids = ids[1:]
		return id
	}
	if id, authorization, status, err := service.Start(context.Background()); err == nil || id != "" || authorization != (DeviceAuthorization{}) || status.State != CodexAuthenticationUnavailable {
		t.Fatalf("id=%q authorization=%+v status=%+v err=%v", id, authorization, status, err)
	}
	if len(audit.events) != 0 || len(broker.startedIDs) != 0 {
		t.Fatalf("audit=%+v started=%v", audit.events, broker.startedIDs)
	}
}

func TestCodexAuthenticationServiceRejectsMalformedBrokerResponses(t *testing.T) {
	now := time.Date(2026, 8, 23, 0, 0, 0, 0, time.UTC)
	const attemptID = "11111111-1111-4111-8111-111111111111"
	for _, testCase := range []struct {
		name          string
		status        CodexAuthenticationStatus
		authorization DeviceAuthorization
		wantStatus    CodexAuthenticationState
		wantAttemptOK bool
		attemptStatus CodexAuthenticationStatus
		attemptID     string
	}{
		{
			name: "start attempt identifier mismatch",
			status: CodexAuthenticationStatus{
				AttemptID: "22222222-2222-4222-8222-222222222222",
				State:     CodexAuthenticationAuthenticating,
			},
			authorization: DeviceAuthorization{
				VerificationURL: "https://example.test/device",
				UserCode:        "CODE",
				ExpiresAt:       now.Add(time.Minute),
				PollAfter:       time.Second,
			},
		},
		{
			name: "start expired authorization",
			status: CodexAuthenticationStatus{
				AttemptID: attemptID,
				State:     CodexAuthenticationAuthenticating,
			},
			authorization: DeviceAuthorization{
				VerificationURL: "https://example.test/device",
				UserCode:        "CODE",
				ExpiresAt:       now,
				PollAfter:       time.Second,
			},
		},
		{
			name:          "status unknown state",
			status:        CodexAuthenticationStatus{State: "unexpected"},
			wantStatus:    CodexAuthenticationUnavailable,
			attemptID:     attemptID,
			attemptStatus: CodexAuthenticationStatus{AttemptID: attemptID, State: "unexpected"},
			wantAttemptOK: true,
		},
		{
			name:          "attempt identifier mismatch",
			status:        CodexAuthenticationStatus{State: CodexAuthenticationReady},
			wantStatus:    CodexAuthenticationReady,
			attemptID:     attemptID,
			attemptStatus: CodexAuthenticationStatus{AttemptID: "22222222-2222-4222-8222-222222222222", State: "completed"},
			wantAttemptOK: true,
		},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			broker := &codexAuthenticationTestBroker{
				status:             testCase.status,
				startAuthorization: testCase.authorization,
				startStatus:        testCase.status,
				startOK:            true,
				attemptStatus:      testCase.attemptStatus,
				attemptOK:          testCase.wantAttemptOK,
			}
			service, err := NewCodexAuthenticationService(broker, &codexAuthenticationTestAudit{})
			if err != nil {
				t.Fatal(err)
			}
			service.now = func() time.Time { return now }
			service.newID = func() string { return attemptID }
			if testCase.authorization != (DeviceAuthorization{}) {
				if id, authorization, status, err := service.Start(context.Background()); err == nil || id != "" || authorization != (DeviceAuthorization{}) || status.State != CodexAuthenticationUnavailable {
					t.Fatalf("id=%q authorization=%+v status=%+v err=%v", id, authorization, status, err)
				}
			}
			if testCase.wantStatus != "" && service.Status(context.Background()).State != testCase.wantStatus {
				t.Fatalf("status=%+v", service.Status(context.Background()))
			}
			if testCase.wantAttemptOK {
				if status, ok := service.Attempt(context.Background(), testCase.attemptID); !ok || status.State != CodexAuthenticationUnavailable {
					t.Fatalf("attempt=%+v ok=%t", status, ok)
				}
			}
		})
	}
}

func TestCodexAuthenticationServiceStatusNormalizesBrokerState(t *testing.T) {
	for _, testCase := range []struct {
		name  string
		input CodexAuthenticationStatus
		want  CodexAuthenticationState
	}{
		{
			name: "reauth required without attempt",
			input: CodexAuthenticationStatus{
				State: CodexAuthenticationReauthRequired,
			},
			want: CodexAuthenticationReauthRequired,
		},
		{
			name: "ready with attempt is unavailable",
			input: CodexAuthenticationStatus{
				AttemptID: "unexpected",
				State:     CodexAuthenticationReady,
			},
			want: CodexAuthenticationUnavailable,
		},
		{
			name: "unavailable with attempt is unavailable",
			input: CodexAuthenticationStatus{
				AttemptID: "unexpected",
				State:     CodexAuthenticationUnavailable,
			},
			want: CodexAuthenticationUnavailable,
		},
		{
			name: "authenticating valid attempt",
			input: CodexAuthenticationStatus{
				AttemptID: "11111111-1111-4111-8111-111111111111",
				State:     CodexAuthenticationAuthenticating,
			},
			want: CodexAuthenticationAuthenticating,
		},
		{
			name: "authenticating malformed attempt is unavailable",
			input: CodexAuthenticationStatus{
				AttemptID: "unexpected",
				State:     CodexAuthenticationAuthenticating,
			},
			want: CodexAuthenticationUnavailable,
		},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			service, err := NewCodexAuthenticationService(&codexAuthenticationTestBroker{status: testCase.input}, &codexAuthenticationTestAudit{})
			if err != nil {
				t.Fatal(err)
			}
			if status := service.Status(context.Background()); status.State != testCase.want {
				t.Fatalf("status=%+v", status)
			}
		})
	}
}

func TestCodexAuthenticationServiceAttemptNotFound(t *testing.T) {
	service, err := NewCodexAuthenticationService(&codexAuthenticationTestBroker{}, &codexAuthenticationTestAudit{})
	if err != nil {
		t.Fatal(err)
	}
	if status, ok := service.Attempt(context.Background(), "11111111-1111-4111-8111-111111111111"); ok || status != (CodexAuthenticationStatus{}) {
		t.Fatalf("status=%+v ok=%t", status, ok)
	}
}

func TestCodexAuthenticationServiceReconcileAcknowledgesOnlyPersistedEvents(t *testing.T) {
	var nilService *CodexAuthenticationService
	nilService.Reconcile(context.Background())
	now := time.Date(2026, 8, 22, 12, 0, 0, 0, time.UTC)
	broker := &codexAuthenticationTestBroker{events: []TerminalAuthenticationEvent{
		{AttemptID: "first", EventCode: string(domainauth.AuthenticationAuditEventCompleted), SafeClassification: "complete", OccurredAt: now},
		{AttemptID: "second", EventCode: string(domainauth.AuthenticationAuditEventFailed), SafeClassification: "failed", OccurredAt: now.Add(time.Second)},
	}}
	audit := &codexAuthenticationTestAudit{}
	service, _ := NewCodexAuthenticationService(broker, audit)
	service.newID = func() string { return "audit" }
	service.Reconcile(context.Background())
	if len(audit.events) != 2 || len(broker.acknowledged) != 2 {
		t.Fatalf("events=%+v acknowledgements=%+v", audit.events, broker.acknowledged)
	}
	for index, event := range audit.events {
		if event.AuthenticationAttemptID == nil || *event.AuthenticationAttemptID != broker.events[index].AttemptID || event.EventCode != domainauth.AuthenticationAuditEventCode(broker.events[index].EventCode) || event.SafeClassification == nil || *event.SafeClassification != broker.events[index].SafeClassification || !event.OccurredAt.Equal(broker.events[index].OccurredAt) {
			t.Fatalf("event=%+v", event)
		}
	}

	broker.acknowledged = nil
	audit.events = nil
	audit.err = errors.New("database")
	service.Reconcile(context.Background())
	if len(audit.events) != 2 || len(broker.acknowledged) != 0 {
		t.Fatalf("events=%+v acknowledgements=%+v", audit.events, broker.acknowledged)
	}
}

func TestNewAuthenticationID(t *testing.T) {
	id := newAuthenticationID()
	parts := strings.Split(id, "-")
	if len(parts) != 5 || len(parts[0]) != 8 || len(parts[1]) != 4 || len(parts[2]) != 4 || len(parts[3]) != 4 || len(parts[4]) != 12 || parts[2][0] != '4' || !strings.ContainsRune("89ab", rune(parts[3][0])) {
		t.Fatalf("id=%q", id)
	}
}

func TestNewAuthenticationIDRandomFailure(t *testing.T) {
	original := readRandom
	t.Cleanup(func() { readRandom = original })
	readRandom = func([]byte) (int, error) { return 0, errors.New("random unavailable") }
	if id := newAuthenticationID(); id != "" {
		t.Fatalf("id=%q", id)
	}
}
