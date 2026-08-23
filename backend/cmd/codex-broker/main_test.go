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
	"encoding/json"
	"encoding/pem"
	"errors"
	"io"
	"math/big"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"strconv"
	"strings"
	"syscall"
	"testing"
	"time"

	"github.com/yukihito-jokyu/topic2html/backend/repository/codex"
)

type tlsMaterial struct{ cert, key, ca string }

type testCloser struct{ closed bool }

type failingListener struct{}

func (failingListener) Accept() (net.Conn, error) { return nil, errors.New("accept") }
func (failingListener) Close() error              { return nil }
func (failingListener) Addr() net.Addr            { return &net.TCPAddr{} }

type stringReadCloser struct{ *strings.Reader }

func (stringReadCloser) Close() error { return nil }

type notifyingReadCloser struct {
	io.Reader
	closed chan struct{}
}

func (r notifyingReadCloser) Close() error {
	close(r.closed)

	return nil
}

type readyDriver struct{}

func (readyDriver) Start(context.Context, string) (codex.DeviceAuthorization, error) {
	return codex.DeviceAuthorization{}, errors.New("not used")
}
func (readyDriver) Status(context.Context, string) (codex.AuthenticationStatus, error) {
	return codex.AuthenticationStatus{}, errors.New("not used")
}
func (readyDriver) Cancel(context.Context, string) error { return errors.New("not used") }

type readyChecker struct{}

func (readyChecker) CheckCLI(context.Context) error       { return nil }
func (readyChecker) CheckAppServer(context.Context) error { return nil }

func readyPlanes(t *testing.T, broker *codex.Broker) *codex.PlaneService {
	t.Helper()
	planes, err := codex.NewPlaneService(broker, readyDriver{}, readyChecker{})
	if err != nil {
		t.Fatal(err)
	}
	planes.RefreshReadiness(context.Background())

	return planes
}

func (c *testCloser) Write(value []byte) (int, error) { return len(value), nil }
func (*testCloser) Read([]byte) (int, error)          { return 0, io.EOF }
func (c *testCloser) Close() error {
	c.closed = true

	return nil
}

func TestBrokerListenerEndpoint(t *testing.T) {
	for _, testCase := range []struct {
		value string
		want  bool
	}{{":8443", true}, {"0.0.0.0:8443", true}, {"broker:8443", false}, {"8443", false}} {
		t.Run(testCase.value, func(t *testing.T) {
			if got := brokerListenerEndpoint(testCase.value); got != testCase.want {
				t.Fatalf("got %t", got)
			}
		})
	}
}

func TestMainEntrypointAndListenFailures(t *testing.T) {
	originalRun, originalExit := brokerRun, brokerExit
	t.Cleanup(func() { brokerRun, brokerExit = originalRun, originalExit })
	exited := false
	brokerRun = func(func(string) (string, bool), func(string, *tls.Config) (net.Listener, error), func(net.Listener, *codex.PlaneService) error) error {
		return errors.New("startup")
	}
	brokerExit = func(int) { exited = true }
	main()
	if !exited {
		t.Fatal("main did not exit on startup failure")
	}
	if _, err := listen("broker:8443", nil); err == nil {
		t.Fatal("listen accepted invalid configuration")
	}
	listener, err := net.Listen("tcp", "0.0.0.0:0")
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()
	endpoint := "0.0.0.0:" + strconv.Itoa(listener.Addr().(*net.TCPAddr).Port)
	if _, err := listen(endpoint, &tls.Config{MinVersion: tls.VersionTLS13}); err == nil {
		t.Fatal("listen accepted occupied endpoint")
	}
}

func TestDeviceAuthorizationEnvironmentIsFixed(t *testing.T) {
	got := deviceAuthorizationEnvironment("/var/lib/topic2html/codex")
	want := []string{
		"CODEX_HOME=/var/lib/topic2html/codex",
		"HTTP_PROXY=http://codex-egress-proxy:8080",
		"HTTPS_PROXY=http://codex-egress-proxy:8080",
		"NO_PROXY=",
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("deviceAuthorizationEnvironment() = %q, want %q", got, want)
	}
}

