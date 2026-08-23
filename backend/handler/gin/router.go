package ginadapter

import (
	"github.com/gin-gonic/gin"
	"github.com/yukihito-jokyu/topic2html/backend/observability"
	usecaseauth "github.com/yukihito-jokyu/topic2html/backend/usecase/auth"
	usecasegeneration "github.com/yukihito-jokyu/topic2html/backend/usecase/generation"
)

// NewRouterはHTTPルーターを作成します。
func NewRouter(oauthService usecaseauth.OAuthService, sessionService usecaseauth.AdminSessionService, logger observability.EventLogger) *gin.Engine {
	return NewRouterWithGeneration(oauthService, sessionService, nil, logger)
}

// NewRouterWithGenerationは生成operationを含むHTTPルーターを作成します。
func NewRouterWithGeneration(oauthService usecaseauth.OAuthService, sessionService usecaseauth.AdminSessionService, generationService *usecasegeneration.Service, logger observability.EventLogger) *gin.Engine {
	return NewRouterWithGenerationAndCodexAuthentication(oauthService, sessionService, generationService, nil, logger)
}

// NewRouterWithGenerationAndCodexAuthentication は生成とbroker control-planeを登録します。
func NewRouterWithGenerationAndCodexAuthentication(oauthService usecaseauth.OAuthService, sessionService usecaseauth.AdminSessionService, generationService *usecasegeneration.Service, codexAuthenticationService *usecaseauth.CodexAuthenticationService, logger observability.EventLogger) *gin.Engine {
	router := gin.New()
	oauthHandler := NewOAuthHandler(oauthService, logger)
	sessionHandler := NewSessionHandler(sessionService, logger)
	router.HandleMethodNotAllowed = true
	router.Use(safeRecovery(logger), requestLog(logger))
	router.GET("/health", healthHandler)
	router.POST("/admin/auth/google/start", noStore, oauthHandler.Start)
	router.GET("/auth/google/callback", noStore, oauthHandler.Callback)
	router.GET("/admin/auth/session", noStore, sessionHandler.Bootstrap)
	router.POST("/admin/auth/logout", noStore, sessionHandler.Logout)
	if generationService != nil {
		generationHandler := NewGenerationHandler(sessionService, generationService, logger)
		router.POST("/admin/generation-requests", noStore, generationHandler.Create)
	}
	if codexAuthenticationService != nil {
		codexHandler := NewCodexAuthenticationHandler(sessionService, codexAuthenticationService)
		router.GET("/admin/codex-authentication", noStore, codexHandler.Status)
		router.HEAD("/admin/codex-authentication", noStore, codexHandler.Status)
		router.POST("/admin/codex-authentication/device-authentications", noStore, codexHandler.Start)
		router.GET("/admin/codex-authentication/device-authentications/:id", noStore, codexHandler.Attempt)
		router.HEAD("/admin/codex-authentication/device-authentications/:id", noStore, codexHandler.Attempt)
		router.DELETE("/admin/codex-authentication/device-authentications/:id", noStore, codexHandler.Cancel)
	}

	return router
}
