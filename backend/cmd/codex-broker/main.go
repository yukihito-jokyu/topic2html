package main

import (
	"bufio"
	"context"
	"crypto/tls"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"syscall"
	"time"

	"github.com/yukihito-jokyu/topic2html/backend/repository/codex"
)

const (
	brokerEndpointEnv    = "BROKER_ENDPOINT"
	brokerCertificateEnv = "BROKER_SERVER_CERTIFICATE_REF"
	brokerPrivateKeyEnv  = "BROKER_SERVER_PRIVATE_KEY_REF"
	backendTrustCAEnv    = "BACKEND_CLIENT_TRUST_CA_REF"
	appServerEnv         = "TOPIC2HTML_CODEX_APP_SERVER_EXECUTABLE"
	workdirEnv           = "TOPIC2HTML_CODEX_APP_SERVER_WORKDIR"
	codexHomeEnv         = "TOPIC2HTML_CODEX_HOME"
)

var (
	brokerLookup           = os.LookupEnv
	brokerExit             = os.Exit
	brokerRun              = run
	cleanupGrace           = 5 * time.Second
	newCommand             = exec.Command
	newReadinessCommand    = exec.CommandContext
	newVersionCommand      = exec.CommandContext
	newPlaneService        = codex.NewPlaneService
	shutdownContext        = signal.NotifyContext
	killProcessGroup       = syscall.Kill
	cleanupTimeout         = time.After
	newDeviceAuthTimer     = time.NewTimer
	newDeviceAuthCodeTimer = time.NewTimer
	newBroker              = codex.NewBroker
	serverBuildVersion     = "dev"
	appServerStartupDelay  = time.Second
)

const (
	deviceAuthorizationStartupTimeout = 10 * time.Second
	deviceAuthorizationCodeGrace      = 250 * time.Millisecond
	deviceAuthorizationTTL            = 15 * time.Minute
	deviceAuthorizationPollAfter      = 5 * time.Second
	expectedCLIVersion                = "0.149.0"
)

type config struct {
	endpoint, executable, workdir, codexHome  string
	certificateRef, privateKeyRef, trustCARef string
}

var (
	deviceAuthorizationURLPattern  = regexp.MustCompile(`https://[^\s"']+`)
	deviceAuthorizationCodePattern = regexp.MustCompile(`\b[A-Z0-9]{4,8}-[A-Z0-9]{4,8}\b`)
	ansiEscapeSequencePattern      = regexp.MustCompile(`\x1b\[[0-?]*[ -/]*[@-~]`)
)

type authenticationAttempt struct {
	command   *exec.Cmd
	done      <-chan struct{}
	expires   time.Time
	cancelled bool
}

// cliAuthenticationDriver は公式CLIの固定argvだけでdevice authorizationを開始します。
type cliAuthenticationDriver struct {
	configuration config
	now           func() time.Time
	mu            sync.Mutex
	attempts      map[string]*authenticationAttempt
}

func newCLIAuthenticationDriver(configuration config) *cliAuthenticationDriver {
	return &cliAuthenticationDriver{
		configuration: configuration,
		now:           func() time.Time { return time.Now().UTC() },
		attempts:      make(map[string]*authenticationAttempt),
	}
}