func TestMTLSListener(t *testing.T) {
	serverCA := newCA(t, "server-ca")
	clientCA := newCA(t, "client-ca")
	server := newLeaf(t, serverCA, codex.BrokerServerIdentity, time.Now().Add(-time.Minute), time.Now().Add(time.Hour))
	client := newLeaf(t, clientCA, codex.BackendClientIdentity, time.Now().Add(-time.Minute), time.Now().Add(time.Hour))
	serverTLS, err := codex.LoadServerTLS(server.cert, server.key, clientCA.ca, os.ReadFile)
	if err != nil {
		t.Fatal(err)
	}
	listener, err := listen(":0", serverTLS)
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()
	broker, err := codex.NewBroker(func() (codex.Runner, error) { return testRunner{}, nil })
	if err != nil {
		t.Fatal(err)
	}
	defer broker.Close()
	planes := readyPlanes(t, broker)
	go func() { _ = serve(listener, planes) }()
	endpoint := net.JoinHostPort("127.0.0.1", strconv.Itoa(listener.Addr().(*net.TCPAddr).Port))
	validClient, err := codex.LoadClientTLS(codex.BrokerServerIdentity, client.cert, client.key, serverCA.ca, os.ReadFile)
	if err != nil {
		t.Fatal(err)
	}
	connection, err := tls.Dial("tcp", endpoint, validClient)
	if err != nil {
		t.Fatal(err)
	}
	if err := json.NewEncoder(connection).Encode(codex.Request{Operation: codex.OperationExecuteData, Prompt: "prompt"}); err != nil {
		t.Fatal(err)
	}
	var response codex.Response
	if err := json.NewDecoder(connection).Decode(&response); err != nil || response.Result.HTML != "<html></html>" {
		t.Fatalf("response=%+v err=%v", response, err)
	}
	_ = connection.Close()

	for _, testCase := range []struct {
		name   string
		config *tls.Config
	}{
		{"certificateなし", &tls.Config{MinVersion: tls.VersionTLS13, RootCAs: validClient.RootCAs, ServerName: codex.BrokerServerIdentity}},
		{"不正CA", mustClientTLS(t, client, newCA(t, "wrong-ca").ca, codex.BrokerServerIdentity)},
		{"server identity不一致", wrongServerName(validClient)},
		{"期限切れclient証明書", rawClientTLS(t, newLeaf(t, clientCA, codex.BackendClientIdentity, time.Now().Add(-time.Hour), time.Now().Add(-time.Minute)), serverCA.ca)},
		{"client identity不一致", rawClientTLS(t, newLeaf(t, clientCA, "wrong-client", time.Now().Add(-time.Minute), time.Now().Add(time.Hour)), serverCA.ca)},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			connection, dialErr := tls.Dial("tcp", endpoint, testCase.config)
			if dialErr != nil {
				return
			}
			_ = json.NewEncoder(connection).Encode(codex.Request{Operation: codex.OperationExecuteData, Prompt: "prompt"})
			var response codex.Response
			if err := json.NewDecoder(connection).Decode(&response); err == nil {
				_ = connection.Close()
				t.Fatal("mTLS request succeeded")
			}
			_ = connection.Close()
		})
	}

	if err := listener.Close(); err != nil {
		t.Fatal(err)
	}
	restartedListener, err := listen(":"+strconv.Itoa(listener.Addr().(*net.TCPAddr).Port), serverTLS)
	if err != nil {
		t.Fatalf("broker restart: %v", err)
	}
	defer restartedListener.Close()
	go func() { _ = serve(restartedListener, planes) }()
	reconnected, err := tls.Dial("tcp", endpoint, validClient)
	if err != nil {
		t.Fatalf("broker restart reconnect: %v", err)
	}
	defer reconnected.Close()
	if err := json.NewEncoder(reconnected).Encode(codex.Request{Operation: codex.OperationExecuteData, Prompt: "after restart"}); err != nil {
		t.Fatal(err)
	}
	var reconnectedResponse codex.Response
	if err := json.NewDecoder(reconnected).Decode(&reconnectedResponse); err != nil || reconnectedResponse.Result.HTML != "<html></html>" {
		t.Fatalf("reconnected response=%+v err=%v", reconnectedResponse, err)
	}

	expiredServer := newLeaf(t, serverCA, codex.BrokerServerIdentity, time.Now().Add(-time.Hour), time.Now().Add(-time.Minute))
	if _, err := codex.LoadServerTLS(expiredServer.cert, expiredServer.key, clientCA.ca, os.ReadFile); err == nil {
		t.Fatal("expired certificate accepted")
	}
}

type testRunner struct{}

func (testRunner) Run(context.Context, string) codex.Result {
	return codex.Result{HTML: "<html></html>"}
}
func (testRunner) Close() codex.Result { return codex.Result{} }

func newCA(t *testing.T, name string) tlsMaterial {
	return newLeaf(t, tlsMaterial{}, name, time.Now().Add(-time.Minute), time.Now().Add(time.Hour))
}
func newLeaf(t *testing.T, issuer tlsMaterial, name string, from, until time.Time) tlsMaterial {
	t.Helper()
	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	template := &x509.Certificate{SerialNumber: big.NewInt(time.Now().UnixNano()), Subject: pkix.Name{CommonName: name}, DNSNames: []string{name}, NotBefore: from, NotAfter: until, KeyUsage: x509.KeyUsageDigitalSignature, BasicConstraintsValid: true}
	parent, signer := template, key
	if issuer.cert == "" {
		template.IsCA = true
		template.KeyUsage |= x509.KeyUsageCertSign
	} else {
		pemBytes, _ := os.ReadFile(issuer.cert)
		block, _ := pem.Decode(pemBytes)
		parent, err = x509.ParseCertificate(block.Bytes)
		if err != nil {
			t.Fatal(err)
		}
		keyBytes, _ := os.ReadFile(issuer.key)
		block, _ = pem.Decode(keyBytes)
		signer, err = x509.ParseECPrivateKey(block.Bytes)
		if err != nil {
			t.Fatal(err)
		}
	}
	der, err := x509.CreateCertificate(rand.Reader, template, parent, &key.PublicKey, signer)
	if err != nil {
		t.Fatal(err)
	}
	dir := t.TempDir()
	cert, keyPath, ca := filepath.Join(dir, "cert.pem"), filepath.Join(dir, "key.pem"), filepath.Join(dir, "ca.pem")
	writePEM(t, cert, "CERTIFICATE", der)
	private, _ := x509.MarshalECPrivateKey(key)
	writePEM(t, keyPath, "EC PRIVATE KEY", private)
	if issuer.cert == "" {
		writePEM(t, ca, "CERTIFICATE", der)
	} else {
		bytes, _ := os.ReadFile(issuer.ca)
		if err := os.WriteFile(ca, bytes, 0600); err != nil {
			t.Fatal(err)
		}
	}
	return tlsMaterial{cert, keyPath, ca}
}
func writePEM(t *testing.T, path, kind string, data []byte) {
	t.Helper()
	if err := os.WriteFile(path, pem.EncodeToMemory(&pem.Block{Type: kind, Bytes: data}), 0600); err != nil {
		t.Fatal(err)
	}
}
func mustClientTLS(t *testing.T, client tlsMaterial, ca, identity string) *tls.Config {
	t.Helper()
	config, err := codex.LoadClientTLS(identity, client.cert, client.key, ca, os.ReadFile)
	if err != nil {
		t.Fatal(err)
	}
	return config
}

func rawClientTLS(t *testing.T, client tlsMaterial, trustCA string) *tls.Config {
	t.Helper()
	certificate, err := tls.LoadX509KeyPair(client.cert, client.key)
	if err != nil {
		t.Fatal(err)
	}
	pemBytes, err := os.ReadFile(trustCA)
	if err != nil {
		t.Fatal(err)
	}
	roots := x509.NewCertPool()
	if !roots.AppendCertsFromPEM(pemBytes) {
		t.Fatal("trust CA is invalid")
	}
	return &tls.Config{
		MinVersion:   tls.VersionTLS13,
		Certificates: []tls.Certificate{certificate},
		RootCAs:      roots,
		ServerName:   codex.BrokerServerIdentity,
	}
}

