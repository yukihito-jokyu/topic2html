//go:build !e2e

package main

import (
	"bytes"
	"context"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/pem"
	"errors"
	"io"
	"math/big"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/yukihito-jokyu/topic2html/backend/apperr"
	domainauth "github.com/yukihito-jokyu/topic2html/backend/domain/auth"
	domaingeneration "github.com/yukihito-jokyu/topic2html/backend/domain/generation"
	"github.com/yukihito-jokyu/topic2html/backend/repository/codex"
	"github.com/yukihito-jokyu/topic2html/backend/repository/security"
	usecaseauth "github.com/yukihito-jokyu/topic2html/backend/usecase/auth"
	usecasegeneration "github.com/yukihito-jokyu/topic2html/backend/usecase/generation"
)

func TestStart(t *testing.T) {
	originalLoadEnvironment, originalRunServer, originalLookup, originalListen, originalWriter, originalExit := loadEnvironment, runServer, lookupEnvironment, listenAndServe, serverLogWriter, exitProcess
	t.Cleanup(func() {
		loadEnvironment, runServer, lookupEnvironment, listenAndServe, serverLogWriter, exitProcess = originalLoadEnvironment, originalRunServer, originalLookup, originalListen, originalWriter, originalExit
	})
	serverLogWriter = &discardWriter{}
	lookupEnvironment = func(string) (string, bool) { return "", false }
	listenAndServe = func(*http.Server) error { return nil }
	for _, testCase := range []struct {
		name      string
		loadError error
		runError  error
		wantExits int
	}{
		{name: "environment load failure", loadError: errors.New("load failed"), wantExits: 1},
		{name: "server run failure", runError: errors.New("run failed"), wantExits: 1},
		{name: "success"},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			exits := 0
			loadEnvironment = func() error { return testCase.loadError }
			runServer = func(LookupEnv, func(*http.Server) error) error { return testCase.runError }
			exitProcess = func(int) { exits++ }
			main()
			if exits != testCase.wantExits {
				t.Fatalf("exits=%d want=%d", exits, testCase.wantExits)
			}
		})
	}
}

func TestStartLogsConfigurationKeyWithoutValue(t *testing.T) {
	originalLoadEnvironment, originalRunServer, originalWriter, originalExit := loadEnvironment, runServer, serverLogWriter, exitProcess
	t.Cleanup(func() {
		loadEnvironment, runServer, serverLogWriter, exitProcess = originalLoadEnvironment, originalRunServer, originalWriter, originalExit
	})
	var output bytes.Buffer
	serverLogWriter = &output
	loadEnvironment = func() error { return nil }
	runServer = func(LookupEnv, func(*http.Server) error) error {
		return apperr.NewInvalidConfiguration("TOPIC2HTML_GOOGLE_CLIENT_SECRET")
	}
	exitProcess = func(int) {}

	start()

	if !bytes.Contains(output.Bytes(), []byte(`"configuration_key":"TOPIC2HTML_GOOGLE_CLIENT_SECRET"`)) {
		t.Fatalf("log=%s", output.String())
	}
	if bytes.Contains(output.Bytes(), []byte("test-client-secret")) {
		t.Fatalf("secret was logged: %s", output.String())
	}
}

func TestLoadDotEnv(t *testing.T) {
	tests := []struct {
		name      string
		responses map[string]error
		wantCalls []string
		wantError bool
	}{
		{name: "first file exists", responses: map[string]error{"../.env": nil}, wantCalls: []string{"../.env"}},
		{name: "second file exists", responses: map[string]error{"../.env": os.ErrNotExist, ".env": nil}, wantCalls: []string{"../.env", ".env"}},
		{name: "no files", responses: map[string]error{"../.env": os.ErrNotExist, ".env": os.ErrNotExist}, wantCalls: []string{"../.env", ".env"}},
		{name: "first read failure", responses: map[string]error{"../.env": errors.New("read failed")}, wantCalls: []string{"../.env"}, wantError: true},
	}
	for _, testCase := range tests {
		t.Run(testCase.name, func(t *testing.T) {
			var calls []string
			err := loadDotEnv(func(filename string) error {
				calls = append(calls, filename)
				return testCase.responses[filename]
			})
			if (err != nil) != testCase.wantError {
				t.Fatalf("error=%v wantError=%t", err, testCase.wantError)
			}
			if len(calls) != len(testCase.wantCalls) {
				t.Fatalf("calls=%v want=%v", calls, testCase.wantCalls)
			}
		})
	}
}

