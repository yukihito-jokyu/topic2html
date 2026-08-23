package codex

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"errors"
	"net"
	"strings"
	"testing"
	"time"
)

func TestClientOperationsAndFailures(t *testing.T) {
	now := time.Date(2026, 8, 22, 0, 0, 0, 0, time.UTC)
	responses := map[Operation]Response{
		OperationExecuteData:     {Result: Result{HTML: "<html>"}},
		OperationAvailability:    {Availability: AvailabilityAvailable},
		OperationGetAuthStatus:   {Authentication: AuthenticationStatus{State: AuthenticationReady}},
		OperationStartAuth:       {Authorization: &DeviceAuthorization{UserCode: "CODE"}, Authentication: AuthenticationStatus{State: AuthenticationAuthenticating}},
		OperationGetAuthAttempt:  {Authentication: AuthenticationStatus{State: AuthenticationReady}},
		OperationCancelAuth:      {Authentication: AuthenticationStatus{State: AuthenticationCancelled}},
		OperationReconcileAuth:   {Events: []TerminalAuthenticationEvent{{AttemptID: "attempt", EventCode: "cancelled", OccurredAt: now}}},
		OperationAcknowledgeAuth: {Acknowledged: true},
	}
	client := clientWithResponses(t, responses)
	if client.Endpoint() != "broker:8443" || client.TLSConfig() == nil || client.TLSConfig() == client.tls {
		t.Fatal("client accessors did not return configured copies")
	}
	if (*Client)(nil).TLSConfig() != nil {
		t.Fatal("nil TLS config was returned")
	}
	if got := client.Execute(context.Background(), "prompt"); got.HTML != "<html>" {
		t.Fatalf("execute=%+v", got)
	}
	if got := client.Availability(context.Background()); got != AvailabilityAvailable {
		t.Fatalf("availability=%q", got)
	}
	if got := client.AuthenticationStatus(context.Background()); got.State != AuthenticationReady {
		t.Fatalf("status=%+v", got)
	}
	if authorization, status, ok := client.StartAuthentication(context.Background(), "attempt"); !ok || authorization.UserCode != "CODE" || status.State != AuthenticationAuthenticating {
		t.Fatalf("start=%+v status=%+v ok=%t", authorization, status, ok)
	}
	if status, ok := client.AuthenticationAttempt(context.Background(), "attempt"); !ok || status.State != AuthenticationReady {
		t.Fatalf("attempt=%+v ok=%t", status, ok)
	}
	if status, ok := client.CancelAuthentication(context.Background(), "attempt"); !ok || status.State != AuthenticationCancelled {
		t.Fatalf("cancel=%+v ok=%t", status, ok)
	}
	if events := client.ReconcileAuthentication(context.Background()); len(events) != 1 || events[0].OccurredAt != now {
		t.Fatalf("events=%+v", events)
	}
	if !client.AcknowledgeAuthentication(context.Background(), "attempt", "cancelled") {
		t.Fatal("acknowledge failed")
	}

	for _, client := range []*Client{nil, {tls: &tls.Config{}, dial: func(context.Context, string, string, *tls.Config) (net.Conn, error) { return nil, errors.New("down") }}} {
		if got := client.Execute(context.Background(), "prompt"); !got.Unavailable {
			t.Fatalf("execute failure=%+v", got)
		}
		if client.Availability(context.Background()) != AvailabilityUnavailable || client.AuthenticationStatus(context.Background()).State != AuthenticationUnavailable {
			t.Fatal("failure was not fail closed")
		}
		if _, _, ok := client.StartAuthentication(context.Background(), "attempt"); ok {
			t.Fatal("unavailable start succeeded")
		}
	}
	if (*Client)(nil).ReconcileAuthentication(context.Background()) != nil {
		t.Fatal("failed reconcile returned events")
	}
	if got := (&Client{tls: &tls.Config{}}).Execute(context.Background(), " "); !got.Unavailable {
		t.Fatalf("invalid prompt=%+v", got)
	}
	if authorization, _, ok := clientWithResponses(t, map[Operation]Response{OperationStartAuth: {}}).StartAuthentication(context.Background(), "attempt"); !ok || authorization.UserCode != "" {
		t.Fatalf("structured missing authorization rejected=%t", ok)
	}
	if events := clientWithResponses(t, map[Operation]Response{}).ReconcileAuthentication(context.Background()); events != nil {
		t.Fatalf("failed reconcile=%+v", events)
	}
}