func wrongServerName(config *tls.Config) *tls.Config {
	copy := config.Clone()
	copy.ServerName = "wrong-broker"

	return copy
}

func brokerConfigurationValues(t *testing.T) map[string]string {
	t.Helper()
	serverCA := newCA(t, "server-ca")
	clientCA := newCA(t, "client-ca")
	server := newLeaf(t, serverCA, codex.BrokerServerIdentity, time.Now().Add(-time.Minute), time.Now().Add(time.Hour))
	workdir := t.TempDir()
	if err := os.Chmod(workdir, 0700); err != nil {
		t.Fatal(err)
	}
	codexHome := t.TempDir()
	if err := os.Chmod(codexHome, 0700); err != nil {
		t.Fatal(err)
	}
	return map[string]string{
		brokerEndpointEnv:    ":8443",
		brokerCertificateEnv: server.cert,
		brokerPrivateKeyEnv:  server.key,
		backendTrustCAEnv:    clientCA.ca,
		appServerEnv:         "/bin/sh",
		workdirEnv:           workdir,
		codexHomeEnv:         codexHome,
	}
}

func TestLoadConfig(t *testing.T) {
	if _, err := loadConfig(nil); err == nil {
		t.Fatal("loadConfig(nil) succeeded")
	}
	values := brokerConfigurationValues(t)
	if _, err := loadConfig(environment(values)); err != nil {
		t.Fatal(err)
	}
	for _, key := range []string{brokerEndpointEnv, brokerCertificateEnv, brokerPrivateKeyEnv, backendTrustCAEnv, appServerEnv, workdirEnv, codexHomeEnv} {
		t.Run("requires "+key, func(t *testing.T) {
			copy := mapsClone(values)
			delete(copy, key)
			if _, err := loadConfig(environment(copy)); err == nil {
				t.Fatal("loadConfig() succeeded")
			}
		})
	}
	for _, mutate := range []func(map[string]string){
		func(values map[string]string) { values[brokerEndpointEnv] = "broker:8443" },
		func(values map[string]string) { values[brokerCertificateEnv] = "/missing/cert.pem" },
		func(values map[string]string) { values[appServerEnv] = "sh" },
		func(values map[string]string) { values[workdirEnv] = "/missing" },
		func(values map[string]string) { values[codexHomeEnv] = "/missing" },
	} {
		copy := mapsClone(values)
		mutate(copy)
		if _, err := loadConfig(environment(copy)); err == nil {
			t.Fatal("loadConfig() accepted unsafe configuration")
		}
	}
	for _, mutate := range []func(map[string]string){
		func(values map[string]string) { values[appServerEnv] = t.TempDir() },
		func(values map[string]string) { _ = os.Chmod(values[workdirEnv], 0755) },
	} {
		copy := mapsClone(values)
		mutate(copy)
		if _, err := loadConfig(environment(copy)); err == nil {
			t.Fatal("loadConfig() accepted unsafe file permissions")
		}
	}
}

func TestRunnerWireAndLifecycle(t *testing.T) {
	t.Run("wire結果を返す", func(t *testing.T) {
		if got := newRunner(runnerFixture(t)).Run(context.Background(), "prompt"); got.HTML != "<html></html>" {
			t.Fatalf("result=%+v", got)
		}
	})
	t.Run("close済みrunnerを実行しない", func(t *testing.T) {
		runner := newRunner(runnerFixture(t))
		if got := runner.Close(); !got.Unavailable {
			t.Fatalf("close=%+v", got)
		}
		if got := runner.Run(context.Background(), "prompt"); !got.Unavailable {
			t.Fatalf("result=%+v", got)
		}
	})
	t.Run("pipe作成失敗を安全に返す", func(t *testing.T) {
		originalCommand := newCommand
		t.Cleanup(func() { newCommand = originalCommand })
		newCommand = func(string, ...string) *exec.Cmd {
			command := exec.Command("/bin/sh")
			command.Stdin = bytes.NewBuffer(nil)
			return command
		}
		if got := newRunner(runnerFixture(t)).Run(context.Background(), "prompt"); !got.Unavailable {
			t.Fatalf("result=%+v", got)
		}
	})
	t.Run("closeは入出力を閉じる", func(t *testing.T) {
		runner := newRunner(runnerFixture(t))
		stdin, stdout := &testCloser{}, &testCloser{}
		runner.stdin, runner.stdout = stdin, stdout
		if got := runner.Close(); !got.Unavailable || !stdin.closed || !stdout.closed {
			t.Fatalf("close=%+v stdin=%t stdout=%t", got, stdin.closed, stdout.closed)
		}
	})
	t.Run("version不一致ではdata-planeを拒否する", func(t *testing.T) {
		configuration := runnerFixture(t)
		setFixtureVersion(t, configuration.executable, "0.0.0")
		if got := newRunner(configuration).Run(context.Background(), "prompt"); !got.Unavailable {
			t.Fatalf("result=%+v", got)
		}
	})
	t.Run("version確認後の同時closeと起動失敗を拒否する", func(t *testing.T) {
		configuration := runnerFixture(t)
		runner := newRunner(configuration)
		runner.Close()
		if got := runner.Run(context.Background(), "prompt"); !got.Unavailable {
			t.Fatalf("closed result=%+v", got)
		}

		configuration.executable = filepath.Join(configuration.workdir, "missing")
		if got := newRunner(configuration).Run(context.Background(), "prompt"); !got.Unavailable {
			t.Fatalf("missing result=%+v", got)
		}
	})
}