func TestLoadEnvironmentFile(t *testing.T) {
	originalLoader := loadDotEnvFile
	t.Cleanup(func() { loadDotEnvFile = originalLoader })
	loadDotEnvFile = func(string) error { return os.ErrNotExist }
	if err := loadEnvironmentFile(); err != nil {
		t.Fatal(err)
	}
	if err := defaultLoadDotEnvFile(filepath.Join(t.TempDir(), "missing.env")); err == nil {
		t.Fatal("defaultLoadDotEnvFile() succeeded")
	}
}

func TestRunWithDependencies(t *testing.T) {
	tlsMaterial := newBackendTLSMaterial(t)
	validEnv := validEnvironment()
	validEnv["BACKEND_CLIENT_CERTIFICATE_REF"] = tlsMaterial.cert
	validEnv["BACKEND_CLIENT_PRIVATE_KEY_REF"] = tlsMaterial.key
	validEnv["BROKER_SERVER_TRUST_CA_REF"] = tlsMaterial.ca
	tests := []struct {
		name       string
		configure  func(dependencies *dependencies, env map[string]string)
		serveError error
		wantError  bool
		wantServed bool
	}{
		{name: "success", wantServed: true},
		{name: "server closed", serveError: http.ErrServerClosed, wantServed: true},
		{name: "invalid configuration", configure: func(_ *dependencies, env map[string]string) { delete(env, "TOPIC2HTML_GOOGLE_CLIENT_ID") }, wantError: true},
		{name: "broker unavailable", configure: func(d *dependencies, _ map[string]string) {
			d.verifyBroker = func(context.Context, codex.ClientConfig) error { return errors.New("unavailable") }
		}, wantError: true},
		{name: "database unavailable", configure: func(d *dependencies, _ map[string]string) {
			d.newPool = func(context.Context, string) (*pgxpool.Pool, error) { return nil, errors.New("unavailable") }
		}, wantError: true},
		{name: "protection unavailable", configure: func(d *dependencies, _ map[string]string) {
			d.newProtection = func(string) (*security.Service, error) { return nil, errors.New("unavailable") }
		}, wantError: true},
		{name: "authentication service failure", configure: func(d *dependencies, _ map[string]string) {
			d.newService = func(usecaseauth.Dependencies, string, string) (*usecaseauth.Service, error) {
				return nil, errors.New("service failed")
			}
		}, wantError: true},
		{name: "generation service unavailable", configure: func(d *dependencies, _ map[string]string) {
			d.newGenerationService = func(usecasegeneration.Store, codex.ClientConfig) (*usecasegeneration.Service, error) {
				return nil, errors.New("unavailable")
			}
		}, wantError: true},
		{name: "broker client material invalid", configure: func(_ *dependencies, env map[string]string) { env["BACKEND_CLIENT_CERTIFICATE_REF"] = "missing" }, wantError: true},
		{name: "codex authentication service unavailable", configure: func(d *dependencies, _ map[string]string) {
			d.newCodexAuthenticationService = func(usecaseauth.CodexAuthenticationBroker, usecaseauth.AuthenticationAuditStore) (*usecaseauth.CodexAuthenticationService, error) {
				return nil, errors.New("unavailable")
			}
		}, wantError: true},
		{name: "serve failure", serveError: errors.New("serve failed"), wantError: true, wantServed: true},
	}
	for _, testCase := range tests {
		t.Run(testCase.name, func(t *testing.T) {
			env := mapsClone(validEnv)
			dependencies := testDependencies()
			if testCase.configure != nil {
				testCase.configure(&dependencies, env)
			}
			served := false
			err := runWithDependencies(lookup(env), func(server *http.Server) error {
				served = true
				if server.Addr != "127.0.0.1:8080" || server.Handler == nil || server.ReadHeaderTimeout != 5*time.Second {
					t.Fatalf("server=%+v", server)
				}
				return testCase.serveError
			}, dependencies)
			if (err != nil) != testCase.wantError || served != testCase.wantServed {
				t.Fatalf("error=%v served=%t", err, served)
			}
		})
	}
}