func clientWithResponses(t *testing.T, responses map[Operation]Response) *Client {
	t.Helper()
	return &Client{endpoint: "broker:8443", tls: &tls.Config{}, dial: func(_ context.Context, _ string, _ string, _ *tls.Config) (net.Conn, error) {
		client, server := net.Pipe()
		go func() {
			defer server.Close()
			var request Request
			if json.NewDecoder(server).Decode(&request) == nil {
				_ = json.NewEncoder(server).Encode(responses[request.Operation])
			}
		}()
		return client, nil
	}}
}

func TestClientCallRejectsWireFailures(t *testing.T) {
	for _, testCase := range []struct {
		name string
		dial func(context.Context, string, string, *tls.Config) (net.Conn, error)
	}{
		{name: "invalid request", dial: nil},
		{name: "dial failure", dial: func(context.Context, string, string, *tls.Config) (net.Conn, error) { return nil, errors.New("down") }},
		{name: "response failure", dial: func(context.Context, string, string, *tls.Config) (net.Conn, error) {
			client, server := net.Pipe()
			go server.Close()
			return client, nil
		}},
		{name: "invalid response", dial: func(context.Context, string, string, *tls.Config) (net.Conn, error) {
			client, server := net.Pipe()
			go func() {
				defer server.Close()
				var request Request
				if json.NewDecoder(server).Decode(&request) == nil {
					_, _ = server.Write([]byte("{"))
				}
			}()
			return client, nil
		}},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			client := &Client{tls: &tls.Config{}, dial: testCase.dial}
			request := Request{Operation: OperationAvailability}
			if testCase.name == "invalid request" {
				request = Request{}
			}
			if _, ok := client.call(context.Background(), request); ok {
				t.Fatal("call succeeded")
			}
		})
	}
}

func TestTLSLoadersAndNewClient(t *testing.T) {
	paths := map[string]string{
		"ca":         "testdata/client.pem",
		"server":     "testdata/server.pem",
		"server-key": "testdata/server.key",
		"client":     "testdata/client.pem",
		"client-key": "testdata/client.key",
	}
	readFile := readCodexTestData
	if _, err := LoadClientTLS("wrong", paths["client"], paths["client-key"], paths["ca"], readFile); err == nil {
		t.Fatal("wrong identity accepted")
	}
	if clientTLS, err := LoadClientTLS(BrokerServerIdentity, paths["client"], paths["client-key"], paths["ca"], readFile); err != nil || clientTLS.MinVersion != tls.VersionTLS13 || clientTLS.ServerName != BrokerServerIdentity {
		t.Fatalf("client tls=%+v err=%v", clientTLS, err)
	}
	if serverTLS, err := LoadServerTLS(paths["server"], paths["server-key"], paths["ca"], readFile); err != nil || serverTLS.ClientAuth != tls.RequireAndVerifyClientCert {
		t.Fatalf("server tls=%+v err=%v", serverTLS, err)
	}
	if _, err := LoadServerTLS(paths["client"], paths["client-key"], paths["ca"], readFile); err == nil {
		t.Fatal("wrong server identity accepted")
	}
	serverTLS, _ := LoadServerTLS(paths["server"], paths["server-key"], paths["ca"], readFile)
	if serverTLS.VerifyConnection(tls.ConnectionState{}) == nil {
		t.Fatal("missing client certificate accepted")
	}
	clientCertificate, err := tls.LoadX509KeyPair(paths["client"], paths["client-key"])
	if err != nil {
		t.Fatal(err)
	}
	clientLeaf, err := x509.ParseCertificate(clientCertificate.Certificate[0])
	if err != nil {
		t.Fatal(err)
	}
	if err := serverTLS.VerifyConnection(tls.ConnectionState{PeerCertificates: []*x509.Certificate{clientLeaf}}); err != nil {
		t.Fatal(err)
	}
	newClient, err := NewClient(ClientConfig{Endpoint: "broker:8443", ServerIdentity: BrokerServerIdentity, CertificateRef: paths["client"], PrivateKeyRef: paths["client-key"], TrustCARef: paths["ca"], ReadFile: readFile})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := newClient.dial(context.Background(), "tcp", "invalid.invalid:1", newClient.tls); err == nil {
		t.Fatal("unexpected broker dial")
	}
	if _, err := NewClient(ClientConfig{Endpoint: "localhost:8443"}); err == nil {
		t.Fatal("external endpoint accepted")
	}
	for _, testCase := range []struct {
		certificate, key, ca string
		read                 func(string) ([]byte, error)
	}{{}, {certificate: paths["client"], key: paths["client-key"], ca: paths["ca"], read: func(string) ([]byte, error) { return nil, errors.New("no") }}, {certificate: paths["server"], key: paths["server-key"], ca: paths["ca"], read: readFile}, {certificate: paths["client"], key: paths["client-key"], ca: paths["ca"], read: func(string) ([]byte, error) { return []byte("bad"), nil }}} {
		if _, err := LoadClientTLS(BrokerServerIdentity, testCase.certificate, testCase.key, testCase.ca, testCase.read); err == nil {
			t.Fatal("invalid materials accepted")
		}
	}
	if _, err := LoadClientTLS(BrokerServerIdentity, paths["client"], paths["server-key"], paths["ca"], readFile); err == nil {
		t.Fatal("mismatched certificate material accepted")
	}
	if _, err := LoadServerTLS(paths["server"], paths["server-key"], paths["ca"], func(string) ([]byte, error) { return nil, errors.New("no") }); err == nil {
		t.Fatal("missing server trust material accepted")
	}
	if _, err := loadTrustCA("", readFile); err == nil {
		t.Fatal("missing trust CA reference accepted")
	}
}

