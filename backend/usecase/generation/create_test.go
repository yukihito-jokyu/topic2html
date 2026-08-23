package generation

import (
	"context"
	"errors"
	"io"
	"strings"
	"testing"
	"time"

	"golang.org/x/net/html"

	domaingeneration "github.com/yukihito-jokyu/topic2html/backend/domain/generation"
)

func TestExecuteRecordsFailuresBeforeFirstValidHTML(t *testing.T) {
	store := &memoryStore{}
	executor := &scriptedExecutor{results: []ExecutionResult{
		{Unavailable: true},
		{HTML: "<html></html>"},
		{HTML: "<!doctype html><html><head></head><body>ok</body></html>"},
	}}
	service := testService(t, store, executor, approvedVersions{})
	topic := " topic "
	prepared, err := service.Prepare(context.Background(), Input{Kind: "initial", Topic: &topic})
	if err != nil {
		t.Fatal(err)
	}
	if err := service.CreateRunning(context.Background(), prepared); err != nil {
		t.Fatal(err)
	}
	record, err := service.Execute(context.Background(), prepared)
	if err != nil {
		t.Fatal(err)
	}
	if executor.calls != 3 || record.Request.State != domaingeneration.StateCompletedSucceeded || len(record.Attempts) != 3 || record.Candidate == nil || store.intermediate != 2 || store.succeeded != 1 || store.failed != 0 {
		t.Fatalf("unexpected result: calls=%d record=%+v store=%+v", executor.calls, record, store)
	}
}

func TestExecuteMapsShutdownRejectedToRequestOnlyFailure(t *testing.T) {
	store := &memoryStore{}
	executor := &scriptedExecutor{results: []ExecutionResult{{ShutdownRejected: true}}}
	service := testService(t, store, executor, approvedVersions{})
	topic := "topic"
	prepared, err := service.Prepare(context.Background(), Input{Kind: "initial", Topic: &topic})
	if err != nil {
		t.Fatal(err)
	}
	if err := service.CreateRunning(context.Background(), prepared); err != nil {
		t.Fatal(err)
	}
	record, err := service.Execute(context.Background(), prepared)
	if err != nil {
		t.Fatal(err)
	}
	if executor.calls != 1 || store.rejected != 1 || store.failed != 0 || len(record.Attempts) != 0 || record.Request.State != domaingeneration.StateCompletedFailed {
		t.Fatalf("unexpected result: calls=%d record=%+v store=%+v", executor.calls, record, store)
	}
}

func TestPrepareRejectsInvalidAndUnavailableRevision(t *testing.T) {
	service := testService(t, &memoryStore{}, &scriptedExecutor{}, unavailableVersions{})
	topic := " "
	if _, err := service.Prepare(context.Background(), Input{Kind: "initial", Topic: &topic}); err != ErrInvalidInput {
		t.Fatalf("err=%v", err)
	}
	instructions := " revise "
	id := "00000000-0000-4000-8000-000000000001"
	if _, err := service.Prepare(context.Background(), Input{Kind: "revision", Instructions: &instructions, SourceVersionID: &id}); err != ErrSourceUnavailable {
		t.Fatalf("err=%v", err)
	}
}

func TestPrepareRevisionAndExecuteTerminalFailures(t *testing.T) {
	instructions := " add an example "
	id := "00000000-0000-4000-8000-000000000001"
	for _, testCase := range []struct {
		name       string
		results    []ExecutionResult
		wantCalls  int
		wantFailed int
	}{
		{name: "revision succeeds", results: []ExecutionResult{{HTML: "<!doctype html><html><head></head><body>new</body></html>"}}, wantCalls: 1},
		{name: "fourth failure terminates", results: []ExecutionResult{{Unavailable: true}, {Unavailable: true}, {Unavailable: true}, {Unavailable: true}}, wantCalls: 4, wantFailed: 1},
		{name: "shutdown interruption terminates", results: []ExecutionResult{{ShutdownInterrupted: true}}, wantCalls: 1, wantFailed: 1},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			store := &memoryStore{}
			executor := &scriptedExecutor{results: testCase.results}
			service := testService(t, store, executor, approvedVersions{})
			prepared, err := service.Prepare(context.Background(), Input{Kind: "revision", Instructions: &instructions, SourceVersionID: &id})
			if err != nil {
				t.Fatal(err)
			}
			if err := service.CreateRunning(context.Background(), prepared); err != nil {
				t.Fatal(err)
			}
			record, err := service.Execute(context.Background(), prepared)
			if err != nil || executor.calls != testCase.wantCalls || store.failed != testCase.wantFailed {
				t.Fatalf("err=%v calls=%d store=%+v", err, executor.calls, store)
			}
			if testCase.wantFailed > 0 && record.Request.State != domaingeneration.StateCompletedFailed {
				t.Fatalf("state=%s", record.Request.State)
			}
		})
	}
}

