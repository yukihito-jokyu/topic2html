package integration_test

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/yukihito-jokyu/topic2html/backend/domain/auth"
	domaingeneration "github.com/yukihito-jokyu/topic2html/backend/domain/generation"
	ginadapter "github.com/yukihito-jokyu/topic2html/backend/handler/gin"
	"github.com/yukihito-jokyu/topic2html/backend/observability"
	"github.com/yukihito-jokyu/topic2html/backend/repository/postgres"
	"github.com/yukihito-jokyu/topic2html/backend/repository/security"
	usecaseauth "github.com/yukihito-jokyu/topic2html/backend/usecase/auth"
	usecasegeneration "github.com/yukihito-jokyu/topic2html/backend/usecase/generation"
)

// TestGenerationRequestHTTPPostgresIntegrationは、認証済みHTTP mutationから実PostgreSQLの生成記録までを検証します。
func TestGenerationRequestHTTPPostgresIntegration(t *testing.T) {
	if *integrationDatabaseURL == "" {
		t.Skip("integration-database-url is not configured")
	}
	ctx := context.Background()
	pool := newSessionIntegrationPool(t, ctx)
	if err := postgres.ApplyMigrations(ctx, pool); err != nil {
		t.Fatal(err)
	}
	store := postgres.NewStore(pool)
	protection, err := security.New("generation-handler-integration-protection-key")
	if err != nil {
		t.Fatal(err)
	}
	authService, reference, csrfToken := newGenerationIntegrationSession(t, ctx, store, protection)

	for index, testCase := range []struct {
		name           string
		body           string
		executorResult []usecasegeneration.ExecutionResult
		versions       usecasegeneration.VersionSource
		status         int
		assert         func(*testing.T, domaingeneration.Record, int)
	}{
		{
			name: "initial request succeeds and persists the candidate",
			body: `{"kind":"initial","topic":"PostgreSQL"}`,
			executorResult: []usecasegeneration.ExecutionResult{
				{
					HTML: "<!doctype html><html><head><title>PostgreSQL</title></head><body><h1>PostgreSQL</h1></body></html>",
				},
			},
			versions: integrationVersionSource{},
			status:   http.StatusCreated,
			assert: func(t *testing.T, record domaingeneration.Record, executorCalls int) {
				t.Helper()
				if record.Request.Kind != domaingeneration.KindInitial || record.Request.State != domaingeneration.StateCompletedSucceeded || record.Candidate == nil || len(record.Attempts) != 1 || record.Attempts[0].Outcome != domaingeneration.OutcomeSucceeded || executorCalls != 1 {
					t.Fatalf("record=%#v executor calls=%d", record, executorCalls)
				}
			},
		},
		{
			name: "unavailable executor completes after four attempts",
			body: `{"kind":"initial","topic":"retry"}`,
			executorResult: []usecasegeneration.ExecutionResult{
				{Unavailable: true},
				{Unavailable: true},
				{Unavailable: true},
				{Unavailable: true},
			},
			versions: integrationVersionSource{},
			status:   http.StatusUnprocessableEntity,
			assert: func(t *testing.T, record domaingeneration.Record, executorCalls int) {
				t.Helper()
				if record.Request.State != domaingeneration.StateCompletedFailed || record.Request.FinalFailureCode == nil || *record.Request.FinalFailureCode != domaingeneration.FailureGenerationUnavailable || record.Candidate != nil || len(record.Attempts) != 4 || executorCalls != 4 {
					t.Fatalf("record=%#v executor calls=%d", record, executorCalls)
				}
			},
		},
		{
			name: "shutdown rejected completes request without an attempt",
			body: `{"kind":"initial","topic":"shutdown rejected"}`,
			executorResult: []usecasegeneration.ExecutionResult{
				{ShutdownRejected: true},
			},
			versions: integrationVersionSource{},
			status:   http.StatusUnprocessableEntity,
			assert: func(t *testing.T, record domaingeneration.Record, executorCalls int) {
				t.Helper()
				if record.Request.State != domaingeneration.StateCompletedFailed || len(record.Attempts) != 0 || executorCalls != 1 {
					t.Fatalf("record=%#v executor calls=%d", record, executorCalls)
				}
			},
		},
		{
			name: "admitted shutdown interruption completes with its first attempt and stops retries",
			body: `{"kind":"initial","topic":"shutdown interrupted"}`,
			executorResult: []usecasegeneration.ExecutionResult{
				{ShutdownInterrupted: true},
				{HTML: "<!doctype html><html><head></head><body>must not run</body></html>"},
			},
			versions: integrationVersionSource{},
			status:   http.StatusUnprocessableEntity,
			assert: func(t *testing.T, record domaingeneration.Record, executorCalls int) {
				t.Helper()
				if record.Request.State != domaingeneration.StateCompletedFailed || len(record.Attempts) != 1 || record.Attempts[0].Number != 1 || executorCalls != 1 {
					t.Fatalf("record=%#v executor calls=%d", record, executorCalls)
				}
			},
		},
		{
			name: "revision with unavailable source creates no request",
			body: `{"kind":"revision","source_version_id":"00000000-0000-4000-8000-000000000999","instructions":"update it"}`,
			executorResult: []usecasegeneration.ExecutionResult{
				{
					HTML: "<!doctype html><html><head></head><body></body></html>",
				},
			},
			versions: integrationVersionSource{found: false},
			status:   http.StatusConflict,
			assert: func(t *testing.T, record domaingeneration.Record, executorCalls int) {
				t.Helper()
				if record.Request.ID != "" || executorCalls != 0 {
					t.Fatalf("record=%#v executor calls=%d", record, executorCalls)
				}
			},
		},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			executor := &integrationExecutor{results: testCase.executorResult}
			generationService, err := usecasegeneration.NewService(usecasegeneration.Dependencies{
				Store:    store,
				Executor: executor,
				Versions: testCase.versions,
				Clock:    usecasegeneration.SystemClock{},
				NewID:    integrationGenerationIDGenerator(index * 10),
			})
			if err != nil {
				t.Fatal(err)
			}
			router := ginadapter.NewRouterWithGeneration(authService, authService, generationService, observability.NewDiscardLogger())
			before := generationRequestCount(t, ctx, pool)
			request := httptest.NewRequestWithContext(ctx, http.MethodPost, "/admin/generation-requests", strings.NewReader(testCase.body))
			request.Header.Set("Content-Type", "application/json")
			request.Header.Set("Origin", "https://admin.example.test")
			request.Header.Set("X-CSRF-Token", csrfToken)
			request.AddCookie(&http.Cookie{
				Name:     adminSessionCookieName,
				Value:    reference,
				Secure:   true,
				HttpOnly: true,
				SameSite: http.SameSiteLaxMode,
			})
			response := httptest.NewRecorder()
			router.ServeHTTP(response, request)
			if response.Code != testCase.status || response.Header().Get("Cache-Control") != "no-store" {
				t.Fatalf("status/cache=%d/%q", response.Code, response.Header().Get("Cache-Control"))
			}
			var resource struct {
				ID                string `json:"id"`
				GenerationRequest struct {
					ID string `json:"id"`
				} `json:"generation_request"`
			}
			if response.Code == http.StatusCreated || response.Code == http.StatusUnprocessableEntity {
				if err := json.Unmarshal(response.Body.Bytes(), &resource); err != nil {
					t.Fatal(err)
				}
			}
			if resource.ID == "" {
				resource.ID = resource.GenerationRequest.ID
			}
			var record domaingeneration.Record
			if resource.ID != "" {
				var found bool
				record, found, err = store.FindGenerationRequest(ctx, resource.ID)
				if err != nil || !found {
					t.Fatalf("generation record found=%t err=%v", found, err)
				}
			}
			if testCase.status == http.StatusConflict && generationRequestCount(t, ctx, pool) != before {
				t.Fatal("revision source failure created a generation request")
			}
			testCase.assert(t, record, executor.calls)
		})
	}
}