func TestCLIAuthenticationDriver(t *testing.T) {
	t.Run("nilと競合する開始を拒否する", func(t *testing.T) {
		var nilDriver *cliAuthenticationDriver
		if _, err := nilDriver.Start(context.Background(), "attempt-nil"); err == nil {
			t.Fatal("nil driver Start() succeeded")
		}
		driver := newCLIAuthenticationDriver(authenticationDriverFixture(t, "sleep"))
		if _, err := driver.Start(context.Background(), "attempt-duplicate"); err != nil {
			t.Fatal(err)
		}
		if _, err := driver.Start(context.Background(), "attempt-second"); err == nil {
			t.Fatal("concurrent Start() succeeded")
		}
		if err := driver.Cancel(context.Background(), "attempt-duplicate"); err != nil {
			t.Fatal(err)
		}
	})
	t.Run("開始値を抽出し取消時にprocessを終了する", func(t *testing.T) {
		driver := newCLIAuthenticationDriver(authenticationDriverFixture(t, "sleep"))
		authorization, err := driver.Start(context.Background(), "attempt-1")
		if err != nil || authorization.VerificationURL != "https://auth.example.invalid/device" || authorization.UserCode != "ABCD-EFGH" {
			t.Fatalf("authorization=%+v err=%v", authorization, err)
		}
		status, err := driver.Status(context.Background(), "attempt-1")
		if err != nil || status.State != codex.AuthenticationAuthenticating {
			t.Fatalf("status=%+v err=%v", status, err)
		}
		if err := driver.Cancel(context.Background(), "attempt-1"); err != nil {
			t.Fatal(err)
		}
		if _, err := driver.Status(context.Background(), "attempt-1"); err == nil {
			t.Fatal("cancelled attempt remained available")
		}
	})
	t.Run("認証完了後はdevice-auth processの終了前でもlogin statusで完了を判定する", func(t *testing.T) {
		configuration := authenticationDriverFixture(t, "status-poll")
		driver := newCLIAuthenticationDriver(configuration)
		if _, err := driver.Start(context.Background(), "attempt-status-poll"); err != nil {
			t.Fatal(err)
		}
		status, err := driver.Status(context.Background(), "attempt-status-poll")
		if err != nil || status.State != codex.AuthenticationAuthenticating {
			t.Fatalf("initial status=%+v err=%v", status, err)
		}
		if err := os.WriteFile(filepath.Join(configuration.codexHome, "complete"), []byte("ok"), 0600); err != nil {
			t.Fatal(err)
		}
		status, err = driver.Status(context.Background(), "attempt-status-poll")
		if err != nil || status.State != codex.AuthenticationCompleted {
			t.Fatalf("completed status=%+v err=%v", status, err)
		}
	})
	t.Run("終了後にlogin statusで完了を判定する", func(t *testing.T) {
		driver := newCLIAuthenticationDriver(authenticationDriverFixture(t, "complete"))
		if _, err := driver.Start(context.Background(), "attempt-2"); err != nil {
			t.Fatal(err)
		}
		var status codex.AuthenticationStatus
		for deadline := time.Now().Add(time.Second); time.Now().Before(deadline); {
			var err error
			status, err = driver.Status(context.Background(), "attempt-2")
			if err != nil {
				t.Fatal(err)
			}
			if status.State == codex.AuthenticationCompleted {
				break
			}
			time.Sleep(time.Millisecond)
		}
		if status.State != codex.AuthenticationCompleted {
			t.Fatalf("status=%+v", status)
		}
		if _, err := driver.Start(context.Background(), "attempt-2-retry"); err != nil {
			t.Fatalf("terminal attempt blocked retry: %v", err)
		}
	})
	t.Run("完了後のlogin status失敗は安全に失敗とする", func(t *testing.T) {
		driver := newCLIAuthenticationDriver(authenticationDriverFixture(t, "failed"))
		if _, err := driver.Start(context.Background(), "attempt-failed"); err != nil {
			t.Fatal(err)
		}
		var status codex.AuthenticationStatus
		for deadline := time.Now().Add(time.Second); time.Now().Before(deadline); {
			var err error
			status, err = driver.Status(context.Background(), "attempt-failed")
			if err != nil {
				t.Fatal(err)
			}
			if status.State == codex.AuthenticationFailed {
				break
			}
			time.Sleep(time.Millisecond)
		}
		if status.State != codex.AuthenticationFailed {
			t.Fatalf("status=%+v", status)
		}
	})
	t.Run("開始値を取得できない時はfail closedする", func(t *testing.T) {
		driver := newCLIAuthenticationDriver(authenticationDriverFixture(t, "invalid"))
		if _, err := driver.Start(context.Background(), "attempt-3"); err == nil {
			t.Fatal("Start() succeeded")
		}
	})
	t.Run("開始processが短命値を返さない時はcleanupして拒否する", func(t *testing.T) {
		if _, err := newCLIAuthenticationDriver(authenticationDriverFixture(t, "no-output")).Start(context.Background(), "attempt-no-output"); err == nil {
			t.Fatal("missing device authorization values succeeded")
		}
	})
	t.Run("version不一致では開始と状態をfail closedする", func(t *testing.T) {
		configuration := authenticationDriverFixture(t, "sleep")
		setFixtureVersion(t, configuration.executable, "0.0.0")
		if _, err := newCLIAuthenticationDriver(configuration).Start(context.Background(), "attempt-version"); err == nil {
			t.Fatal("version mismatch Start() succeeded")
		}

		configuration = authenticationDriverFixture(t, "sleep")
		driver := newCLIAuthenticationDriver(configuration)
		if _, err := driver.Start(context.Background(), "attempt-status-version"); err != nil {
			t.Fatal(err)
		}
		setFixtureVersion(t, configuration.executable, "0.0.0")
		status, err := driver.Status(context.Background(), "attempt-status-version")
		if err != nil || status.State != codex.AuthenticationFailed {
			t.Fatalf("status=%+v err=%v", status, err)
		}
	})
	t.Run("version確認後の同時開始と起動失敗を拒否する", func(t *testing.T) {
		configuration := authenticationDriverFixture(t, "sleep")
		originalVersion := newVersionCommand
		t.Cleanup(func() { newVersionCommand = originalVersion })
		newVersionCommand = func(ctx context.Context, _ string, _ ...string) *exec.Cmd {
			return exec.CommandContext(ctx, "/bin/sh", "-c", "sleep 0.05; echo 'codex-cli 0.149.0'")
		}
		driver := newCLIAuthenticationDriver(configuration)
		firstDone := make(chan error, 1)
		go func() {
			_, err := driver.Start(context.Background(), "attempt-concurrent-first")
			firstDone <- err
		}()
		time.Sleep(10 * time.Millisecond)
		if _, err := driver.Start(context.Background(), "attempt-concurrent-second"); err == nil {
			t.Fatal("concurrent post-version Start() succeeded")
		}
		if err := <-firstDone; err != nil {
			t.Fatal(err)
		}
		if err := driver.Cancel(context.Background(), "attempt-concurrent-first"); err != nil {
			t.Fatal(err)
		}

		originalCommand := newCommand
		t.Cleanup(func() { newCommand = originalCommand })
		newCommand = func(string, ...string) *exec.Cmd { return exec.Command("/missing") }
		if _, err := newCLIAuthenticationDriver(authenticationDriverFixture(t, "sleep")).Start(context.Background(), "attempt-missing"); err == nil {
			t.Fatal("missing CLI login command succeeded")
		}
	})
	t.Run("login statusもversion不一致を拒否する", func(t *testing.T) {
		configuration := authenticationDriverFixture(t, "complete")
		setFixtureVersion(t, configuration.executable, "0.0.0")
		if newCLIAuthenticationDriver(configuration).loginStatus(context.Background()) {
			t.Fatal("version mismatch login status succeeded")
		}
	})
	t.Run("存在しない試行とnil driverを拒否する", func(t *testing.T) {
		driver := newCLIAuthenticationDriver(authenticationDriverFixture(t, "complete"))
		if _, err := driver.Status(context.Background(), "missing"); err == nil {
			t.Fatal("missing Status() succeeded")
		}
		if err := driver.Cancel(context.Background(), "missing"); err == nil {
			t.Fatal("missing Cancel() succeeded")
		}
		var nilDriver *cliAuthenticationDriver
		if _, err := nilDriver.Status(context.Background(), "missing"); err == nil {
			t.Fatal("nil Status() succeeded")
		}
		if err := nilDriver.Cancel(context.Background(), "missing"); err == nil {
			t.Fatal("nil Cancel() succeeded")
		}
	})
	t.Run("期限切れはprocessを止める", func(t *testing.T) {
		driver := newCLIAuthenticationDriver(authenticationDriverFixture(t, "sleep"))
		driver.now = func() time.Time { return time.Unix(100, 0).UTC() }
		if _, err := driver.Start(context.Background(), "attempt-4"); err != nil {
			t.Fatal(err)
		}
		driver.now = func() time.Time { return time.Unix(100, 0).UTC().Add(deviceAuthorizationTTL + time.Second) }
		status, err := driver.Status(context.Background(), "attempt-4")
		if err != nil || status.State != codex.AuthenticationExpired {
			t.Fatalf("status=%+v err=%v", status, err)
		}
	})
}