func (d *cliAuthenticationDriver) Start(ctx context.Context, attemptID string) (codex.DeviceAuthorization, error) {
	if d == nil || strings.TrimSpace(attemptID) == "" {
		return codex.DeviceAuthorization{}, errors.New("authentication driver is unavailable")
	}
	d.mu.Lock()
	if len(d.attempts) != 0 {
		d.mu.Unlock()
		return codex.DeviceAuthorization{}, errors.New("authentication is already in progress")
	}
	d.mu.Unlock()
	if err := verifyCLI(ctx, d.configuration); err != nil {
		return codex.DeviceAuthorization{}, errors.New("authentication is unavailable")
	}
	d.mu.Lock()
	if len(d.attempts) != 0 {
		d.mu.Unlock()
		return codex.DeviceAuthorization{}, errors.New("authentication is already in progress")
	}
	command := newCommand(d.configuration.executable, "login", "--device-auth")
	command.Dir = d.configuration.workdir
	command.Env = deviceAuthorizationEnvironment(d.configuration.codexHome)
	command.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
	stdout, err := command.StdoutPipe()
	if err != nil {
		d.mu.Unlock()
		return codex.DeviceAuthorization{}, errors.New("authentication is unavailable")
	}
	stderr, err := command.StderrPipe()
	if err != nil {
		d.mu.Unlock()
		_ = stdout.Close()
		return codex.DeviceAuthorization{}, errors.New("authentication is unavailable")
	}
	if err := command.Start(); err != nil {
		d.mu.Unlock()
		_ = stdout.Close()
		_ = stderr.Close()
		return codex.DeviceAuthorization{}, errors.New("authentication is unavailable")
	}
	done := make(chan struct{})
	go func() {
		_ = command.Wait()
		close(done)
	}()
	attempt := &authenticationAttempt{command: command, done: done, expires: d.now().Add(deviceAuthorizationTTL)}
	d.attempts[attemptID] = attempt
	d.mu.Unlock()

	urlValue, userCode, err := readDeviceAuthorization(ctx, stdout, stderr, done)
	if err != nil {
		d.stop(attemptID, attempt)
		return codex.DeviceAuthorization{}, errors.New("authentication is unavailable")
	}

	return codex.DeviceAuthorization{
		VerificationURL: urlValue,
		UserCode:        userCode,
		ExpiresAt:       attempt.expires,
		PollAfter:       deviceAuthorizationPollAfter,
	}, nil
}

func deviceAuthorizationEnvironment(codexHome string) []string {
	return []string{
		"CODEX_HOME=" + codexHome,
		"HTTP_PROXY=http://codex-egress-proxy:8080",
		"HTTPS_PROXY=http://codex-egress-proxy:8080",
		"NO_PROXY=",
	}
}

func (d *cliAuthenticationDriver) Status(ctx context.Context, attemptID string) (codex.AuthenticationStatus, error) {
	if d == nil {
		return codex.AuthenticationStatus{}, errors.New("authentication driver is unavailable")
	}
	d.mu.Lock()
	attempt, ok := d.attempts[attemptID]
	d.mu.Unlock()
	if !ok {
		return codex.AuthenticationStatus{}, errors.New("authentication attempt is unavailable")
	}
	if err := verifyCLI(ctx, d.configuration); err != nil {
		d.stop(attemptID, attempt)

		return d.status(attemptID, codex.AuthenticationFailed), nil
	}
	if d.now().After(attempt.expires) {
		d.stop(attemptID, attempt)
		return d.status(attemptID, codex.AuthenticationExpired), nil
	}
	// device-auth processが終了を通知しないCLI出力でも、credential保存後の
	// 公式login statusを完了の唯一の判定にする。
	if d.loginStatus(ctx) {
		d.stop(attemptID, attempt)

		return d.status(attemptID, codex.AuthenticationCompleted), nil
	}
	select {
	case <-attempt.done:
		d.remove(attemptID, attempt)
		return d.status(attemptID, codex.AuthenticationFailed), nil
	default:
		return d.status(attemptID, codex.AuthenticationAuthenticating), nil
	}
}

func (d *cliAuthenticationDriver) Cancel(_ context.Context, attemptID string) error {
	if d == nil {
		return errors.New("authentication driver is unavailable")
	}
	d.mu.Lock()
	attempt, ok := d.attempts[attemptID]
	d.mu.Unlock()
	if !ok {
		return errors.New("authentication attempt is unavailable")
	}
	d.stop(attemptID, attempt)

	return nil
}

func (d *cliAuthenticationDriver) status(attemptID string, state codex.AuthenticationState) codex.AuthenticationStatus {
	return codex.AuthenticationStatus{AttemptID: attemptID, State: state, ChangedAt: d.now()}
}