func TestServeConfigured(t *testing.T) {
	originalListenTLS := listenAndServeTLS
	t.Cleanup(func() { listenAndServeTLS = originalListenTLS })
	server := &http.Server{}
	calledHTTP := false
	if err := serveConfigured(server, Config{}, func(actual *http.Server) error {
		calledHTTP = actual == server
		return nil
	}); err != nil || !calledHTTP {
		t.Fatalf("HTTP serve error=%v called=%t", err, calledHTTP)
	}
	calledTLS := false
	listenAndServeTLS = func(actual *http.Server, certificateRef, privateKeyRef string) error {
		calledTLS = actual == server && certificateRef == "certificate" && privateKeyRef == "key"
		return errors.New("TLS failure")
	}
	if err := serveConfigured(server, Config{TLSCertificateRef: "certificate", TLSPrivateKeyRef: "key"}, func(*http.Server) error {
		t.Fatal("HTTP serve called for TLS configuration")
		return nil
	}); err == nil || !calledTLS {
		t.Fatalf("TLS serve error=%v called=%t", err, calledTLS)
	}
}

func TestStaticAssets(t *testing.T) {
	if staticAssets("") != nil {
		t.Fatal("empty static directory returned assets")
	}
	if staticAssets("/assets") == nil {
		t.Fatal("configured static directory returned nil")
	}
}

func TestProductionDependencies(t *testing.T) {
	dependencies := productionDependencies()
	if dependencies.newPool == nil || dependencies.closePool == nil || dependencies.newProtection == nil || dependencies.newService == nil || dependencies.newGenerationService == nil || dependencies.newCodexAuthenticationService == nil || dependencies.verifyBroker == nil {
		t.Fatal("production dependencies are incomplete")
	}
	if _, err := dependencies.newProtection(""); err == nil {
		t.Fatal("newProtection() succeeded with an empty key")
	}
	if _, err := dependencies.newProtection("test-protection-key"); err != nil {
		t.Fatal(err)
	}
	pool, err := dependencies.newPool(context.Background(), "postgres://app:password@broker:5432/topic2html") // #nosec G101 -- test-only DSN
	if err != nil {
		t.Fatal(err)
	}
	dependencies.closePool(pool)
	if _, err := dependencies.newService(usecaseauth.Dependencies{}, "https://admin.example.test", "admin@example.test"); err == nil {
		t.Fatal("newService() succeeded with missing dependencies")
	}
	if _, err := dependencies.newGenerationService(nil, codex.ClientConfig{}); err == nil {
		t.Fatal("newGenerationService() succeeded with invalid broker config")
	}
	material := newBackendTLSMaterial(t)
	generationService, err := dependencies.newGenerationService(testGenerationStore{}, codex.ClientConfig{
		Endpoint:       "broker:8443",
		ServerIdentity: codex.BrokerServerIdentity,
		CertificateRef: material.cert,
		PrivateKeyRef:  material.key,
		TrustCARef:     material.ca,
		ReadFile:       os.ReadFile,
	})
	if err != nil {
		t.Fatal(err)
	}
	prepared, err := generationService.Prepare(context.Background(), usecasegeneration.Input{Kind: "initial", Topic: stringPointer("topic")})
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	if _, err := generationService.Execute(ctx, prepared); err != nil {
		t.Fatal(err)
	}
}