func readCodexTestData(reference string) ([]byte, error) {
	switch reference {
	case "testdata/client.pem":
		return codexClientCertificate, nil
	case "testdata/server.pem":
		return codexServerCertificate, nil
	default:
		return nil, errors.New("test fixture is unavailable")
	}
}

func TestPlaneServiceRemainingControlPaths(t *testing.T) {
	if _, err := NewPlaneService(nil, nil, nil); err == nil {
		t.Fatal("missing dependencies accepted")
	}
	broker, err := NewBroker(func() (Runner, error) { return &fakeRunner{}, nil })
	if err != nil {
		t.Fatal(err)
	}
	defer broker.Close()
	now := time.Date(2026, 8, 22, 0, 0, 0, 0, time.UTC)
	validAuthorization := DeviceAuthorization{VerificationURL: "https://example.test", UserCode: "CODE", ExpiresAt: now.Add(time.Hour), PollAfter: time.Second}
	for _, testCase := range []struct {
		name   string
		driver planeDriver
		cancel bool
		want   AuthenticationState
	}{
		{name: "cancel", driver: planeDriver{authorization: validAuthorization, status: AuthenticationStatus{State: AuthenticationAuthenticating}}, cancel: true, want: AuthenticationReauthRequired},
		{name: "status error", driver: planeDriver{authorization: validAuthorization, statusErr: errors.New("down")}, want: AuthenticationReauthRequired},
		{name: "invalid state", driver: planeDriver{authorization: validAuthorization, status: AuthenticationStatus{State: AuthenticationReady}}, want: AuthenticationReauthRequired},
		{name: "failed", driver: planeDriver{authorization: validAuthorization, status: AuthenticationStatus{State: AuthenticationFailed}}, want: AuthenticationReauthRequired},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			service, serviceErr := NewPlaneService(broker, &testCase.driver, &planeReadiness{})
			if serviceErr != nil {
				t.Fatal(serviceErr)
			}
			service.now = func() time.Time { return now }
			if _, _, startErr := service.StartAuthentication(context.Background(), "attempt"); startErr != nil {
				t.Fatal(startErr)
			}
			if testCase.cancel {
				if _, cancelErr := service.CancelAuthentication(context.Background(), "attempt"); cancelErr != nil || testCase.driver.cancels != 1 {
					t.Fatalf("cancel err=%v count=%d", cancelErr, testCase.driver.cancels)
				}
			} else {
				_ = service.AuthenticationState(context.Background())
			}
			if state := service.AuthenticationState(context.Background()); state.State != testCase.want {
				t.Fatalf("state=%+v", state)
			}
			if !service.AcknowledgeTerminalEvent("attempt", string(AuthenticationCancelled)) && testCase.cancel {
				t.Fatal("cancel event not acknowledged")
			}
		})
	}
	service, err := NewPlaneService(broker, &planeDriver{}, &planeReadiness{})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := service.CancelAuthentication(context.Background(), "missing"); err == nil {
		t.Fatal("missing cancellation accepted")
	}
	service.driver = &planeDriver{authorization: validAuthorization, status: AuthenticationStatus{State: AuthenticationAuthenticating}, cancelErr: errors.New("down")}
	service.now = func() time.Time { return now }
	if _, _, err := service.StartAuthentication(context.Background(), "attempt"); err != nil {
		t.Fatal(err)
	}
	if _, err := service.CancelAuthentication(context.Background(), "attempt"); err == nil {
		t.Fatal("driver cancellation failure accepted")
	}
	for _, authorization := range []DeviceAuthorization{
		{UserCode: "CODE", ExpiresAt: now.Add(time.Hour), PollAfter: time.Second},
		{VerificationURL: "https://example.test", UserCode: "CODE", ExpiresAt: now, PollAfter: time.Second},
		{VerificationURL: "https://example.test", UserCode: "CODE", ExpiresAt: now.Add(time.Hour)},
	} {
		invalid, invalidErr := NewPlaneService(broker, &planeDriver{authorization: authorization}, &planeReadiness{})
		if invalidErr != nil {
			t.Fatal(invalidErr)
		}
		invalid.now = func() time.Time { return now }
		if _, _, startErr := invalid.StartAuthentication(context.Background(), "invalid"); startErr == nil {
			t.Fatal("invalid authorization accepted")
		}
	}
	duplicate, duplicateErr := NewPlaneService(broker, &planeDriver{authorization: validAuthorization}, &planeReadiness{})
	if duplicateErr != nil {
		t.Fatal(duplicateErr)
	}
	duplicate.now = func() time.Time { return now }
	if _, _, startErr := duplicate.StartAuthentication(context.Background(), "same"); startErr != nil {
		t.Fatal(startErr)
	}
	duplicate.state = AuthenticationStatus{State: AuthenticationReauthRequired}
	if _, _, startErr := duplicate.StartAuthentication(context.Background(), "same"); startErr == nil {
		t.Fatal("duplicate attempt accepted")
	}
	if (*PlaneService)(nil).Availability() != AvailabilityUnavailable || (*PlaneService)(nil).ReconcileTerminalEvents() != nil || (*PlaneService)(nil).AcknowledgeTerminalEvent("attempt", "cancelled") {
		t.Fatal("nil service was not fail closed")
	}
	if (*PlaneService)(nil).AuthenticationState(context.Background()).State != AuthenticationUnavailable {
		t.Fatal("nil state was not unavailable")
	}
	if _, found := (*PlaneService)(nil).AuthenticationAttempt(context.Background(), "attempt"); found {
		t.Fatal("nil attempt was found")
	}
	if got := (*PlaneService)(nil).ExecuteData(context.Background(), "prompt"); !got.Unavailable {
		t.Fatalf("nil execution=%+v", got)
	}
}