func (d *cliAuthenticationDriver) loginStatus(ctx context.Context) bool {
	if err := verifyCLI(ctx, d.configuration); err != nil {
		return false
	}
	checkCtx, cancel := context.WithTimeout(ctx, deviceAuthorizationStartupTimeout)
	defer cancel()
	// #nosec G204 -- executable はloadConfigが絶対パスかつ実行可能fileに制限する。
	command := exec.CommandContext(checkCtx, d.configuration.executable, "login", "status")
	command.Dir = d.configuration.workdir
	command.Env = []string{"CODEX_HOME=" + d.configuration.codexHome}

	return command.Run() == nil
}

func (d *cliAuthenticationDriver) stop(attemptID string, attempt *authenticationAttempt) {
	if attempt == nil || attempt.command == nil || attempt.command.Process == nil {
		return
	}
	d.mu.Lock()
	if attempt.cancelled {
		d.mu.Unlock()
		return
	}
	attempt.cancelled = true
	delete(d.attempts, attemptID)
	d.mu.Unlock()
	_ = killProcessGroup(-attempt.command.Process.Pid, syscall.SIGTERM)
	select {
	case <-attempt.done:
		return
	case <-cleanupTimeout(cleanupGrace):
	}
	_ = killProcessGroup(-attempt.command.Process.Pid, syscall.SIGKILL)
	<-attempt.done
}

func (d *cliAuthenticationDriver) remove(attemptID string, attempt *authenticationAttempt) {
	d.mu.Lock()
	if d.attempts[attemptID] == attempt {
		delete(d.attempts, attemptID)
	}
	d.mu.Unlock()
}

func readDeviceAuthorization(ctx context.Context, stdout, stderr io.ReadCloser, done <-chan struct{}) (string, string, error) {
	lines := make(chan string, 2)
	go readDeviceAuthorizationLines(ctx, lines, stdout)
	go readDeviceAuthorizationLines(ctx, lines, stderr)
	timer := newDeviceAuthTimer(deviceAuthorizationStartupTimeout)
	defer timer.Stop()
	var codeTimer *time.Timer
	var codeDeadline <-chan time.Time
	var output string
	for {
		select {
		case line := <-lines:
			if len(output)+len(line) > 64*1024 {
				return "", "", errors.New("authentication output is invalid")
			}
			// CLIの表示装飾はURLの一部ではない。Browserへ渡す前に除去する。
			output += "\n" + ansiEscapeSequencePattern.ReplaceAllString(line, "")
			urlValue := deviceAuthorizationURLPattern.FindString(output)
			userCode := deviceAuthorizationCodePattern.FindString(output)
			if urlValue != "" && userCode != "" {
				return urlValue, userCode, nil
			}
			if urlValue != "" && codeTimer == nil {
				codeTimer = newDeviceAuthCodeTimer(deviceAuthorizationCodeGrace)
				codeDeadline = codeTimer.C
			}
		case <-codeDeadline:
			urlValue := deviceAuthorizationURLPattern.FindString(output)
			if urlValue != "" {
				return urlValue, "", nil
			}
		case <-done:
			return "", "", errors.New("authentication process ended")
		case <-ctx.Done():
			return "", "", ctx.Err()
		case <-timer.C:
			return "", "", errors.New("authentication startup timed out")
		}
	}
}

func readDeviceAuthorizationLines(ctx context.Context, lines chan<- string, reader io.ReadCloser) {
	defer reader.Close()
	scanner := bufio.NewScanner(reader)
	scanner.Buffer(make([]byte, 1024), 64*1024)
	for scanner.Scan() {
		select {
		case lines <- scanner.Text():
		case <-ctx.Done():
			return
		}
	}
}

type brokerReadiness struct{ configuration config }