func TestRunRejectsInvalidConfiguration(t *testing.T) {
	if err := run(func(string) (string, bool) { return "", false }, func(*http.Server) error { return nil }); err == nil {
		t.Fatal("run() succeeded")
	}
}

func TestVerifyBrokerEndpoint(t *testing.T) {
	t.Run("default dial observes canceled context", func(t *testing.T) {
		ctx, cancel := context.WithCancel(context.Background())
		cancel()
		if _, err := defaultDialBroker(ctx, "broker:8443", &tls.Config{}); err == nil {
			t.Fatal("defaultDialBroker() succeeded")
		}
	})
	t.Run("rejects invalid client configuration", func(t *testing.T) {
		if err := verifyBrokerEndpoint(context.Background(), codex.ClientConfig{}); err == nil {
			t.Fatal("verifyBrokerEndpoint() succeeded")
		}
	})
	t.Run("closes verified connection", func(t *testing.T) {
		material := newBackendTLSMaterial(t)
		originalDial := dialBroker
		t.Cleanup(func() { dialBroker = originalDial })
		client, peer := net.Pipe()
		t.Cleanup(func() { _ = peer.Close() })
		dialBroker = func(_ context.Context, endpoint string, configuration *tls.Config) (net.Conn, error) {
			if endpoint != "broker:8443" || configuration == nil || configuration.ServerName != codex.BrokerServerIdentity {
				t.Fatalf("endpoint=%q configuration=%+v", endpoint, configuration)
			}
			return client, nil
		}
		if err := verifyBrokerEndpoint(context.Background(), codex.ClientConfig{
			Endpoint:       "broker:8443",
			ServerIdentity: codex.BrokerServerIdentity,
			CertificateRef: material.cert,
			PrivateKeyRef:  material.key,
			TrustCARef:     material.ca,
			ReadFile:       os.ReadFile,
		}); err != nil {
			t.Fatal(err)
		}
		buffer := make([]byte, 1)
		if _, err := peer.Read(buffer); !errors.Is(err, net.ErrClosed) && !errors.Is(err, io.EOF) {
			t.Fatalf("peer read error=%v", err)
		}
	})
	t.Run("rejects dial failure", func(t *testing.T) {
		material := newBackendTLSMaterial(t)
		originalDial := dialBroker
		t.Cleanup(func() { dialBroker = originalDial })
		dialBroker = func(context.Context, string, *tls.Config) (net.Conn, error) { return nil, errors.New("dial failed") }
		if err := verifyBrokerEndpoint(context.Background(), codex.ClientConfig{
			Endpoint:       "broker:8443",
			ServerIdentity: codex.BrokerServerIdentity,
			CertificateRef: material.cert,
			PrivateKeyRef:  material.key,
			TrustCARef:     material.ca,
			ReadFile:       os.ReadFile,
		}); err == nil {
			t.Fatal("verifyBrokerEndpoint() succeeded")
		}
	})
}

func TestCodexAuthenticationAdapter(t *testing.T) {
	adapter := codexAuthenticationAdapter{client: testCodexAuthenticationClient{}}
	if status := adapter.AuthenticationStatus(context.Background()); status.State != usecaseauth.CodexAuthenticationUnavailable {
		t.Fatalf("status=%+v", status)
	}
	if _, _, ok := adapter.StartAuthentication(context.Background(), "attempt"); ok {
		t.Fatal("StartAuthentication() succeeded")
	}
	if _, ok := adapter.AuthenticationAttempt(context.Background(), "attempt"); ok {
		t.Fatal("AuthenticationAttempt() succeeded")
	}
	if _, ok := adapter.CancelAuthentication(context.Background(), "attempt"); ok {
		t.Fatal("CancelAuthentication() succeeded")
	}
	if events := adapter.ReconcileAuthentication(context.Background()); len(events) != 0 {
		t.Fatalf("events=%v", events)
	}
	if adapter.AcknowledgeAuthentication(context.Background(), "attempt", "completed") {
		t.Fatal("AcknowledgeAuthentication() succeeded")
	}
	status := authenticationStatus(codex.AuthenticationStatus{AttemptID: "attempt", State: codex.AuthenticationReady, ChangedAt: time.Unix(1, 0)})
	if status.AttemptID != "attempt" || status.State != usecaseauth.CodexAuthenticationReady || !status.ChangedAt.Equal(time.Unix(1, 0)) {
		t.Fatalf("status=%+v", status)
	}
}