func TestDependenciesAndPorts(t *testing.T) {
	if _, err := NewService(Dependencies{}); err == nil {
		t.Fatal("NewService accepted missing dependencies")
	}
	service := testService(t, &memoryStore{}, ExecutorFunc(func(context.Context, string) ExecutionResult { return ExecutionResult{} }), UnavailableVersionSource{})
	if service.ServerContext() == nil || (SystemClock{}).Now().IsZero() {
		t.Fatal("server clock context unavailable")
	}
	if _, found, err := (UnavailableVersionSource{}).FindApprovedHTML(context.Background(), "id"); found || err != nil {
		t.Fatal("unexpected version")
	}
	if newID() == "" {
		t.Fatal("newID is empty")
	}
	service, err := NewService(Dependencies{
		Store:    &memoryStore{},
		Executor: &scriptedExecutor{},
		Versions: approvedVersions{},
		Clock:    fixedClock{},
	})
	if err != nil {
		t.Fatal(err)
	}
	topic := "topic"
	if prepared, prepareErr := service.Prepare(context.Background(), Input{Kind: "initial", Topic: &topic}); prepareErr != nil || prepared.request.ID == "" {
		t.Fatalf("Prepare() = %+v, %v", prepared, prepareErr)
	}
}

func TestPrepareCoversInputsAndVersionFailures(t *testing.T) {
	topic := " topic "
	instructions := " instructions "
	sourceID := "00000000-0000-4000-8000-000000000001"
	for _, testCase := range []struct {
		name     string
		service  *Service
		input    Input
		wantErr  error
		wantText string
	}{
		{
			name:    "nil service",
			service: nil,
			input: Input{
				Kind: "initial",
			},
			wantErr: ErrInvalidInput,
		},
		{
			name:    "initial with instructions",
			service: testService(t, &memoryStore{}, &scriptedExecutor{}, approvedVersions{}),
			input: Input{
				Kind:         "initial",
				Topic:        &topic,
				Instructions: &instructions,
			},
			wantText: "題材: topic\n指示: instructions",
		},
		{
			name:    "initial with source",
			service: testService(t, &memoryStore{}, &scriptedExecutor{}, approvedVersions{}),
			input: Input{
				Kind:            "initial",
				Topic:           &topic,
				SourceVersionID: &sourceID,
			},
			wantErr: ErrInvalidInput,
		},
		{
			name:    "revision with topic",
			service: testService(t, &memoryStore{}, &scriptedExecutor{}, approvedVersions{}),
			input: Input{
				Kind:            "revision",
				Topic:           &topic,
				Instructions:    &instructions,
				SourceVersionID: &sourceID,
			},
			wantErr: ErrInvalidInput,
		},
		{
			name:    "revision without instructions",
			service: testService(t, &memoryStore{}, &scriptedExecutor{}, approvedVersions{}),
			input: Input{
				Kind:            "revision",
				SourceVersionID: &sourceID,
			},
			wantErr: ErrInvalidInput,
		},
		{
			name:    "unknown kind",
			service: testService(t, &memoryStore{}, &scriptedExecutor{}, approvedVersions{}),
			input: Input{
				Kind: "unknown",
			},
			wantErr: ErrInvalidInput,
		},
		{
			name:    "revision succeeds",
			service: testService(t, &memoryStore{}, &scriptedExecutor{}, approvedVersions{}),
			input: Input{
				Kind:            "revision",
				Instructions:    &instructions,
				SourceVersionID: &sourceID,
			},
			wantText: "元HTML:\n<!doctype html>",
		},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			prepared, err := testCase.service.Prepare(context.Background(), testCase.input)
			if !errors.Is(err, testCase.wantErr) {
				t.Fatalf("Prepare() error = %v, want %v", err, testCase.wantErr)
			}
			if testCase.wantText != "" && !contains(prepared.prompt, testCase.wantText) {
				t.Fatalf("prompt = %q, want %q", prepared.prompt, testCase.wantText)
			}
		})
	}
	service := testService(t, &memoryStore{}, &scriptedExecutor{}, errorVersions{})
	if _, err := service.Prepare(context.Background(), Input{
		Kind:            "revision",
		Instructions:    &instructions,
		SourceVersionID: &sourceID,
	}); !errors.Is(err, ErrSourceUnavailable) {
		t.Fatalf("Prepare() error = %v, want source unavailable", err)
	}
	invalidInitialService := testServiceWithDependencies(t, &memoryStore{}, &scriptedExecutor{}, approvedVersions{}, zeroClock{}, sequenceID())
	if _, err := invalidInitialService.Prepare(context.Background(), Input{Kind: "initial", Topic: &topic}); !errors.Is(err, ErrInvalidInput) {
		t.Fatalf("Prepare() error = %v, want invalid input", err)
	}
	invalidRevisionService := testServiceWithDependencies(t, &memoryStore{}, &scriptedExecutor{}, approvedVersions{}, zeroClock{}, sequenceID())
	if _, err := invalidRevisionService.Prepare(context.Background(), Input{
		Kind:            "revision",
		Instructions:    &instructions,
		SourceVersionID: &sourceID,
	}); !errors.Is(err, ErrInvalidInput) {
		t.Fatalf("Prepare() error = %v, want invalid input", err)
	}
}