func TestReadDeviceAuthorization(t *testing.T) {
	t.Run("ANSI表示装飾をURLから除去する", func(t *testing.T) {
		verificationURL := "https://auth.example.invalid/device"
		urlValue, userCode, err := readDeviceAuthorization(
			context.Background(),
			stringReadCloser{strings.NewReader("\x1b[36m" + verificationURL + "\x1b[0m\n")},
			stringReadCloser{strings.NewReader("")},
			make(chan struct{}),
		)
		if err != nil || urlValue != verificationURL || userCode != "" {
			t.Fatalf("url=%q userCode=%q err=%v", urlValue, userCode, err)
		}
	})
	t.Run("URLだけでも開始できる", func(t *testing.T) {
		verificationURL := "https://chatgpt.com/device/one-time-session"
		urlValue, userCode, err := readDeviceAuthorization(
			context.Background(),
			stringReadCloser{strings.NewReader(verificationURL + "\n")},
			stringReadCloser{strings.NewReader("")},
			make(chan struct{}),
		)
		if err != nil || urlValue != verificationURL || userCode != "" {
			t.Fatalf("url=%q userCode=%q err=%v", urlValue, userCode, err)
		}
	})
	t.Run("reader stops when its context is cancelled", func(t *testing.T) {
		context, cancel := context.WithCancel(context.Background())
		defer cancel()
		lines := make(chan string, 1)
		lines <- "occupied"
		closed := make(chan struct{})
		cancel()
		readDeviceAuthorizationLines(context, lines, notifyingReadCloser{Reader: strings.NewReader("line\n"), closed: closed})
		select {
		case <-closed:
		default:
			t.Fatal("reader was not closed")
		}
	})
	t.Run("context cancel", func(t *testing.T) {
		context, cancel := context.WithCancel(context.Background())
		cancel()
		reader, writer, err := os.Pipe()
		if err != nil {
			t.Fatal(err)
		}
		defer writer.Close()
		defer reader.Close()
		if _, _, err := readDeviceAuthorization(context, reader, reader, make(chan struct{})); err == nil {
			t.Fatal("readDeviceAuthorization() succeeded")
		}
	})
	t.Run("process ended and oversized output", func(t *testing.T) {
		ended := make(chan struct{})
		close(ended)
		if _, _, err := readDeviceAuthorization(context.Background(), stringReadCloser{strings.NewReader("")}, stringReadCloser{strings.NewReader("")}, ended); err == nil {
			t.Fatal("ended process succeeded")
		}
		oversized := strings.Repeat("x", 40*1024) + "\n" + strings.Repeat("x", 30*1024)
		if _, _, err := readDeviceAuthorization(context.Background(), stringReadCloser{strings.NewReader(oversized)}, stringReadCloser{strings.NewReader("")}, make(chan struct{})); err == nil {
			t.Fatal("oversized output succeeded")
		}
	})
	t.Run("startup timer expiry", func(t *testing.T) {
		original := newDeviceAuthTimer
		t.Cleanup(func() { newDeviceAuthTimer = original })
		newDeviceAuthTimer = func(time.Duration) *time.Timer { return time.NewTimer(0) }
		if _, _, err := readDeviceAuthorization(context.Background(), stringReadCloser{strings.NewReader("")}, stringReadCloser{strings.NewReader("")}, make(chan struct{})); err == nil {
			t.Fatal("timer expiry succeeded")
		}
	})
}