func TestCodexAuthenticationAdapterReconcilesTerminalEvents(t *testing.T) {
	adapter := codexAuthenticationAdapter{client: testCodexAuthenticationClient{events: []codex.TerminalAuthenticationEvent{{
		AttemptID:          "attempt",
		EventCode:          "completed",
		SafeClassification: "ready",
		OccurredAt:         time.Unix(1, 0),
	}}}}
	events := adapter.ReconcileAuthentication(context.Background())
	if len(events) != 1 || events[0].AttemptID != "attempt" || events[0].EventCode != "completed" || events[0].SafeClassification != "ready" || !events[0].OccurredAt.Equal(time.Unix(1, 0)) {
		t.Fatalf("events=%+v", events)
	}
}

func TestReconcileCodexAuthentication(t *testing.T) {
	original := codexAuthenticationReconcileInterval
	t.Cleanup(func() { codexAuthenticationReconcileInterval = original })
	codexAuthenticationReconcileInterval = time.Millisecond
	service, err := usecaseauth.NewCodexAuthenticationService(codexAuthenticationAdapter{client: testCodexAuthenticationClient{}}, testAuthenticationAuditStore{})
	if err != nil {
		t.Fatal(err)
	}
	context, cancel := context.WithCancel(context.Background())
	done := make(chan struct{})
	go func() {
		reconcileCodexAuthentication(context, service)
		close(done)
	}()
	time.Sleep(2 * time.Millisecond)
	cancel()
	<-done
	reconcileCodexAuthentication(context, nil)
}

func TestVersionSource(t *testing.T) {
	if _, found, err := versionSource().FindApprovedHTML(context.Background(), "version"); err != nil || found {
		t.Fatalf("found=%t error=%v", found, err)
	}
}

type discardWriter struct{}

func (*discardWriter) Write(value []byte) (int, error) { return len(value), nil }

type tlsMaterial struct {
	cert string
	key  string
	ca   string
}

func newBackendTLSMaterial(t *testing.T) tlsMaterial {
	t.Helper()
	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	template := &x509.Certificate{
		SerialNumber:          big.NewInt(time.Now().UnixNano()),
		Subject:               pkix.Name{CommonName: codex.BackendClientIdentity},
		DNSNames:              []string{codex.BackendClientIdentity},
		NotBefore:             time.Now().Add(-time.Minute),
		NotAfter:              time.Now().Add(time.Hour),
		KeyUsage:              x509.KeyUsageDigitalSignature | x509.KeyUsageCertSign,
		IsCA:                  true,
		BasicConstraintsValid: true,
	}
	der, err := x509.CreateCertificate(rand.Reader, template, template, &key.PublicKey, key)
	if err != nil {
		t.Fatal(err)
	}
	directory := t.TempDir()
	material := tlsMaterial{cert: filepath.Join(directory, "cert.pem"), key: filepath.Join(directory, "key.pem"), ca: filepath.Join(directory, "ca.pem")}
	writeTestPEM(t, material.cert, "CERTIFICATE", der)
	privateKey, err := x509.MarshalECPrivateKey(key)
	if err != nil {
		t.Fatal(err)
	}
	writeTestPEM(t, material.key, "EC PRIVATE KEY", privateKey)
	writeTestPEM(t, material.ca, "CERTIFICATE", der)
	return material
}

