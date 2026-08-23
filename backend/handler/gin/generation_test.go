package ginadapter

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	domaingeneration "github.com/yukihito-jokyu/topic2html/backend/domain/generation"
	"github.com/yukihito-jokyu/topic2html/backend/observability"
	usecaseauth "github.com/yukihito-jokyu/topic2html/backend/usecase/auth"
	usecasegeneration "github.com/yukihito-jokyu/topic2html/backend/usecase/generation"
)

func TestGenerationHandlerCreate(t *testing.T) {
	for _, testCase := range []struct {
		name       string
		result     usecasegeneration.ExecutionResult
		decision   usecaseauth.GuardDecision
		wantStatus int
		wantBody   string
	}{
		{name: "created", result: usecasegeneration.ExecutionResult{HTML: "<!doctype html><html><head></head><body>secret-html</body></html>"}, decision: usecaseauth.GuardAllowed, wantStatus: http.StatusCreated, wantBody: "completed_succeeded"},
		{name: "shutdown rejected", result: usecasegeneration.ExecutionResult{ShutdownRejected: true}, decision: usecaseauth.GuardAllowed, wantStatus: http.StatusUnprocessableEntity, wantBody: "generation_failed"},
		{name: "unauthenticated", decision: usecaseauth.GuardUnauthenticated, wantStatus: http.StatusUnauthorized, wantBody: "authentication_required"},
		{name: "forbidden", decision: usecaseauth.GuardForbidden, wantStatus: http.StatusForbidden, wantBody: "forbidden"},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			store := &generationMemoryStore{}
			executor := &generationResultExecutor{result: testCase.result}
			service, err := usecasegeneration.NewService(usecasegeneration.Dependencies{Store: store, Executor: executor, Versions: generationVersions{}, Clock: generationClock{}, NewID: generationID})
			if err != nil {
				t.Fatal(err)
			}
			router := NewRouterWithGeneration(noOpOAuthService{}, generationSession{decision: testCase.decision}, service, observability.NewDiscardLogger())
			request := httptest.NewRequest(http.MethodPost, "/admin/generation-requests", strings.NewReader(`{"kind":"initial","topic":"Go"}`))
			request.Header.Set("Content-Type", "application/json")
			request.Header.Set("Origin", "https://admin.example.test")
			request.Header.Set("X-CSRF-Token", "csrf")
			response := httptest.NewRecorder()
			router.ServeHTTP(response, request)
			if response.Code != testCase.wantStatus || !strings.Contains(response.Body.String(), testCase.wantBody) || response.Header().Get("Cache-Control") != "no-store" || strings.Contains(response.Body.String(), "secret-html") {
				t.Fatalf("status/body/cache=%d/%q/%q", response.Code, response.Body.String(), response.Header().Get("Cache-Control"))
			}
			if testCase.decision != usecaseauth.GuardAllowed && executor.calls != 0 {
				t.Fatalf("executor calls=%d", executor.calls)
			}
		})
	}
}

func TestGenerationHandlerRejectsInvalidInputAfterGuardWithoutExecution(t *testing.T) {
	store := &generationMemoryStore{}
	executor := &generationResultExecutor{}
	service, err := usecasegeneration.NewService(usecasegeneration.Dependencies{
		Store:    store,
		Executor: executor,
		Versions: generationVersions{},
		Clock:    generationClock{},
		NewID:    generationID,
	})
	if err != nil {
		t.Fatal(err)
	}
	router := NewRouterWithGeneration(noOpOAuthService{}, generationSession{decision: usecaseauth.GuardAllowed}, service, observability.NewDiscardLogger())
	request := httptest.NewRequest(http.MethodPost, "/admin/generation-requests", strings.NewReader(`{"kind":"initial","topic":" "}`))
	request.Header.Set("Content-Type", "application/json")
	response := httptest.NewRecorder()
	router.ServeHTTP(response, request)
	if response.Code != http.StatusBadRequest || executor.calls != 0 {
		t.Fatalf("status=%d executor calls=%d", response.Code, executor.calls)
	}
}