func TestRunStartup(t *testing.T) {
	values := brokerConfigurationValues(t)
	if err := run(func(string) (string, bool) { return "", false }, func(string, *tls.Config) (net.Listener, error) { return nil, nil }, nil); err == nil {
		t.Fatal("run() accepted config failure")
	}
	t.Run("listener失敗時にserveしない", func(t *testing.T) {
		called := false
		err := run(environment(values), func(string, *tls.Config) (net.Listener, error) {
			return nil, errors.New("listen")
		}, func(net.Listener, *codex.PlaneService) error {
			called = true
			return nil
		})
		if err == nil || called {
			t.Fatalf("error=%v called=%t", err, called)
		}
	})
	t.Run("serveを実行し失敗を返す", func(t *testing.T) {
		listener, err := net.Listen("tcp", "127.0.0.1:0")
		if err != nil {
			t.Fatal(err)
		}
		called := false
		err = run(environment(values), func(string, *tls.Config) (net.Listener, error) { return listener, nil }, func(net.Listener, *codex.PlaneService) error {
			called = true
			return errors.New("serve")
		})
		if err == nil || !called {
			t.Fatalf("error=%v called=%t", err, called)
		}
	})
	t.Run("shutdown closes broker and listener after serving", func(t *testing.T) {
		originalShutdown, originalBroker := shutdownContext, newBroker
		shutdown, cancel := context.WithCancel(context.Background())
		t.Cleanup(func() {
			shutdownContext = originalShutdown
			newBroker = originalBroker
			cancel()
		})
		shutdownContext = func(context.Context, ...os.Signal) (context.Context, context.CancelFunc) {
			return shutdown, cancel
		}
		runnerCreated := false
		newBroker = func(factory codex.RunnerFactory) (*codex.Broker, error) {
			runner, err := factory()
			if err != nil {
				return nil, err
			}
			runnerCreated = runner != nil

			return codex.NewBroker(func() (codex.Runner, error) { return testRunner{}, nil })
		}
		listener := failingListener{}
		err := run(environment(brokerConfigurationValues(t)), func(string, *tls.Config) (net.Listener, error) {
			return listener, nil
		}, func(_ net.Listener, planes *codex.PlaneService) error {
			_ = planes.Handle(context.Background(), codex.Request{Operation: codex.OperationExecuteData, Prompt: "prompt"})
			cancel()

			return errors.New("serve")
		})
		if err != nil {
			t.Fatalf("shutdown result=%v", err)
		}
		if !runnerCreated {
			t.Fatal("runner factory was not invoked")
		}
	})
	t.Run("TLS再読込失敗を返す", func(t *testing.T) {
		lookup := environment(values)
		if err := run(func(name string) (string, bool) {
			value, ok := lookup(name)
			if name == appServerEnv {
				_ = os.Remove(values[brokerCertificateEnv])
			}

			return value, ok
		}, nil, nil); err == nil {
			t.Fatal("run accepted removed certificate")
		}
	})
	t.Run("nil serve inputsを拒否する", func(t *testing.T) {
		if err := serve(nil, nil); err == nil {
			t.Fatal("serve accepted nil inputs")
		}
	})
	t.Run("accept失敗を返す", func(t *testing.T) {
		if err := serve(failingListener{}, readyPlanes(t, mustBroker(t))); err == nil {
			t.Fatal("serve accepted listener failure")
		}
	})
	t.Run("plane構築失敗を返す", func(t *testing.T) {
		original := newPlaneService
		t.Cleanup(func() { newPlaneService = original })
		newPlaneService = func(*codex.Broker, codex.AuthenticationDriver, codex.ReadinessChecker) (*codex.PlaneService, error) {
			return nil, errors.New("planes")
		}
		values := brokerConfigurationValues(t)
		listener, err := net.Listen("tcp", "127.0.0.1:0")
		if err != nil {
			t.Fatal(err)
		}
		if err := run(environment(values), func(string, *tls.Config) (net.Listener, error) { return listener, nil }, nil); err == nil {
			t.Fatal("run accepted plane error")
		}
	})
	t.Run("復元不能な認証状態を拒否する", func(t *testing.T) {
		values := brokerConfigurationValues(t)
		stateFile := filepath.Join(values[codexHomeEnv], ".topic2html-authentication-state.json")
		if err := os.WriteFile(stateFile, []byte("{"), 0600); err != nil {
			t.Fatal(err)
		}
		if err := run(environment(values), func(string, *tls.Config) (net.Listener, error) { return failingListener{}, nil }, nil); err == nil {
			t.Fatal("run accepted corrupt authentication state")
		}
	})
}

func TestBrokerReadinessAppServer(t *testing.T) {
	t.Run("ready and failed exchanges", func(t *testing.T) {
		configuration := readinessFixture(t, "ready")
		if err := (brokerReadiness{configuration: configuration}).CheckAppServer(context.Background()); err != nil {
			t.Fatal(err)
		}
		configuration = readinessFixture(t, "invalid")
		if err := (brokerReadiness{configuration: configuration}).CheckAppServer(context.Background()); err == nil {
			t.Fatal("invalid app-server succeeded")
		}
	})
	t.Run("pipe and startup errors", func(t *testing.T) {
		original := newReadinessCommand
		t.Cleanup(func() { newReadinessCommand = original })
		configuration := readinessFixture(t, "ready")
		newReadinessCommand = func(context.Context, string, ...string) *exec.Cmd {
			command := exec.Command("/bin/sh")
			command.Stdin = strings.NewReader("")
			return command
		}
		if err := (brokerReadiness{configuration: configuration}).CheckAppServer(context.Background()); err == nil {
			t.Fatal("stdin pipe error succeeded")
		}
		newReadinessCommand = func(context.Context, string, ...string) *exec.Cmd {
			command := exec.Command("/bin/sh")
			command.Stdout = io.Discard

			return command
		}
		if err := (brokerReadiness{configuration: configuration}).CheckAppServer(context.Background()); err == nil {
			t.Fatal("stdout pipe error succeeded")
		}
		newReadinessCommand = func(context.Context, string, ...string) *exec.Cmd { return exec.Command("/missing") }
		if err := (brokerReadiness{configuration: configuration}).CheckAppServer(context.Background()); err == nil {
			t.Fatal("startup error succeeded")
		}
	})
	t.Run("version不一致ではloginとapp-serverを実行しない", func(t *testing.T) {
		configuration := readinessFixture(t, "ready")
		setFixtureVersion(t, configuration.executable, "0.0.0")
		readiness := brokerReadiness{configuration: configuration}
		if err := readiness.CheckCLI(context.Background()); err == nil {
			t.Fatal("version mismatch CLI check succeeded")
		}
		if err := readiness.CheckAppServer(context.Background()); err == nil {
			t.Fatal("version mismatch app-server check succeeded")
		}
	})
	t.Run("login statusの成功と失敗を返す", func(t *testing.T) {
		configuration := readinessFixture(t, "ready")
		if err := (brokerReadiness{configuration: configuration}).CheckCLI(context.Background()); err != nil {
			t.Fatal(err)
		}
		contents, err := os.ReadFile(configuration.executable)
		if err != nil {
			t.Fatal(err)
		}
		contents = []byte(strings.Replace(string(contents), "'login status') exit 0", "'login status') exit 1", 1))
		if err := os.WriteFile(configuration.executable, contents, 0700); err != nil {
			t.Fatal(err)
		}
		if err := (brokerReadiness{configuration: configuration}).CheckCLI(context.Background()); err == nil {
			t.Fatal("invalid login status succeeded")
		}
	})
}

