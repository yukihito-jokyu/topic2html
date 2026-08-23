package codex

import (
	"context"
	"errors"
	"testing"
	"time"
)

type planeStateStore struct {
	contents []byte
	missing  bool
	loadErr  error
	saveErr  error
}

func (s *planeStateStore) Load() ([]byte, error) {
	if s.loadErr != nil {
		return nil, s.loadErr
	}
	if s.missing {
		return nil, ErrAuthenticationStateNotFound
	}
	return s.contents, nil
}

func (s *planeStateStore) Save(contents []byte) error {
	if s.saveErr != nil {
		return s.saveErr
	}
	s.contents = append([]byte(nil), contents...)
	s.missing = false
	return nil
}

func TestPlaneServiceAuthenticationStateStoreFailures(t *testing.T) {
	var nilService *PlaneService
	if err := nilService.RestoreAuthenticationState(&planeStateStore{}); err == nil {
		t.Fatal("nil service accepted")
	}
	if err := nilService.persistAuthenticationState(); err == nil {
		t.Fatal("nil service persisted")
	}
	broker := mustPlaneBroker(t)
	defer broker.Close()
	service, err := NewPlaneService(broker, &planeDriver{}, &planeReadiness{})
	if err != nil {
		t.Fatal(err)
	}
	if err := service.RestoreAuthenticationState(nil); err == nil {
		t.Fatal("nil store accepted")
	}
	if err := service.persistAuthenticationState(); err != nil {
		t.Fatal(err)
	}
	if err := service.RestoreAuthenticationState(&planeStateStore{loadErr: errors.New("read")}); err == nil {
		t.Fatal("load failure accepted")
	}
	if err := service.RestoreAuthenticationState(&planeStateStore{contents: []byte("{")}); err == nil {
		t.Fatal("invalid state accepted")
	}
	if err := service.RestoreAuthenticationState(&planeStateStore{contents: []byte(`{"state":{"state":"reauth_required"}}`)}); err != nil {
		t.Fatal(err)
	}
	store := &planeStateStore{missing: true, saveErr: errors.New("write")}
	if err := service.RestoreAuthenticationState(store); err != nil {
		t.Fatal(err)
	}
	service.now = func() time.Time { return time.Date(2026, 8, 22, 4, 0, 0, 0, time.UTC) }
	service.driver = &planeDriver{authorization: DeviceAuthorization{VerificationURL: "https://example.test/device", UserCode: "ABCD-EFGH", ExpiresAt: service.now().Add(time.Minute), PollAfter: time.Second}}
	if _, status, err := service.StartAuthentication(context.Background(), "opaque-attempt"); err == nil || status.State != AuthenticationUnavailable {
		t.Fatalf("status=%+v err=%v", status, err)
	}
}

func mustPlaneBroker(t *testing.T) *Broker {
	t.Helper()
	broker, err := NewBroker(func() (Runner, error) { return &fakeRunner{}, nil })
	if err != nil {
		t.Fatal(err)
	}
	return broker
}

type planeDriver struct {
	authorization DeviceAuthorization
	status        AuthenticationStatus
	startErr      error
	statusErr     error
	cancelErr     error
	starts        int
	cancels       int
}