func (r brokerReadiness) CheckCLI(ctx context.Context) error {
	if err := verifyCLI(ctx, r.configuration); err != nil {
		return err
	}
	// #nosec G204 -- executable は loadConfig が絶対パスかつ実行可能ファイルに制限する。
	checkCtx, cancel := context.WithTimeout(ctx, deviceAuthorizationStartupTimeout)
	defer cancel()
	command := exec.CommandContext(checkCtx, r.configuration.executable, "login", "status")
	command.Dir = r.configuration.workdir
	command.Env = []string{"CODEX_HOME=" + r.configuration.codexHome}

	return command.Run()
}

func (r brokerReadiness) CheckAppServer(ctx context.Context) error {
	if err := verifyCLI(ctx, r.configuration); err != nil {
		return err
	}
	// #nosec G204 -- executable は loadConfig が絶対パスかつ実行可能ファイルに制限する。
	command := newReadinessCommand(ctx, r.configuration.executable, "app-server", "--stdio")
	command.Dir = r.configuration.workdir
	command.Env = []string{"CODEX_HOME=" + r.configuration.codexHome}
	stdin, err := command.StdinPipe()
	if err != nil {
		return err
	}
	stdout, err := command.StdoutPipe()
	if err != nil {
		_ = stdin.Close()
		return err
	}
	if err := command.Start(); err != nil {
		_ = stdin.Close()
		_ = stdout.Close()
		return err
	}
	if !waitForAppServerStartup(ctx) {
		_ = stdin.Close()
		_ = stdout.Close()
		_ = command.Wait()
		return errors.New("app-server readiness failed")
	}
	ready := codex.RunReadinessWire(ctx, stdin, io.LimitReader(stdout, 1<<20), serverBuildVersion)
	_ = stdout.Close()
	if err := command.Wait(); err != nil || !ready {
		return errors.New("app-server readiness failed")
	}

	return nil
}

func verifyCLI(ctx context.Context, configuration config) error {
	checkCtx, cancel := context.WithTimeout(ctx, deviceAuthorizationStartupTimeout)
	defer cancel()
	command := newVersionCommand(checkCtx, configuration.executable, "--version")
	command.Dir = configuration.workdir
	command.Env = []string{"CODEX_HOME=" + configuration.codexHome}
	output, err := command.Output()
	if err != nil || !hasExpectedCLIVersion(string(output)) {
		return errors.New("codex CLI version is unavailable")
	}

	return nil
}

func hasExpectedCLIVersion(output string) bool {
	for _, field := range strings.Fields(output) {
		if field == expectedCLIVersion {
			return true
		}
	}

	return false
}

func loadConfig(lookup func(string) (string, bool)) (config, error) {
	if lookup == nil {
		return config{}, errors.New("lookup is required")
	}
	endpoint, ok := lookup(brokerEndpointEnv)
	if !ok || !brokerListenerEndpoint(endpoint) {
		return config{}, errors.New("endpoint is required")
	}
	certificateRef, ok := lookup(brokerCertificateEnv)
	if !ok || strings.TrimSpace(certificateRef) == "" {
		return config{}, errors.New("broker certificate reference is required")
	}
	privateKeyRef, ok := lookup(brokerPrivateKeyEnv)
	if !ok || strings.TrimSpace(privateKeyRef) == "" {
		return config{}, errors.New("broker private key reference is required")
	}
	trustCARef, ok := lookup(backendTrustCAEnv)
	if !ok || strings.TrimSpace(trustCARef) == "" {
		return config{}, errors.New("backend trust CA reference is required")
	}
	if _, err := codex.LoadServerTLS(certificateRef, privateKeyRef, trustCARef, os.ReadFile); err != nil {
		return config{}, err
	}
	executable, ok := lookup(appServerEnv)
	if !ok || !filepath.IsAbs(executable) {
		return config{}, errors.New("executable must be absolute")
	}
	info, err := os.Stat(executable)
	if err != nil || info.IsDir() || info.Mode()&0111 == 0 {
		return config{}, errors.New("executable is not runnable")
	}
	workdir, ok := lookup(workdirEnv)
	if !ok || !filepath.IsAbs(workdir) {
		return config{}, errors.New("workdir must be absolute")
	}
	entries, err := os.ReadDir(workdir)
	if err != nil || len(entries) != 0 {
		return config{}, errors.New("workdir must be an empty directory")
	}
	workdirInfo, _ := os.Stat(workdir)
	if workdirInfo.Mode().Perm()&0077 != 0 {
		return config{}, errors.New("workdir permissions must be broker-private")
	}
	codexHome, ok := lookup(codexHomeEnv)
	if !ok || !filepath.IsAbs(codexHome) {
		return config{}, errors.New("codex home must be absolute")
	}
	codexHomeInfo, err := os.Stat(codexHome)
	if err != nil || !codexHomeInfo.IsDir() || codexHomeInfo.Mode().Perm()&0077 != 0 {
		return config{}, errors.New("codex home must be a broker-private directory")
	}

	return config{
		endpoint:       strings.TrimSpace(endpoint),
		executable:     executable,
		workdir:        workdir,
		codexHome:      codexHome,
		certificateRef: certificateRef,
		privateKeyRef:  privateKeyRef,
		trustCARef:     trustCARef,
	}, nil
}