func TestCLIAuthenticationDriverStartupFailures(t *testing.T) {
	for _, testCase := range []struct {
		name    string
		command func() *exec.Cmd
	}{
		{
			name: "stdout pipe",
			command: func() *exec.Cmd {
				command := exec.Command("/bin/sh")
				command.Stdout = io.Discard

				return command
			},
		},
		{
			name: "stderr pipe",
			command: func() *exec.Cmd {
				command := exec.Command("/bin/sh")
				command.Stderr = io.Discard

				return command
			},
		},
		{
			name:    "start",
			command: func() *exec.Cmd { return exec.Command("/missing") },
		},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			original := newCommand
			t.Cleanup(func() { newCommand = original })
			newCommand = func(string, ...string) *exec.Cmd { return testCase.command() }
			if _, err := newCLIAuthenticationDriver(authenticationDriverFixture(t, "sleep")).Start(context.Background(), "attempt"); err == nil {
				t.Fatal("Start succeeded")
			}
		})
	}
}

func TestStopAndRunnerCleanupFailures(t *testing.T) {
	t.Run("stop handles nil, repeated, and forced kill", func(t *testing.T) {
		originalTimeout, originalKill := cleanupTimeout, killProcessGroup
		t.Cleanup(func() { cleanupTimeout, killProcessGroup = originalTimeout, originalKill })
		killProcessGroup = func(_ int, _ syscall.Signal) error { return nil }
		driver := newCLIAuthenticationDriver(config{})
		driver.stop("missing", nil)
		alreadyDone := make(chan struct{})
		close(alreadyDone)
		attempt := &authenticationAttempt{command: &exec.Cmd{Process: &os.Process{Pid: 123}}, done: alreadyDone}
		driver.stop("missing", attempt)
		attempt.cancelled = true
		driver.stop("missing", attempt)

		done := make(chan struct{})
		attempt = &authenticationAttempt{command: &exec.Cmd{Process: &os.Process{Pid: 123}}, done: done}
		signals := []syscall.Signal{}
		cleanupTimeout = func(time.Duration) <-chan time.Time {
			channel := make(chan time.Time)
			close(channel)

			return channel
		}
		killProcessGroup = func(_ int, signal syscall.Signal) error {
			signals = append(signals, signal)

			return nil
		}
		go func() {
			time.Sleep(time.Millisecond)
			close(done)
		}()
		driver.stop("forced", attempt)
		if len(signals) != 2 || signals[0] != syscall.SIGTERM || signals[1] != syscall.SIGKILL {
			t.Fatalf("signals=%v", signals)
		}
	})
	t.Run("runner forces cleanup after wire response", func(t *testing.T) {
		originalTimeout, originalKill := cleanupTimeout, killProcessGroup
		t.Cleanup(func() { cleanupTimeout, killProcessGroup = originalTimeout, originalKill })
		cleanupTimeout = func(time.Duration) <-chan time.Time {
			channel := make(chan time.Time)
			close(channel)

			return channel
		}
		killProcessGroup = func(_ int, _ syscall.Signal) error { return nil }
		if got := newRunner(runnerFixtureWithSleep(t)).Run(context.Background(), "prompt"); !got.Unavailable {
			t.Fatalf("result=%+v", got)
		}
	})
	t.Run("runner startup and close cancellation failures", func(t *testing.T) {
		original := newCommand
		t.Cleanup(func() { newCommand = original })
		newCommand = func(string, ...string) *exec.Cmd { return exec.Command("/missing") }
		if got := newRunner(runnerFixture(t)).Run(context.Background(), "prompt"); !got.Unavailable {
			t.Fatalf("result=%+v", got)
		}
		newCommand = func(string, ...string) *exec.Cmd {
			command := exec.Command("/bin/sh")
			command.Stdout = io.Discard

			return command
		}
		if got := newRunner(runnerFixture(t)).Run(context.Background(), "prompt"); !got.Unavailable {
			t.Fatalf("stdout pipe result=%+v", got)
		}
		cancelled := false
		runner := newRunner(config{})
		runner.cancel = func() { cancelled = true }
		if got := runner.Close(); !got.Unavailable || !cancelled {
			t.Fatalf("result=%+v cancelled=%t", got, cancelled)
		}
	})
	t.Run("runner cleanup observes normal process exit", func(t *testing.T) {
		command := exec.Command("/bin/sh", "-c", "exit 0")
		if err := command.Start(); err != nil {
			t.Fatal(err)
		}
		if newRunner(config{}).waitCleanup(command) {
			t.Fatal("normal exit was unavailable")
		}
	})
	t.Run("runner cleanup completes after SIGTERM", func(t *testing.T) {
		originalTimeout := cleanupTimeout
		t.Cleanup(func() { cleanupTimeout = originalTimeout })
		timeoutCalls := 0
		cleanupTimeout = func(time.Duration) <-chan time.Time {
			timeoutCalls++
			if timeoutCalls == 1 {
				channel := make(chan time.Time)
				close(channel)

				return channel
			}

			return time.After(time.Second)
		}
		command := exec.Command("/bin/sh", "-c", "trap 'exit 0' TERM; while :; do sleep 1; done")
		command.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
		if err := command.Start(); err != nil {
			t.Fatal(err)
		}
		if !newRunner(config{}).waitCleanup(command) {
			t.Fatal("SIGTERM cleanup was not unavailable")
		}
	})
}