func TestCreateRunningAndExecutePersistenceFailures(t *testing.T) {
	topic := "topic"
	for _, testCase := range []struct {
		name    string
		result  ExecutionResult
		store   *memoryStore
		prepare bool
	}{
		{name: "create running fails", store: &memoryStore{createErr: errors.New("write")}, prepare: true},
		{name: "rejected write fails", result: ExecutionResult{ShutdownRejected: true}, store: &memoryStore{rejectedErr: errors.New("write")}},
		{name: "success write fails", result: ExecutionResult{HTML: "<!doctype html><html><head></head><body></body></html>"}, store: &memoryStore{succeededErr: errors.New("write")}},
		{name: "interrupted write fails", result: ExecutionResult{ShutdownInterrupted: true}, store: &memoryStore{interruptedErr: errors.New("write")}},
		{name: "terminal write fails", result: ExecutionResult{Unavailable: true}, store: &memoryStore{failedErr: errors.New("write")}},
		{name: "intermediate write fails", result: ExecutionResult{Unavailable: true}, store: &memoryStore{intermediateErr: errors.New("write")}},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			results := []ExecutionResult{testCase.result}
			if testCase.name == "terminal write fails" {
				results = []ExecutionResult{{Unavailable: true}, {Unavailable: true}, {Unavailable: true}, {Unavailable: true}}
			}
			service := testService(t, testCase.store, &scriptedExecutor{results: results}, approvedVersions{})
			prepared, err := service.Prepare(context.Background(), Input{Kind: "initial", Topic: &topic})
			if err != nil {
				t.Fatal(err)
			}
			if testCase.prepare {
				if err := service.CreateRunning(context.Background(), prepared); !errors.Is(err, ErrPersistence) {
					t.Fatalf("CreateRunning() error = %v", err)
				}
				return
			}
			if _, err := service.Execute(context.Background(), prepared); !errors.Is(err, ErrPersistence) {
				t.Fatalf("Execute() error = %v", err)
			}
		})
	}
	if err := testService(t, &memoryStore{}, &scriptedExecutor{}, approvedVersions{}).CreateRunning(context.Background(), Prepared{}); !errors.Is(err, ErrPersistence) {
		t.Fatalf("CreateRunning() error = %v", err)
	}
	originalLimit := generationAttemptLimit
	t.Cleanup(func() { generationAttemptLimit = originalLimit })
	generationAttemptLimit = 0
	prepared, err := testService(t, &memoryStore{}, &scriptedExecutor{}, approvedVersions{}).Prepare(context.Background(), Input{Kind: "initial", Topic: &topic})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := testService(t, &memoryStore{}, &scriptedExecutor{}, approvedVersions{}).Execute(context.Background(), prepared); !errors.Is(err, ErrPersistence) {
		t.Fatalf("Execute() error = %v", err)
	}
}

func TestExecutorFunctionAndNewIDFallback(t *testing.T) {
	executor := ExecutorFunc(func(ctx context.Context, prompt string) ExecutionResult {
		if ctx == nil || prompt != "prompt" {
			t.Fatal("executor arguments were not forwarded")
		}
		return ExecutionResult{Unavailable: true}
	})
	if !executor.Execute(context.Background(), "prompt").Unavailable {
		t.Fatal("executor result was not returned")
	}
	originalRandomRead := randomRead
	originalParseHTML := parseHTML
	t.Cleanup(func() {
		randomRead = originalRandomRead
		parseHTML = originalParseHTML
	})
	randomRead = func([]byte) (int, error) { return 0, errors.New("random unavailable") }
	if got := newID(); got != "00000000-0000-4000-8000-000000000000" {
		t.Fatalf("newID() = %q", got)
	}
	parseHTML = func(io.Reader) (*html.Node, error) { return nil, errors.New("parse failed") }
	if validHTML("<!doctype html><html><head></head><body></body></html>") {
		t.Fatal("validHTML accepted parse failure")
	}
}