func TestPlaneServiceHandleAllControlOperations(t *testing.T) {
	broker, err := NewBroker(func() (Runner, error) { return &fakeRunner{}, nil })
	if err != nil {
		t.Fatal(err)
	}
	defer broker.Close()
	now := time.Date(2026, 8, 22, 0, 0, 0, 0, time.UTC)
	driver := &planeDriver{authorization: DeviceAuthorization{VerificationURL: "https://example.test", UserCode: "CODE", ExpiresAt: now.Add(time.Hour), PollAfter: time.Second}, status: AuthenticationStatus{State: AuthenticationCancelled}}
	service, err := NewPlaneService(broker, driver, &planeReadiness{})
	if err != nil {
		t.Fatal(err)
	}
	service.now = func() time.Time { return now }
	start := service.Handle(context.Background(), Request{Operation: OperationStartAuth, AttemptID: "attempt"})
	if start.Authorization == nil {
		t.Fatal("start response missing")
	}
	if service.Handle(context.Background(), Request{Operation: OperationGetAuthStatus}).Authentication.State != AuthenticationReauthRequired {
		t.Fatal("status response")
	}
	if service.Handle(context.Background(), Request{Operation: OperationGetAuthAttempt, AttemptID: "missing"}).Authentication.State != AuthenticationUnavailable {
		t.Fatal("missing attempt")
	}
	if service.Handle(context.Background(), Request{Operation: OperationGetAuthAttempt, AttemptID: "attempt"}).Authentication.State != AuthenticationCancelled {
		t.Fatal("attempt response")
	}
	if service.Handle(context.Background(), Request{Operation: OperationCancelAuth, AttemptID: "attempt"}).Authentication.State != AuthenticationUnavailable {
		t.Fatal("cancel response")
	}
	if len(service.Handle(context.Background(), Request{Operation: OperationReconcileAuth}).Events) != 1 {
		t.Fatal("reconcile response")
	}
	if !service.Handle(context.Background(), Request{Operation: OperationAcknowledgeAuth, AttemptID: "attempt", EventCode: "cancelled"}).Acknowledged {
		t.Fatal("ack response")
	}
	if (*PlaneService)(nil).Handle(context.Background(), Request{}).Result.Unavailable != true {
		t.Fatal("nil handle")
	}
	if response := service.handleValid(context.Background(), Request{}); !response.Result.Unavailable {
		t.Fatalf("unknown operation response=%+v", response)
	}
	cancellable, cancellableErr := NewPlaneService(broker, &planeDriver{
		authorization: DeviceAuthorization{
			VerificationURL: "https://example.test",
			UserCode:        "CODE",
			ExpiresAt:       now.Add(time.Hour),
			PollAfter:       time.Second,
		},
		status: AuthenticationStatus{
			State: AuthenticationAuthenticating,
		},
	}, &planeReadiness{})
	if cancellableErr != nil {
		t.Fatal(cancellableErr)
	}
	cancellable.now = func() time.Time { return now }
	if _, _, startErr := cancellable.StartAuthentication(context.Background(), "cancellable"); startErr != nil {
		t.Fatal(startErr)
	}
	if response := cancellable.Handle(context.Background(), Request{
		Operation: OperationCancelAuth,
		AttemptID: "cancellable",
	}); response.Authentication.State != AuthenticationReauthRequired {
		t.Fatalf("cancel response=%+v", response)
	}
}

