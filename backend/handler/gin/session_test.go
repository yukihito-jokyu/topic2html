package ginadapter

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/gin-gonic/gin"
	"github.com/yukihito-jokyu/topic2html/backend/observability"
	usecaseauth "github.com/yukihito-jokyu/topic2html/backend/usecase/auth"
)

type sessionRouterService struct {
	bootstrapOutput  usecaseauth.SessionBootstrapOutput
	bootstrapErr     error
	logoutDecision   usecaseauth.GuardDecision
	logoutErr        error
	logoutInput      usecaseauth.SessionInput
	mutationDecision usecaseauth.GuardDecision
	mutationResult   usecaseauth.AdminStateChangeResult
	mutationErr      error
	mutationInput    usecaseauth.SessionInput
}

func (s *sessionRouterService) Bootstrap(context.Context, string) (usecaseauth.SessionBootstrapOutput, error) {
	return s.bootstrapOutput, s.bootstrapErr
}
func (*sessionRouterService) AuthorizeRead(context.Context, string) (usecaseauth.GuardDecision, error) {
	return usecaseauth.GuardUnauthenticated, nil
}
func (s *sessionRouterService) Logout(_ context.Context, input usecaseauth.SessionInput) (usecaseauth.GuardDecision, error) {
	s.logoutInput = input

	return s.logoutDecision, s.logoutErr
}
func (s *sessionRouterService) RunAuthorizedAdminStateChange(_ context.Context, input usecaseauth.SessionInput, _ usecaseauth.AdminStateChangeOperation) (usecaseauth.GuardDecision, usecaseauth.AdminStateChangeResult, error) {
	s.mutationInput = input

	return s.mutationDecision, s.mutationResult, s.mutationErr
}

func TestSessionHandlerBootstrap(t *testing.T) {
	for _, tt := range []struct {
		name       string
		service    sessionRouterService
		withCookie bool
		wantStatus int
		wantBody   string
		wantDelete bool
	}{
		{
			name: "authenticated",
			service: sessionRouterService{
				bootstrapOutput: usecaseauth.SessionBootstrapOutput{
					Authenticated: true,
					CSRFToken:     "csrf",
				},
			},
			withCookie: true,
			wantStatus: http.StatusOK,
			wantBody:   `"csrf_token":"csrf"`,
		},
		{
			name:       "anonymous invalid cookie",
			service:    sessionRouterService{},
			withCookie: true,
			wantStatus: http.StatusOK,
			wantBody:   `"authenticated":false`,
			wantDelete: true,
		},
		{
			name:       "anonymous without cookie",
			service:    sessionRouterService{},
			wantStatus: http.StatusOK,
			wantBody:   `"authenticated":false`,
		},
		{
			name: "unavailable",
			service: sessionRouterService{
				bootstrapErr: errors.New("database"),
			},
			withCookie: true,
			wantStatus: http.StatusServiceUnavailable,
			wantBody:   `"authentication_unavailable"`,
		},
	} {
		t.Run(tt.name, func(t *testing.T) {
			request := httptest.NewRequestWithContext(context.Background(), http.MethodGet, "/admin/auth/session", nil)
			if tt.withCookie {
				request.AddCookie(&http.Cookie{
					Name:     adminSessionCookie,
					Value:    "session",
					Secure:   true,
					HttpOnly: true,
					SameSite: http.SameSiteLaxMode,
				})
			}
			response := httptest.NewRecorder()
			NewRouter(noOpOAuthService{}, &tt.service, observability.NewDiscardLogger()).ServeHTTP(response, request)
			if response.Code != tt.wantStatus || !strings.Contains(response.Body.String(), tt.wantBody) || response.Header().Get("Cache-Control") != "no-store" {
				t.Fatalf("status/body/cache=%d/%q/%q", response.Code, response.Body.String(), response.Header().Get("Cache-Control"))
			}
			if tt.wantDelete != strings.Contains(response.Header().Get("Set-Cookie"), "Max-Age=0") {
				t.Fatalf("Set-Cookie=%q", response.Header().Get("Set-Cookie"))
			}
		})
	}
}

func TestSessionHandlerLogout(t *testing.T) {
	for _, tt := range []struct {
		name       string
		service    sessionRouterService
		wantStatus int
		wantBody   string
		wantDelete bool
	}{
		{
			name: "success",
			service: sessionRouterService{
				logoutDecision: usecaseauth.GuardAllowed,
			},
			wantStatus: http.StatusOK,
			wantBody:   `"authenticated":false`,
			wantDelete: true,
		},
		{
			name: "forbidden",
			service: sessionRouterService{
				logoutDecision: usecaseauth.GuardForbidden,
			},
			wantStatus: http.StatusForbidden,
			wantBody:   `"forbidden"`,
		},
		{
			name: "unavailable",
			service: sessionRouterService{
				logoutErr: errors.New("database"),
			},
			wantStatus: http.StatusServiceUnavailable,
			wantBody:   `"authentication_unavailable"`,
		},
	} {
		t.Run(tt.name, func(t *testing.T) {
			request := httptest.NewRequestWithContext(context.Background(), http.MethodPost, "/admin/auth/logout", nil)
			request.Header.Set("Origin", "https://admin.example.test")
			request.Header.Set("X-CSRF-Token", "csrf")
			request.AddCookie(&http.Cookie{
				Name:     adminSessionCookie,
				Value:    "session",
				Secure:   true,
				HttpOnly: true,
				SameSite: http.SameSiteLaxMode,
			})
			response := httptest.NewRecorder()
			NewRouter(noOpOAuthService{}, &tt.service, observability.NewDiscardLogger()).ServeHTTP(response, request)
			if response.Code != tt.wantStatus || !strings.Contains(response.Body.String(), tt.wantBody) || response.Header().Get("Cache-Control") != "no-store" {
				t.Fatalf("status/body/cache=%d/%q/%q", response.Code, response.Body.String(), response.Header().Get("Cache-Control"))
			}
			if tt.wantDelete != strings.Contains(response.Header().Get("Set-Cookie"), "Max-Age=0") {
				t.Fatalf("Set-Cookie=%q", response.Header().Get("Set-Cookie"))
			}
			if tt.service.logoutInput.CSRFToken != "csrf" || tt.service.logoutInput.SessionReference != "session" {
				t.Fatalf("logout input=%+v", tt.service.logoutInput)
			}
		})
	}
}