// TestGenerationRequestHTTPPostgresPersistenceFailures は、T1〜T4の書込み失敗をHTTP 500とretry停止として検証します。
func TestGenerationRequestHTTPPostgresPersistenceFailures(t *testing.T) {
	if *integrationDatabaseURL == "" {
		t.Skip("integration-database-url is not configured")
	}
	ctx := context.Background()
	pool := newSessionIntegrationPool(t, ctx)
	if err := postgres.ApplyMigrations(ctx, pool); err != nil {
		t.Fatal(err)
	}
	baseStore := postgres.NewStore(pool)
	protection, err := security.New("generation-persistence-integration-protection-key")
	if err != nil {
		t.Fatal(err)
	}
	authService, reference, csrfToken := newGenerationIntegrationSession(t, ctx, baseStore, protection)

	for index, testCase := range []struct {
		name          string
		stage         string
		results       []usecasegeneration.ExecutionResult
		wantCalls     int
		wantPersisted int
	}{
		{
			name:          "T1 create running fails before execution",
			stage:         "t1",
			results:       []usecasegeneration.ExecutionResult{{HTML: "<!doctype html><html><head></head><body></body></html>"}},
			wantCalls:     0,
			wantPersisted: 0,
		},
		{
			name:          "T2 intermediate attempt fails without retry",
			stage:         "t2",
			results:       []usecasegeneration.ExecutionResult{{Unavailable: true}, {HTML: "<!doctype html><html><head></head><body>must not run</body></html>"}},
			wantCalls:     1,
			wantPersisted: 1,
		},
		{
			name:          "T3 completion fails without retry",
			stage:         "t3",
			results:       []usecasegeneration.ExecutionResult{{HTML: "<!doctype html><html><head></head><body></body></html>"}},
			wantCalls:     1,
			wantPersisted: 1,
		},
		{
			name:          "T4 completion fails after its fourth attempt without another retry",
			stage:         "t4",
			results:       []usecasegeneration.ExecutionResult{{Unavailable: true}, {Unavailable: true}, {Unavailable: true}, {Unavailable: true}, {HTML: "<!doctype html><html><head></head><body>must not run</body></html>"}},
			wantCalls:     4,
			wantPersisted: 1,
		},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			executor := &integrationExecutor{results: testCase.results}
			generationService, err := usecasegeneration.NewService(usecasegeneration.Dependencies{
				Store:    failingIntegrationGenerationStore{Store: baseStore, stage: testCase.stage},
				Executor: executor,
				Versions: integrationVersionSource{},
				Clock:    usecasegeneration.SystemClock{},
				NewID:    integrationGenerationIDGenerator(1000 + index*100),
			})
			if err != nil {
				t.Fatal(err)
			}
			before := generationRequestCount(t, ctx, pool)
			response := serveGenerationIntegrationRequest(t, ctx, authService, generationService, reference, csrfToken, `{"kind":"initial","topic":"persist"}`)
			if response.Code != http.StatusInternalServerError || executor.calls != testCase.wantCalls || generationRequestCount(t, ctx, pool) != before+testCase.wantPersisted {
				t.Fatalf("status=%d calls=%d persisted=%d", response.Code, executor.calls, generationRequestCount(t, ctx, pool)-before)
			}
		})
	}
}