func TestPlaneServiceRestoresInterruptedAttemptAndOutbox(t *testing.T) {
	broker, err := NewBroker(func() (Runner, error) { return &fakeRunner{}, nil })
	if err != nil {
		t.Fatal(err)
	}
	defer broker.Close()
	now := time.Date(2026, 8, 22, 4, 0, 0, 0, time.UTC)
	driver := &planeDriver{authorization: DeviceAuthorization{VerificationURL: "https://example.test/device", UserCode: "ABCD-EFGH", ExpiresAt: now.Add(time.Minute), PollAfter: time.Second}, status: AuthenticationStatus{State: AuthenticationAuthenticating}}
	store := &planeStateStore{missing: true}
	first, err := NewPlaneService(broker, driver, &planeReadiness{})
	if err != nil {
		t.Fatal(err)
	}
	first.now = func() time.Time { return now }
	if err := first.RestoreAuthenticationState(store); err != nil {
		t.Fatal(err)
	}
	if _, _, err := first.StartAuthentication(context.Background(), "opaque-attempt"); err != nil {
		t.Fatal(err)
	}
	second, err := NewPlaneService(broker, &planeDriver{}, &planeReadiness{})
	if err != nil {
		t.Fatal(err)
	}
	second.now = func() time.Time { return now.Add(time.Second) }
	if err := second.RestoreAuthenticationState(store); err != nil {
		t.Fatal(err)
	}
	if status, found := second.AuthenticationAttempt(context.Background(), "opaque-attempt"); !found || status.State != AuthenticationInterrupted {
		t.Fatalf("status=%+v found=%t", status, found)
	}
	events := second.ReconcileTerminalEvents()
	if len(events) != 1 || events[0].EventCode != "interrupted" {
		t.Fatalf("events=%+v", events)
	}
	if !second.AcknowledgeTerminalEvent("opaque-attempt", "interrupted") {
		t.Fatal("acknowledgement failed")
	}
	third, err := NewPlaneService(broker, &planeDriver{}, &planeReadiness{})
	if err != nil {
		t.Fatal(err)
	}
	if err := third.RestoreAuthenticationState(store); err != nil {
		t.Fatal(err)
	}
	if events := third.ReconcileTerminalEvents(); len(events) != 0 {
		t.Fatalf("acknowledged events=%+v", events)
	}
}

func (d *planeDriver) Start(_ context.Context, _ string) (DeviceAuthorization, error) {
	d.starts++
	return d.authorization, d.startErr
}

func (d *planeDriver) Status(_ context.Context, attemptID string) (AuthenticationStatus, error) {
	if d.status.AttemptID == "" {
		d.status.AttemptID = attemptID
	}
	return d.status, d.statusErr
}

func (d *planeDriver) Cancel(context.Context, string) error {
	d.cancels++
	return d.cancelErr
}

type planeReadiness struct {
	cliErr error
	appErr error
	cli    int
	app    int
}

func (r *planeReadiness) CheckCLI(context.Context) error {
	r.cli++
	return r.cliErr
}

func (r *planeReadiness) CheckAppServer(context.Context) error {
	r.app++
	return r.appErr
}

func TestPlaneServiceDataAndAvailability(t *testing.T) {
	broker, err := NewBroker(func() (Runner, error) {
		return &fakeRunner{
			result: Result{
				HTML: "<html></html>",
			},
		}, nil
	})
	if err != nil {
		t.Fatal(err)
	}
	defer broker.Close()
	driver := &planeDriver{}
	readiness := &planeReadiness{}
	service, err := NewPlaneService(broker, driver, readiness)
	if err != nil {
		t.Fatal(err)
	}
	if got := service.ExecuteData(context.Background(), "prompt"); !got.Unavailable || service.Availability() != AvailabilityUnavailable {
		t.Fatalf("data=%+v availability=%s", got, service.Availability())
	}
	service.RefreshReadiness(context.Background())
	if got := service.ExecuteData(context.Background(), "prompt"); got.HTML != "<html></html>" || service.Availability() != AvailabilityAvailable {
		t.Fatalf("data=%+v availability=%s", got, service.Availability())
	}
	if readiness.cli != 1 || readiness.app != 1 {
		t.Fatalf("readiness=%+v", readiness)
	}
	readiness.appErr = errors.New("not ready")
	service.RefreshReadiness(context.Background())
	if got := service.ExecuteData(context.Background(), "prompt"); !got.Unavailable || service.Availability() != AvailabilityUnavailable {
		t.Fatalf("data=%+v availability=%s", got, service.Availability())
	}
}