func TestGenerationHandlerRejectsMalformedJSONAndUnavailableSource(t *testing.T) {
	for _, testCase := range []struct {
		name       string
		body       string
		wantStatus int
	}{
		{name: "malformed", body: `{`, wantStatus: http.StatusBadRequest},
		{name: "unknown field", body: `{"kind":"initial","topic":"Go","unknown":true}`, wantStatus: http.StatusBadRequest},
		{name: "trailing value", body: `{"kind":"initial","topic":"Go"} {}`, wantStatus: http.StatusBadRequest},
		{name: "invalid source id", body: `{"kind":"revision","instructions":"revise","source_version_id":"bad"}`, wantStatus: http.StatusBadRequest},
		{name: "unavailable source", body: `{"kind":"revision","instructions":"revise","source_version_id":"00000000-0000-4000-8000-000000000001"}`, wantStatus: http.StatusConflict},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			store := &generationMemoryStore{}
			executor := &generationResultExecutor{}
			service := generationService(t, store, executor)
			response := serveGenerationRequest(NewRouterWithGeneration(noOpOAuthService{}, generationSession{decision: usecaseauth.GuardAllowed}, service, observability.NewDiscardLogger()), context.Background(), testCase.body)
			if response.Code != testCase.wantStatus || executor.calls != 0 {
				t.Fatalf("status=%d executor calls=%d", response.Code, executor.calls)
			}
		})
	}
	tooLarge := `{"kind":"initial","topic":"` + strings.Repeat("x", 1<<20) + `"}`
	response := serveGenerationRequest(NewRouterWithGeneration(noOpOAuthService{}, generationSession{decision: usecaseauth.GuardAllowed}, generationService(t, &generationMemoryStore{}, &generationResultExecutor{}), observability.NewDiscardLogger()), context.Background(), tooLarge)
	if response.Code != http.StatusBadRequest {
		t.Fatalf("oversized status=%d", response.Code)
	}
}

func TestGenerationHandlerMapsAuthorizationAndPersistenceFailures(t *testing.T) {
	for _, testCase := range []struct {
		name       string
		session    generationSession
		store      *generationMemoryStore
		result     usecasegeneration.ExecutionResult
		wantStatus int
	}{
		{name: "guard unavailable", session: generationSession{authorizeErr: errors.New("unavailable")}, store: &generationMemoryStore{}, wantStatus: http.StatusServiceUnavailable},
		{name: "transaction unavailable", session: generationSession{decision: usecaseauth.GuardAllowed, runErr: errors.New("unavailable")}, store: &generationMemoryStore{}, wantStatus: http.StatusServiceUnavailable},
		{name: "transaction unauthenticated", session: generationSession{decision: usecaseauth.GuardAllowed, stateDecision: usecaseauth.GuardUnauthenticated}, store: &generationMemoryStore{}, wantStatus: http.StatusUnauthorized},
		{name: "transaction forbidden", session: generationSession{decision: usecaseauth.GuardAllowed, stateDecision: usecaseauth.GuardForbidden}, store: &generationMemoryStore{}, wantStatus: http.StatusForbidden},
		{name: "create persistence failure", session: generationSession{decision: usecaseauth.GuardAllowed}, store: &generationMemoryStore{createErr: errors.New("write")}, wantStatus: http.StatusInternalServerError},
		{name: "execute persistence failure", session: generationSession{decision: usecaseauth.GuardAllowed}, store: &generationMemoryStore{succeededErr: errors.New("write")}, result: usecasegeneration.ExecutionResult{HTML: "<!doctype html><html><head></head><body></body></html>"}, wantStatus: http.StatusInternalServerError},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			executor := &generationResultExecutor{result: testCase.result}
			service := generationService(t, testCase.store, executor)
			response := serveGenerationRequest(NewRouterWithGeneration(noOpOAuthService{}, testCase.session, service, observability.NewDiscardLogger()), context.Background(), `{"kind":"initial","topic":"Go"}`)
			if response.Code != testCase.wantStatus {
				t.Fatalf("status=%d", response.Code)
			}
		})
	}
}