func brokerListenerEndpoint(value string) bool {
	host, port, err := net.SplitHostPort(strings.TrimSpace(value))
	return err == nil && port != "" && (host == "" || host == "0.0.0.0" || host == "::")
}

func listen(endpoint string, tlsConfig *tls.Config) (net.Listener, error) {
	if !brokerListenerEndpoint(endpoint) || tlsConfig == nil {
		return nil, errors.New("broker listener configuration is invalid")
	}
	listener, err := (&net.ListenConfig{}).Listen(context.Background(), "tcp", endpoint)
	if err != nil {
		return nil, err
	}

	return tls.NewListener(listener, tlsConfig), nil
}

func main() {
	if err := brokerRun(brokerLookup, listen, serve); err != nil {
		fmt.Fprintln(os.Stderr, "codex broker startup failed")
		brokerExit(1)
	}
}

func run(lookup func(string) (string, bool), listenBroker func(string, *tls.Config) (net.Listener, error), serve func(net.Listener, *codex.PlaneService) error) error {
	configuration, err := loadConfig(lookup)
	if err != nil {
		return err
	}
	tlsConfig, err := codex.LoadServerTLS(configuration.certificateRef, configuration.privateKeyRef, configuration.trustCARef, os.ReadFile)
	if err != nil {
		return err
	}
	listener, err := listenBroker(configuration.endpoint, tlsConfig)
	if err != nil {
		return err
	}
	defer listener.Close()
	broker, _ := newBroker(func() (codex.Runner, error) { return newRunner(configuration), nil })
	defer broker.Close()
	planes, err := newPlaneService(broker, newCLIAuthenticationDriver(configuration), brokerReadiness{configuration: configuration})
	if err != nil {
		return err
	}
	if err := planes.RestoreAuthenticationState(newAuthenticationStateFile(filepath.Join(configuration.codexHome, ".topic2html-authentication-state.json"))); err != nil {
		return err
	}
	planes.RefreshReadiness(context.Background())
	shutdown, stop := shutdownContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	done := make(chan struct{})
	go func() {
		<-shutdown.Done()
		broker.Close()
		_ = listener.Close()
		close(done)
	}()
	err = serve(listener, planes)
	if shutdown.Err() != nil {
		<-done

		return nil
	}

	return err
}

func serve(listener net.Listener, planes *codex.PlaneService) error {
	if listener == nil || planes == nil {
		return errors.New("listener and planes are required")
	}
	for {
		connection, err := listener.Accept()
		if err != nil {
			return err
		}
		go serveConnection(connection, planes)
	}
}