func TestPlaneServiceControlDoesNotExposeShortLivedValuesOutsideStart(t *testing.T) {
	broker, err := NewBroker(func() (Runner, error) { return &fakeRunner{}, nil })
	if err != nil {
		t.Fatal(err)
	}
	defer broker.Close()
	now := time.Date(2026, 8, 22, 4, 0, 0, 0, time.UTC)
	driver := &planeDriver{
		authorization: DeviceAuthorization{
			VerificationURL: "https://example.test/device",
			UserCode:        "ABCD-EFGH",
			ExpiresAt:       now.Add(time.Minute),
			PollAfter:       time.Second,
		},
		status: AuthenticationStatus{
			State:     AuthenticationAuthenticating,
			ChangedAt: now,
		},
	}
	service, err := NewPlaneService(broker, driver, &planeReadiness{})
	if err != nil {
		t.Fatal(err)
	}
	service.now = func() time.Time { return now }
	started, status, err := service.StartAuthentication(context.Background(), "opaque-attempt")
	if err != nil || started.VerificationURL == "" || started.UserCode == "" || status.State != AuthenticationAuthenticating {
		t.Fatalf("start=%+v status=%+v err=%v", started, status, err)
	}
	if state := service.AuthenticationState(context.Background()); state.AttemptID != "opaque-attempt" || state.State != AuthenticationAuthenticating {
		t.Fatalf("state=%+v", state)
	}
	if attempt, found := service.AuthenticationAttempt(context.Background(), "opaque-attempt"); !found || attempt.State != AuthenticationAuthenticating {
		t.Fatalf("attempt=%+v found=%t", attempt, found)
	}
	if _, _, err := service.StartAuthentication(context.Background(), "another"); err == nil || driver.starts != 1 {
		t.Fatalf("duplicate start err=%v starts=%d", err, driver.starts)
	}
}

func TestPlaneServiceTerminalOutboxIsIdempotent(t *testing.T) {
	broker, err := NewBroker(func() (Runner, error) { return &fakeRunner{}, nil })
	if err != nil {
		t.Fatal(err)
	}
	defer broker.Close()
	now := time.Date(2026, 8, 22, 4, 0, 0, 0, time.UTC)
	driver := &planeDriver{
		authorization: DeviceAuthorization{
			VerificationURL: "https://example.test/device",
			UserCode:        "ABCD-EFGH",
			ExpiresAt:       now.Add(time.Minute),
			PollAfter:       time.Second,
		},
		status: AuthenticationStatus{
			State:     AuthenticationExpired,
			ChangedAt: now,
		},
	}
	service, err := NewPlaneService(broker, driver, &planeReadiness{})
	if err != nil {
		t.Fatal(err)
	}
	service.now = func() time.Time { return now }
	if _, _, err := service.StartAuthentication(context.Background(), "opaque-attempt"); err != nil {
		t.Fatal(err)
	}
	if got := service.AuthenticationState(context.Background()); got.State != AuthenticationReauthRequired {
		t.Fatalf("state=%+v", got)
	}
	events := service.ReconcileTerminalEvents()
	if len(events) != 1 || events[0].AttemptID != "opaque-attempt" || events[0].EventCode != "expired" || events[0].SafeClassification != "expired" {
		t.Fatalf("events=%+v", events)
	}
	if !service.AcknowledgeTerminalEvent("opaque-attempt", "expired") {
		t.Fatalf("first ack failed events=%+v", service.ReconcileTerminalEvents())
	}
	if !service.AcknowledgeTerminalEvent("opaque-attempt", "expired") || len(service.ReconcileTerminalEvents()) != 0 {
		t.Fatalf("ack failed events=%+v", service.ReconcileTerminalEvents())
	}
}