func writeTestPEM(t *testing.T, path, kind string, value []byte) {
	t.Helper()
	if err := os.WriteFile(path, pem.EncodeToMemory(&pem.Block{Type: kind, Bytes: value}), 0600); err != nil {
		t.Fatal(err)
	}
}

func testDependencies() dependencies {
	return dependencies{
		newPool:       func(context.Context, string) (*pgxpool.Pool, error) { return &pgxpool.Pool{}, nil },
		closePool:     func(*pgxpool.Pool) {},
		newProtection: func(string) (*security.Service, error) { return &security.Service{}, nil },
		newService: func(usecaseauth.Dependencies, string, string) (*usecaseauth.Service, error) {
			return &usecaseauth.Service{}, nil
		},
		newGenerationService: func(usecasegeneration.Store, codex.ClientConfig) (*usecasegeneration.Service, error) {
			return &usecasegeneration.Service{}, nil
		},
		newCodexAuthenticationService: func(usecaseauth.CodexAuthenticationBroker, usecaseauth.AuthenticationAuditStore) (*usecaseauth.CodexAuthenticationService, error) {
			return &usecaseauth.CodexAuthenticationService{}, nil
		},
		verifyBroker: func(context.Context, codex.ClientConfig) error { return nil },
	}
}

func mapsClone(values map[string]string) map[string]string {
	cloned := make(map[string]string, len(values))
	for key, value := range values {
		cloned[key] = value
	}
	return cloned
}

type testGenerationStore struct{}

func (testGenerationStore) CreateRunningGenerationRequest(context.Context, domaingeneration.Request) error {
	return nil
}
func (testGenerationStore) RecordFailedGenerationAttempt(context.Context, domaingeneration.Attempt) error {
	return nil
}
func (testGenerationStore) CompleteGenerationSucceeded(context.Context, domaingeneration.Attempt, domaingeneration.Candidate, time.Time) error {
	return nil
}
func (testGenerationStore) CompleteGenerationFailed(context.Context, domaingeneration.Attempt, time.Time) error {
	return nil
}
func (testGenerationStore) CompleteGenerationInterrupted(context.Context, domaingeneration.Attempt, time.Time) error {
	return nil
}
func (testGenerationStore) CompleteGenerationRejected(context.Context, string, time.Time) error {
	return nil
}

func stringPointer(value string) *string { return &value }

type testCodexAuthenticationClient struct {
	events []codex.TerminalAuthenticationEvent
}

type testAuthenticationAuditStore struct{}

func (testAuthenticationAuditStore) RecordCodexAuthenticationAuditEvent(context.Context, domainauth.AuthenticationAuditEvent) (bool, error) {
	return true, nil
}

func (testCodexAuthenticationClient) AuthenticationStatus(context.Context) codex.AuthenticationStatus {
	return codex.AuthenticationStatus{State: codex.AuthenticationUnavailable}
}
func (testCodexAuthenticationClient) StartAuthentication(context.Context, string) (codex.DeviceAuthorization, codex.AuthenticationStatus, bool) {
	return codex.DeviceAuthorization{}, codex.AuthenticationStatus{State: codex.AuthenticationUnavailable}, false
}
func (testCodexAuthenticationClient) AuthenticationAttempt(context.Context, string) (codex.AuthenticationStatus, bool) {
	return codex.AuthenticationStatus{State: codex.AuthenticationUnavailable}, false
}
func (testCodexAuthenticationClient) CancelAuthentication(context.Context, string) (codex.AuthenticationStatus, bool) {
	return codex.AuthenticationStatus{State: codex.AuthenticationUnavailable}, false
}
func (c testCodexAuthenticationClient) ReconcileAuthentication(context.Context) []codex.TerminalAuthenticationEvent {
	return c.events
}
func (testCodexAuthenticationClient) AcknowledgeAuthentication(context.Context, string, string) bool {
	return false
}