func TestPlaneServiceHandleFailsClosedForControlFailures(t *testing.T) {
	broker, err := NewBroker(func() (Runner, error) { return &fakeRunner{}, nil })
	if err != nil {
		t.Fatal(err)
	}
	defer broker.Close()
	validAuthorization := DeviceAuthorization{
		VerificationURL: "https://example.test",
		UserCode:        "CODE",
		ExpiresAt:       time.Now().Add(time.Hour),
		PollAfter:       time.Second,
	}
	for _, testCase := range []struct {
		name    string
		driver  *planeDriver
		request Request
	}{
		{name: "start failure", driver: &planeDriver{startErr: errors.New("down")}, request: Request{Operation: OperationStartAuth, AttemptID: "attempt"}},
		{name: "missing attempt", driver: &planeDriver{}, request: Request{Operation: OperationGetAuthAttempt, AttemptID: "attempt"}},
		{name: "cancel failure", driver: &planeDriver{authorization: validAuthorization, status: AuthenticationStatus{State: AuthenticationAuthenticating}, cancelErr: errors.New("down")}, request: Request{Operation: OperationCancelAuth, AttemptID: "attempt"}},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			service, serviceErr := NewPlaneService(broker, testCase.driver, &planeReadiness{})
			if serviceErr != nil {
				t.Fatal(serviceErr)
			}
			if testCase.request.Operation == OperationCancelAuth {
				service.now = func() time.Time { return time.Now() }
				if _, _, startErr := service.StartAuthentication(context.Background(), testCase.request.AttemptID); startErr != nil {
					t.Fatal(startErr)
				}
			}
			if response := service.Handle(context.Background(), testCase.request); response.Authentication.State != AuthenticationUnavailable {
				t.Fatalf("response=%+v", response)
			}
		})
	}
}

func TestRunReadinessWire(t *testing.T) {
	for _, testCase := range []struct {
		name, input string
		cancelled   bool
		want        bool
	}{
		{name: "ready", input: `{"jsonrpc":"2.0","id":1,"result":{}}`, want: true},
		{name: "malformed", input: `{"id":1}`, want: false},
		{name: "cancelled", input: `{"jsonrpc":"2.0","id":1,"result":{}}`, cancelled: true, want: false},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			ctx := context.Background()
			if testCase.cancelled {
				var cancel context.CancelFunc
				ctx, cancel = context.WithCancel(ctx)
				cancel()
			}
			if got := RunReadinessWire(ctx, &closeBuffer{}, strings.NewReader(testCase.input), "v1"); got != testCase.want {
				t.Fatalf("got=%t", got)
			}
		})
	}
	if RunReadinessWire(context.Background(), failingWriter{}, strings.NewReader(`{"jsonrpc":"2.0","id":1,"result":{}}`), "v1") {
		t.Fatal("readiness accepted write failure")
	}
}