func TestPlaneServiceCompletesOnlyAfterBothReadinessChecks(t *testing.T) {
	broker, err := NewBroker(func() (Runner, error) { return &fakeRunner{}, nil })
	if err != nil {
		t.Fatal(err)
	}
	defer broker.Close()
	now := time.Date(2026, 8, 22, 4, 0, 0, 0, time.UTC)
	driver := &planeDriver{
		authorization: DeviceAuthorization{
			VerificationURL: "https://example.test/device",
			UserCode:        "ABCD-EFGH",
			ExpiresAt:       now.Add(time.Minute),
			PollAfter:       time.Second,
		},
		status: AuthenticationStatus{
			State:     AuthenticationCompleted,
			ChangedAt: now,
		},
	}
	for _, testCase := range []struct {
		name      string
		readiness planeReadiness
		want      AuthenticationState
	}{
		{name: "both checks succeed", want: AuthenticationReady},
		{name: "CLI check fails", readiness: planeReadiness{cliErr: errors.New("expired")}, want: AuthenticationReauthRequired},
		{name: "app-server check fails", readiness: planeReadiness{appErr: errors.New("not ready")}, want: AuthenticationReauthRequired},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			service, serviceErr := NewPlaneService(broker, driver, &testCase.readiness)
			if serviceErr != nil {
				t.Fatal(serviceErr)
			}
			service.now = func() time.Time { return now }
			if _, _, startErr := service.StartAuthentication(context.Background(), "opaque-attempt"); startErr != nil {
				t.Fatal(startErr)
			}
			if status := service.AuthenticationState(context.Background()); status.State != testCase.want {
				t.Fatalf("status=%+v want=%s", status, testCase.want)
			}
			if testCase.want == AuthenticationReady && service.Availability() != AvailabilityAvailable {
				t.Fatalf("availability=%s", service.Availability())
			}
		})
	}
}

func TestPlaneServiceRejectsInvalidControlAndDriverFailure(t *testing.T) {
	broker, err := NewBroker(func() (Runner, error) { return &fakeRunner{}, nil })
	if err != nil {
		t.Fatal(err)
	}
	defer broker.Close()
	service, err := NewPlaneService(broker, &planeDriver{startErr: errors.New("unavailable")}, &planeReadiness{})
	if err != nil {
		t.Fatal(err)
	}
	for _, id := range []string{"", string(make([]byte, 129))} {
		if _, _, startErr := service.StartAuthentication(context.Background(), id); startErr == nil {
			t.Fatalf("StartAuthentication(%q) succeeded", id)
		}
	}
	if _, _, startErr := service.StartAuthentication(context.Background(), "opaque-attempt"); startErr == nil {
		t.Fatal("driver failure succeeded")
	}
	if _, found := service.AuthenticationAttempt(context.Background(), "opaque-attempt"); found {
		t.Fatal("failed start was recorded")
	}
}

func TestPlaneServiceHandleSeparatesPlaneAllowlist(t *testing.T) {
	broker, err := NewBroker(func() (Runner, error) {
		return &fakeRunner{
			result: Result{
				HTML: "<html></html>",
			},
		}, nil
	})
	if err != nil {
		t.Fatal(err)
	}
	defer broker.Close()
	service, err := NewPlaneService(broker, &planeDriver{}, &planeReadiness{})
	if err != nil {
		t.Fatal(err)
	}
	service.RefreshReadiness(context.Background())
	for _, testCase := range []struct {
		name    string
		request Request
		verify  func(Response) bool
	}{
		{
			name: "data accepts only prompt",
			request: Request{
				Operation: OperationExecuteData,
				Prompt:    "prompt",
			},
			verify: func(response Response) bool {
				return response.Result.HTML == "<html></html>" && response.Authorization == nil && response.Availability == ""
			},
		},
		{
			name: "availability is binary and read only",
			request: Request{
				Operation: OperationAvailability,
			},
			verify: func(response Response) bool {
				return response.Availability == AvailabilityAvailable && response.Authorization == nil && response.Authentication.State == ""
			},
		},
		{
			name: "unknown operation is rejected",
			request: Request{
				Operation: "control.logout",
			},
			verify: func(response Response) bool {
				return response.Result.Unavailable && response.Authorization == nil && response.Events == nil
			},
		},
		{
			name: "control rejects arbitrary prompt",
			request: Request{
				Operation: OperationGetAuthStatus,
				Prompt:    "codex login",
			},
			verify: func(response Response) bool { return response.Result.Unavailable && response.Authorization == nil },
		},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			if response := service.Handle(context.Background(), testCase.request); !testCase.verify(response) {
				t.Fatalf("response=%+v", response)
			}
		})
	}
}