func serveConnection(connection net.Conn, planes *codex.PlaneService) {
	defer connection.Close()
	var request codex.Request
	decoder := json.NewDecoder(io.LimitReader(connection, 1<<20))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&request); err != nil {
		_ = json.NewEncoder(connection).Encode(codex.Response{Result: codex.Result{Unavailable: true}})

		return
	}
	_ = json.NewEncoder(connection).Encode(planes.Handle(context.Background(), request))
}

type runner struct {
	configuration config
	mu            sync.Mutex
	command       *exec.Cmd
	stdin         io.WriteCloser
	stdout        io.ReadCloser
	cancel        context.CancelFunc
	closed        bool
}

func newRunner(configuration config) *runner { return &runner{configuration: configuration} }

func (r *runner) Run(ctx context.Context, prompt string) codex.Result {
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	if err := verifyCLI(ctx, r.configuration); err != nil {
		return codex.Result{Unavailable: true}
	}
	command := newCommand(r.configuration.executable, "app-server", "--stdio")
	command.Dir = r.configuration.workdir
	command.Env = []string{"CODEX_HOME=" + r.configuration.codexHome}
	command.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
	stdin, err := command.StdinPipe()
	if err != nil {
		return codex.Result{Unavailable: true}
	}
	stdout, err := command.StdoutPipe()
	if err != nil {
		_ = stdin.Close()

		return codex.Result{Unavailable: true}
	}
	r.mu.Lock()
	if r.closed {
		r.mu.Unlock()
		_ = stdin.Close()
		_ = stdout.Close()

		return codex.Result{Unavailable: true}
	}
	r.command, r.stdin, r.stdout, r.cancel = command, stdin, stdout, cancel
	r.mu.Unlock()
	if err := command.Start(); err != nil {
		r.clear()

		return codex.Result{Unavailable: true}
	}
	if !waitForAppServerStartup(ctx) {
		_ = stdin.Close()
		_ = stdout.Close()
		_ = r.waitCleanup(command)
		r.clear()

		return codex.Result{Unavailable: true}
	}
	result := codex.RunWire(ctx, stdin, io.LimitReader(stdout, 1<<20), serverBuildVersion, r.configuration.workdir, prompt)
	if r.waitCleanup(command) {
		result = codex.Result{Unavailable: true}
	}
	r.clear()

	return result
}

func (r *runner) Close() codex.Result {
	r.mu.Lock()
	r.closed = true
	stdin, stdout, cancel := r.stdin, r.stdout, r.cancel
	r.mu.Unlock()
	if stdin != nil {
		_ = stdin.Close()
	}
	if stdout != nil {
		_ = stdout.Close()
	}
	if cancel != nil {
		cancel()
	}

	return codex.Result{Unavailable: true}
}

func (r *runner) waitCleanup(command *exec.Cmd) bool {
	done := make(chan error, 1)
	go func() { done <- command.Wait() }()
	select {
	case <-done:
		return false
	case <-cleanupTimeout(cleanupGrace):
	}
	_ = killProcessGroup(-command.Process.Pid, syscall.SIGTERM)
	select {
	case <-done:
		return true
	case <-cleanupTimeout(cleanupGrace):
	}
	_ = killProcessGroup(-command.Process.Pid, syscall.SIGKILL)
	<-done

	return true
}

func (r *runner) clear() {
	r.mu.Lock()
	r.command, r.stdin, r.stdout, r.cancel = nil, nil, nil, nil
	r.mu.Unlock()
}

// waitForAppServerStartup は起動直後に入力を破棄するCodex app-serverへ送信する前に待機します。
func waitForAppServerStartup(ctx context.Context) bool {
	timer := time.NewTimer(appServerStartupDelay)
	defer timer.Stop()
	select {
	case <-timer.C:
		return true
	case <-ctx.Done():
		return false
	}
}

func environment(values map[string]string) func(string) (string, bool) {
	return func(name string) (string, bool) {
		value, ok := values[name]

		return strings.TrimSpace(value), ok
	}
}