func TestGenerationHandlerCompletesAfterClientDisconnectWithoutWritingResponse(t *testing.T) {
	store := &generationMemoryStore{}
	executor := &generationResultExecutor{result: usecasegeneration.ExecutionResult{ShutdownRejected: true}}
	service := generationService(t, store, executor)
	requestContext, cancel := context.WithCancel(context.Background())
	cancel()
	request := httptest.NewRequestWithContext(requestContext, http.MethodPost, "/admin/generation-requests", strings.NewReader(`{"kind":"initial","topic":"Go"}`))
	request.Header.Set("Content-Type", "application/json")
	response := httptest.NewRecorder()
	NewRouterWithGeneration(noOpOAuthService{}, generationSession{decision: usecaseauth.GuardAllowed}, service, observability.NewDiscardLogger()).ServeHTTP(response, request)
	if executor.calls != 1 || response.Body.Len() != 0 {
		t.Fatalf("executor calls=%d body=%q", executor.calls, response.Body.String())
	}
}

type generationSession struct {
	decision      usecaseauth.GuardDecision
	stateDecision usecaseauth.GuardDecision
	authorizeErr  error
	runErr        error
}

func (s generationSession) Bootstrap(context.Context, string) (usecaseauth.SessionBootstrapOutput, error) {
	return usecaseauth.SessionBootstrapOutput{}, nil
}
func (s generationSession) AuthorizeRead(context.Context, string) (usecaseauth.GuardDecision, error) {
	return s.decision, nil
}
func (s generationSession) AuthorizeMutation(context.Context, usecaseauth.SessionInput) (usecaseauth.GuardDecision, error) {
	return s.decision, s.authorizeErr
}
func (s generationSession) Logout(context.Context, usecaseauth.SessionInput) (usecaseauth.GuardDecision, error) {
	return s.decision, nil
}
func (s generationSession) RunAuthorizedAdminStateChange(ctx context.Context, _ usecaseauth.SessionInput, operation usecaseauth.AdminStateChangeOperation) (usecaseauth.GuardDecision, error) {
	if s.runErr != nil {
		return usecaseauth.GuardUnauthenticated, s.runErr
	}
	if s.stateDecision != 0 && s.stateDecision != usecaseauth.GuardAllowed {
		return s.stateDecision, nil
	}
	if s.decision != usecaseauth.GuardAllowed {
		return s.decision, nil
	}
	return s.decision, operation(ctx)
}

type generationClock struct{}

func (generationClock) Now() time.Time { return time.Date(2026, 8, 22, 0, 0, 0, 0, time.UTC) }

type generationVersions struct{}

func (generationVersions) FindApprovedHTML(context.Context, string) (string, bool, error) {
	return "", false, nil
}

type generationResultExecutor struct {
	result usecasegeneration.ExecutionResult
	calls  int
}

func (e *generationResultExecutor) Execute(context.Context, string) usecasegeneration.ExecutionResult {
	e.calls++
	return e.result
}

type generationMemoryStore struct {
	createErr    error
	succeededErr error
}

func (s *generationMemoryStore) CreateRunningGenerationRequest(context.Context, domaingeneration.Request) error {
	return s.createErr
}
func (*generationMemoryStore) RecordFailedGenerationAttempt(context.Context, domaingeneration.Attempt) error {
	return nil
}
func (s *generationMemoryStore) CompleteGenerationSucceeded(context.Context, domaingeneration.Attempt, domaingeneration.Candidate, time.Time) error {
	return s.succeededErr
}
func (*generationMemoryStore) CompleteGenerationFailed(context.Context, domaingeneration.Attempt, time.Time) error {
	return nil
}
func (*generationMemoryStore) CompleteGenerationInterrupted(context.Context, domaingeneration.Attempt, time.Time) error {
	return nil
}
func (*generationMemoryStore) CompleteGenerationRejected(context.Context, string, time.Time) error {
	return nil
}
func generationID() string { return "00000000-0000-4000-8000-000000000001" }

func generationService(t *testing.T, store *generationMemoryStore, executor *generationResultExecutor) *usecasegeneration.Service {
	t.Helper()
	service, err := usecasegeneration.NewService(usecasegeneration.Dependencies{
		Store:    store,
		Executor: executor,
		Versions: generationVersions{},
		Clock:    generationClock{},
		NewID:    generationID,
	})
	if err != nil {
		t.Fatal(err)
	}
	return service
}

func serveGenerationRequest(router http.Handler, ctx context.Context, body string) *httptest.ResponseRecorder {
	request := httptest.NewRequestWithContext(ctx, http.MethodPost, "/admin/generation-requests", strings.NewReader(body))
	request.Header.Set("Content-Type", "application/json")
	response := httptest.NewRecorder()
	router.ServeHTTP(response, request)
	return response
}