// TestGenerationRequestHTTPPostgresDisconnectCompletion は、T1 commit後に切断されてもServer所有contextで完走することを検証します。
func TestGenerationRequestHTTPPostgresDisconnectCompletion(t *testing.T) {
	if *integrationDatabaseURL == "" {
		t.Skip("integration-database-url is not configured")
	}
	ctx := context.Background()
	pool := newSessionIntegrationPool(t, ctx)
	if err := postgres.ApplyMigrations(ctx, pool); err != nil {
		t.Fatal(err)
	}
	store := postgres.NewStore(pool)
	protection, err := security.New("generation-disconnect-integration-protection-key")
	if err != nil {
		t.Fatal(err)
	}
	authService, reference, csrfToken := newGenerationIntegrationSession(t, ctx, store, protection)
	requestContext, cancel := context.WithCancel(ctx)
	defer cancel()
	executor := &integrationExecutor{
		results:   []usecasegeneration.ExecutionResult{{HTML: "<!doctype html><html><head></head><body>completed after disconnect</body></html>"}},
		onExecute: cancel,
	}
	service, err := usecasegeneration.NewService(usecasegeneration.Dependencies{
		Store:    store,
		Executor: executor,
		Versions: integrationVersionSource{},
		Clock:    usecasegeneration.SystemClock{},
		NewID:    integrationGenerationIDGenerator(2000),
	})
	if err != nil {
		t.Fatal(err)
	}
	before := generationRequestCount(t, ctx, pool)
	response := serveGenerationIntegrationRequest(t, requestContext, authService, service, reference, csrfToken, `{"kind":"initial","topic":"disconnect"}`)
	if response.Code != http.StatusOK || response.Body.Len() != 0 || executor.calls != 1 {
		t.Fatalf("status=%d body=%q calls=%d", response.Code, response.Body.String(), executor.calls)
	}
	if generationRequestCount(t, ctx, pool) != before+1 {
		t.Fatal("T1 was not persisted")
	}
	var state domaingeneration.State
	if err := pool.QueryRow(ctx, `SELECT state FROM generation_requests ORDER BY created_at DESC LIMIT 1`).Scan(&state); err != nil || state != domaingeneration.StateCompletedSucceeded {
		t.Fatalf("state=%q err=%v", state, err)
	}
}