func TestSessionHandlerAuthorizeMutationMapsTypedResults(t *testing.T) {
	for _, testCase := range []struct {
		name       string
		service    sessionRouterService
		wantStatus int
		wantBody   string
		wantOK     bool
	}{
		{
			name: "business rejection preserves feature status and code",
			service: sessionRouterService{
				mutationDecision: usecaseauth.GuardAllowed,
				mutationResult: usecaseauth.AdminStateChangeResult{
					Kind:   usecaseauth.BusinessRejection,
					Status: 409,
					Code:   "generation_already_running",
				},
			},
			wantStatus: http.StatusConflict,
			wantBody:   `"generation_already_running"`,
		},
		{
			name: "business unavailable preserves feature status and code",
			service: sessionRouterService{
				mutationDecision: usecaseauth.GuardAllowed,
				mutationResult: usecaseauth.AdminStateChangeResult{
					Kind:   usecaseauth.BusinessUnavailable,
					Status: 503,
					Code:   "generation_unavailable",
				},
			},
			wantStatus: http.StatusServiceUnavailable,
			wantBody:   `"generation_unavailable"`,
		},
		{
			name: "unknown result fails closed",
			service: sessionRouterService{
				mutationDecision: usecaseauth.GuardAllowed,
				mutationResult: usecaseauth.AdminStateChangeResult{
					Kind:   usecaseauth.BusinessUnavailable,
					Status: 503,
					Code:   "private_error",
				},
			},
			wantStatus: http.StatusServiceUnavailable,
			wantBody:   `"authentication_unavailable"`,
		},
		{
			name: "raw error fails closed",
			service: sessionRouterService{
				mutationDecision: usecaseauth.GuardAllowed,
				mutationErr:      errors.New("database detail"),
			},
			wantStatus: http.StatusServiceUnavailable,
			wantBody:   `"authentication_unavailable"`,
		},
		{
			name: "business success delegates response",
			service: sessionRouterService{
				mutationDecision: usecaseauth.GuardAllowed,
				mutationResult: usecaseauth.AdminStateChangeResult{
					Kind: usecaseauth.BusinessSuccess,
				},
			},
			wantStatus: http.StatusNoContent,
			wantOK:     true,
		},
		{
			name: "forbidden guard maps to 403",
			service: sessionRouterService{
				mutationDecision: usecaseauth.GuardForbidden,
			},
			wantStatus: http.StatusForbidden,
			wantBody:   `"forbidden"`,
		},
		{
			name: "unauthenticated guard maps to 401",
			service: sessionRouterService{
				mutationDecision: usecaseauth.GuardUnauthenticated,
			},
			wantStatus: http.StatusUnauthorized,
			wantBody:   `"unauthenticated"`,
		},
		{
			name: "unknown guard decision fails closed",
			service: sessionRouterService{
				mutationDecision: 99,
			},
			wantStatus: http.StatusServiceUnavailable,
			wantBody:   `"authentication_unavailable"`,
		},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			handlerService := testCase.service
			handler := NewSessionHandler(&handlerService, observability.NewDiscardLogger())
			router := gin.New()
			router.Use(noStore)
			router.POST("/test-mutation", func(c *gin.Context) {
				if handler.AuthorizeMutation(c, func(context.Context, usecaseauth.AdminStateChangePersistence) (usecaseauth.AdminStateChangeResult, error) {
					return usecaseauth.AdminStateChangeResult{
						Kind: usecaseauth.BusinessSuccess,
					}, nil
				}) {
					c.Status(http.StatusNoContent)
				}
			})
			request := httptest.NewRequestWithContext(context.Background(), http.MethodPost, "/test-mutation", nil)
			request.Header.Set("Origin", "https://admin.example.test")
			request.Header.Set("X-CSRF-Token", "csrf")
			request.AddCookie(&http.Cookie{
				Name:     adminSessionCookie,
				Value:    "session",
				Secure:   true,
				HttpOnly: true,
				SameSite: http.SameSiteLaxMode,
			})
			response := httptest.NewRecorder()
			router.ServeHTTP(response, request)
			if response.Code != testCase.wantStatus || (testCase.wantBody != "" && !strings.Contains(response.Body.String(), testCase.wantBody)) || response.Header().Get("Cache-Control") != "no-store" {
				t.Fatalf("status/body/cache=%d/%q/%q", response.Code, response.Body.String(), response.Header().Get("Cache-Control"))
			}
			if testCase.wantOK && response.Code != http.StatusNoContent {
				t.Fatalf("success response status=%d", response.Code)
			}
		})
	}
}