func mustBroker(t *testing.T) *codex.Broker {
	t.Helper()
	broker, err := codex.NewBroker(func() (codex.Runner, error) { return testRunner{}, nil })
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(broker.Close)

	return broker
}

func runnerFixture(t *testing.T) config {
	t.Helper()
	workdir := t.TempDir()
	codexHome := t.TempDir()
	script := filepath.Join(t.TempDir(), "app-server")
	contents := "#!/bin/sh\nif [ \"$1\" = \"--version\" ]; then echo 'codex-cli 0.149.0'; exit 0; fi\nwhile IFS= read -r line; do\ncase \"$line\" in\n*'\"id\":1'*) echo '{\"jsonrpc\":\"2.0\",\"id\":1,\"result\":{}}' ;;\n*'\"id\":2'*) echo '{\"jsonrpc\":\"2.0\",\"id\":2,\"result\":{\"thread\":{\"id\":\"thread\"}}}' ;;\n*'\"id\":3'*) echo '{\"jsonrpc\":\"2.0\",\"id\":3,\"result\":{\"turn\":{\"id\":\"turn\"}}}'; echo '{\"jsonrpc\":\"2.0\",\"method\":\"item/started\",\"params\":{\"threadId\":\"thread\",\"turnId\":\"turn\",\"item\":{\"id\":\"item\",\"type\":\"agentMessage\"}}}'; echo '{\"jsonrpc\":\"2.0\",\"method\":\"item/completed\",\"params\":{\"threadId\":\"thread\",\"turnId\":\"turn\",\"item\":{\"id\":\"item\",\"type\":\"agentMessage\",\"text\":\"<html></html>\"}}}'; echo '{\"jsonrpc\":\"2.0\",\"method\":\"turn/completed\",\"params\":{\"threadId\":\"thread\",\"turnId\":\"turn\",\"status\":\"completed\"}}'; exit 0 ;;\nesac\ndone\n"
	if err := os.WriteFile(script, []byte(contents), 0700); err != nil {
		t.Fatal(err)
	}
	return config{
		executable: script,
		workdir:    workdir,
		codexHome:  codexHome,
	}
}

func runnerFixtureWithSleep(t *testing.T) config {
	t.Helper()
	configuration := runnerFixture(t)
	contents, err := os.ReadFile(configuration.executable)
	if err != nil {
		t.Fatal(err)
	}
	contents = []byte(strings.Replace(string(contents), "exit 0 ;", "sleep 10; exit 0 ;", 1))
	if err := os.WriteFile(configuration.executable, contents, 0700); err != nil {
		t.Fatal(err)
	}

	return configuration
}

func readinessFixture(t *testing.T, mode string) config {
	t.Helper()
	workdir := t.TempDir()
	codexHome := t.TempDir()
	script := filepath.Join(t.TempDir(), "codex")
	contents := "#!/bin/sh\nif [ \"$1\" = \"--version\" ]; then echo 'codex-cli 0.149.0'; exit 0; fi\ncase \"$1 $2\" in\n'login status') exit 0 ;;\n'app-server --stdio') "
	if mode == "ready" {
		contents += "while IFS= read -r line; do echo '{\"jsonrpc\":\"2.0\",\"id\":1,\"result\":{}}'; read -r initialized; exit 0; done ;;\n"
	} else {
		contents += "exit 1 ;;\n"
	}
	contents += "esac\n"
	if err := os.WriteFile(script, []byte(contents), 0700); err != nil {
		t.Fatal(err)
	}

	return config{executable: script, workdir: workdir, codexHome: codexHome}
}

func authenticationDriverFixture(t *testing.T, mode string) config {
	t.Helper()
	workdir := t.TempDir()
	codexHome := t.TempDir()
	script := filepath.Join(t.TempDir(), "codex")
	contents := "#!/bin/sh\nif [ \"$1\" = \"--version\" ]; then echo 'codex-cli 0.149.0'; exit 0; fi\ncase \"$1 $2\" in\n'login --device-auth') echo 'Open https://auth.example.invalid/device'; echo 'Code: ABCD-EFGH'; case \"$3\" in '') ;; esac; "
	switch mode {
	case "sleep", "status-poll":
		contents += "trap 'exit 0' TERM INT; while :; do sleep 1; done ;;\n"
	case "complete", "failed":
		contents += "exit 0 ;;\n"
	case "no-output":
		contents = "#!/bin/sh\nif [ \"$1\" = \"--version\" ]; then echo 'codex-cli 0.149.0'; exit 0; fi\ncase \"$1 $2\" in\n'login --device-auth') exit 0 ;;\n'login status') exit 0 ;;\nesac\n"
	case "invalid":
		contents = "#!/bin/sh\nexit 1\n"
	default:
		t.Fatal("unknown authentication fixture mode")
	}
	if mode != "invalid" && mode != "no-output" {
		if mode == "failed" {
			contents += "'login status') exit 1 ;;\nesac\n"
		} else if mode == "status-poll" {
			contents += "'login status') test -f \"$CODEX_HOME/complete\" ;;\nesac\n"
		} else if mode == "sleep" {
			contents += "'login status') exit 1 ;;\nesac\n"
		} else {
			contents += "'login status') exit 0 ;;\nesac\n"
		}
	}
	if err := os.WriteFile(script, []byte(contents), 0700); err != nil {
		t.Fatal(err)
	}

	return config{executable: script, workdir: workdir, codexHome: codexHome}
}

func mapsClone(values map[string]string) map[string]string {
	copy := make(map[string]string, len(values))
	for key, value := range values {
		copy[key] = value
	}
	return copy
}

func setFixtureVersion(t *testing.T, executable, version string) {
	t.Helper()
	contents, err := os.ReadFile(executable)
	if err != nil {
		t.Fatal(err)
	}
	updated := strings.Replace(string(contents), "codex-cli 0.149.0", "codex-cli "+version, 1)
	if updated == string(contents) {
		t.Fatal("fixture version was not found")
	}
	if err := os.WriteFile(executable, []byte(updated), 0700); err != nil {
		t.Fatal(err)
	}
}