func newGenerationIntegrationSession(t *testing.T, ctx context.Context, store *postgres.Store, protection *security.Service) (*usecaseauth.Service, string, string) {
	t.Helper()
	service, err := usecaseauth.NewService(usecaseauth.Dependencies{
		Store:    store,
		Provider: integrationProvider{},
		Security: protection,
		Clock:    usecaseauth.SystemClock{},
		Logger:   observability.NewDiscardLogger(),
	}, "https://admin.example.test", "admin@example.test")
	if err != nil {
		t.Fatal(err)
	}
	reference := "generation-session-reference"
	csrfToken := "generation-csrf-token"
	ciphertext, err := protection.Seal([]byte(csrfToken))
	if err != nil {
		t.Fatal(err)
	}
	now := time.Now().UTC()
	if err := store.CreateAdminSession(ctx, auth.AdminSession{
		ID:                  "00000000-0000-4000-8000-000000000001",
		ReferenceHash:       protection.Hash([]byte(reference)),
		AuthorizedEmail:     "admin@example.test",
		CSRFTokenHash:       protection.Hash([]byte(csrfToken)),
		CSRFTokenCiphertext: ciphertext,
		CreatedAt:           now,
		LastMutationAt:      now,
		AbsoluteExpiresAt:   now.Add(auth.SessionAbsoluteLifetime),
		IdleExpiresAt:       now.Add(auth.SessionIdleLifetime),
	}); err != nil {
		t.Fatal(err)
	}

	return service, reference, csrfToken
}

func generationRequestCount(t *testing.T, ctx context.Context, pool *pgxpool.Pool) int {
	t.Helper()
	var count int
	if err := pool.QueryRow(ctx, "SELECT count(*) FROM generation_requests").Scan(&count); err != nil {
		t.Fatal(err)
	}

	return count
}

func serveGenerationIntegrationRequest(t *testing.T, ctx context.Context, authService *usecaseauth.Service, service *usecasegeneration.Service, reference, csrfToken, body string) *httptest.ResponseRecorder {
	t.Helper()
	request := httptest.NewRequestWithContext(ctx, http.MethodPost, "/admin/generation-requests", strings.NewReader(body))
	request.Header.Set("Content-Type", "application/json")
	request.Header.Set("Origin", "https://admin.example.test")
	request.Header.Set("X-CSRF-Token", csrfToken)
	request.AddCookie(&http.Cookie{
		Name:     adminSessionCookieName,
		Value:    reference,
		Secure:   true,
		HttpOnly: true,
		SameSite: http.SameSiteLaxMode,
	})
	response := httptest.NewRecorder()
	ginadapter.NewRouterWithGeneration(authService, authService, service, observability.NewDiscardLogger()).ServeHTTP(response, request)

	return response
}

type integrationExecutor struct {
	results   []usecasegeneration.ExecutionResult
	calls     int
	onExecute func()
}

func (e *integrationExecutor) Execute(context.Context, string) usecasegeneration.ExecutionResult {
	if e.calls >= len(e.results) {
		return usecasegeneration.ExecutionResult{Unavailable: true}
	}
	result := e.results[e.calls]
	e.calls++
	if e.onExecute != nil {
		e.onExecute()
	}

	return result
}

type failingIntegrationGenerationStore struct {
	*postgres.Store
	stage string
}

func (s failingIntegrationGenerationStore) CreateRunningGenerationRequest(ctx context.Context, request domaingeneration.Request) error {
	if s.stage == "t1" {
		return errors.New("injected T1 persistence failure")
	}

	return s.Store.CreateRunningGenerationRequest(ctx, request)
}

func (s failingIntegrationGenerationStore) RecordFailedGenerationAttempt(ctx context.Context, attempt domaingeneration.Attempt) error {
	if s.stage == "t2" {
		return errors.New("injected T2 persistence failure")
	}

	return s.Store.RecordFailedGenerationAttempt(ctx, attempt)
}

func (s failingIntegrationGenerationStore) CompleteGenerationSucceeded(ctx context.Context, attempt domaingeneration.Attempt, candidate domaingeneration.Candidate, completedAt time.Time) error {
	if s.stage == "t3" {
		return errors.New("injected T3 persistence failure")
	}

	return s.Store.CompleteGenerationSucceeded(ctx, attempt, candidate, completedAt)
}

func (s failingIntegrationGenerationStore) CompleteGenerationFailed(ctx context.Context, attempt domaingeneration.Attempt, completedAt time.Time) error {
	if s.stage == "t4" {
		return errors.New("injected T4 persistence failure")
	}

	return s.Store.CompleteGenerationFailed(ctx, attempt, completedAt)
}

type integrationVersionSource struct{ found bool }

func (s integrationVersionSource) FindApprovedHTML(context.Context, string) (string, bool, error) {
	if !s.found {
		return "", false, nil
	}

	return "<!doctype html><html><head></head><body></body></html>", true, nil
}

func integrationGenerationIDGenerator(next int) func() string {

	return func() string {
		next++

		return fmt.Sprintf("00000000-0000-4000-8000-%012d", next)
	}
}