func TestValidHTML(t *testing.T) {
	for _, testCase := range []struct {
		name  string
		value string
		want  bool
	}{
		{name: "empty", value: "", want: false},
		{name: "doctype missing", value: "<html><head></head><body></body></html>", want: false},
		{name: "head closing missing", value: "<!doctype html><html><head><body></body></html>", want: false},
		{name: "invalid nesting", value: "<!doctype html><html><head></head><body></html></body>", want: false},
		{name: "doctype after html", value: "<html><!doctype html><head></head><body></body></html>", want: false},
		{name: "duplicate html", value: "<!doctype html><html><head></head><body></body></html><html></html>", want: false},
		{name: "doctype after valid html", value: "<!doctype html><html><!doctype html><head></head><body></body></html>", want: false},
		{name: "duplicate head", value: "<!doctype html><html><head></head><head></head><body></body></html>", want: false},
		{name: "body before head closes", value: "<!doctype html><html><head><body></body></head></html>", want: false},
		{name: "head closes before it starts", value: "<!doctype html><html></head><head></head><body></body></html>", want: false},
		{name: "body closes before it starts", value: "<!doctype html><html><head></head></body><body></body></html>", want: false},
		{name: "non utf8", value: string([]byte{0xff}), want: false},
		{name: "complete document", value: "<!doctype html><html><head></head><body></body></html>", want: true},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			if got := validHTML(testCase.value); got != testCase.want {
				t.Fatalf("validHTML(%q)=%t", testCase.value, got)
			}
		})
	}
}

func testService(t *testing.T, store Store, executor Executor, versions VersionSource) *Service {
	t.Helper()
	return testServiceWithID(t, store, executor, versions, sequenceID())
}

func testServiceWithID(t *testing.T, store Store, executor Executor, versions VersionSource, newID func() string) *Service {
	t.Helper()
	return testServiceWithDependencies(t, store, executor, versions, fixedClock{}, newID)
}

func testServiceWithDependencies(t *testing.T, store Store, executor Executor, versions VersionSource, clock Clock, newID func() string) *Service {
	t.Helper()
	service, err := NewService(Dependencies{
		Store:    store,
		Executor: executor,
		Versions: versions,
		Clock:    clock,
		NewID:    newID,
	})
	if err != nil {
		t.Fatal(err)
	}

	return service
}

type fixedClock struct{}

func (fixedClock) Now() time.Time { return time.Date(2026, 8, 22, 0, 0, 0, 0, time.UTC) }

type zeroClock struct{}

func (zeroClock) Now() time.Time { return time.Time{} }

type scriptedExecutor struct {
	results []ExecutionResult
	calls   int
}

func (s *scriptedExecutor) Execute(context.Context, string) ExecutionResult {
	result := s.results[s.calls]
	s.calls++
	return result
}

type approvedVersions struct{}

func (approvedVersions) FindApprovedHTML(context.Context, string) (string, bool, error) {
	return "<!doctype html><html><head></head><body>old</body></html>", true, nil
}

type unavailableVersions struct{}

func (unavailableVersions) FindApprovedHTML(context.Context, string) (string, bool, error) {
	return "", false, nil
}

type memoryStore struct {
	intermediate    int
	succeeded       int
	failed          int
	rejected        int
	createErr       error
	intermediateErr error
	succeededErr    error
	failedErr       error
	interruptedErr  error
	rejectedErr     error
}

func (s *memoryStore) CreateRunningGenerationRequest(context.Context, domaingeneration.Request) error {
	return s.createErr
}
func (s *memoryStore) RecordFailedGenerationAttempt(context.Context, domaingeneration.Attempt) error {
	s.intermediate++
	return s.intermediateErr
}
func (s *memoryStore) CompleteGenerationSucceeded(context.Context, domaingeneration.Attempt, domaingeneration.Candidate, time.Time) error {
	s.succeeded++
	return s.succeededErr
}
func (s *memoryStore) CompleteGenerationFailed(context.Context, domaingeneration.Attempt, time.Time) error {
	s.failed++
	return s.failedErr
}
func (s *memoryStore) CompleteGenerationInterrupted(context.Context, domaingeneration.Attempt, time.Time) error {
	s.failed++
	return s.interruptedErr
}
func (s *memoryStore) CompleteGenerationRejected(context.Context, string, time.Time) error {
	s.rejected++
	return s.rejectedErr
}

type errorVersions struct{}

func (errorVersions) FindApprovedHTML(context.Context, string) (string, bool, error) {
	return "", false, errors.New("version unavailable")
}

func contains(value, substring string) bool { return strings.Contains(value, substring) }
func sequenceID() func() string {
	next := 0
	return func() string { next++; return "00000000-0000-4000-8000-00000000000" + string(rune('0'+next)) }
}
