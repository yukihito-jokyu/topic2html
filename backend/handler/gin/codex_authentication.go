package ginadapter

import (
	"net/http"

	"github.com/gin-gonic/gin"
	usecaseauth "github.com/yukihito-jokyu/topic2html/backend/usecase/auth"
)

type CodexAuthenticationHandler struct {
	auth    usecaseauth.AdminSessionService
	service *usecaseauth.CodexAuthenticationService
}

func NewCodexAuthenticationHandler(auth usecaseauth.AdminSessionService, service *usecaseauth.CodexAuthenticationService) *CodexAuthenticationHandler {
	return &CodexAuthenticationHandler{auth: auth, service: service}
}

func (h *CodexAuthenticationHandler) Status(c *gin.Context) {
	if !h.readAllowed(c) {
		return
	}
	s := h.service.Status(c.Request.Context())
	if c.Request.Method == http.MethodHead {
		c.Status(http.StatusOK)
		return
	}
	c.JSON(http.StatusOK, codexStatusResource(s))
}
func (h *CodexAuthenticationHandler) Start(c *gin.Context) {
	if !h.mutationAllowed(c) {
		return
	}
	id, authorization, status, err := h.service.Start(c.Request.Context())
	if err != nil {
		c.JSON(http.StatusServiceUnavailable, errorResponse("codex_authentication_unavailable"))
		return
	}
	if id == "" {
		h.startConflict(c, status)
		return
	}
	response := gin.H{
		"id":                 id,
		"state":              status.State,
		"verification_url":   authorization.VerificationURL,
		"expires_at":         authorization.ExpiresAt,
		"poll_after_seconds": int(authorization.PollAfter.Seconds()),
	}
	if authorization.UserCode != "" {
		response["device_user_code"] = authorization.UserCode
	}
	c.JSON(http.StatusCreated, response)
}
func (h *CodexAuthenticationHandler) Attempt(c *gin.Context) {
	if !h.readAllowed(c) {
		return
	}
	id := c.Param("id")
	if !uuidPattern.MatchString(id) {
		c.JSON(http.StatusNotFound, errorResponse("codex_authentication_attempt_not_found"))
		return
	}
	s, ok := h.service.Attempt(c.Request.Context(), id)
	if !ok {
		c.JSON(http.StatusNotFound, errorResponse("codex_authentication_attempt_not_found"))
		return
	}
	if s.State == usecaseauth.CodexAuthenticationUnavailable {
		c.JSON(http.StatusServiceUnavailable, errorResponse("codex_authentication_unavailable"))
		return
	}
	if c.Request.Method == http.MethodHead {
		c.Status(http.StatusOK)
		return
	}
	c.JSON(http.StatusOK, gin.H{"id": id, "state": s.State, "changed_at": s.ChangedAt})
}
func (h *CodexAuthenticationHandler) Cancel(c *gin.Context) {
	if !h.mutationAllowed(c) {
		return
	}
	id := c.Param("id")
	if !uuidPattern.MatchString(id) {
		c.JSON(http.StatusNotFound, errorResponse("codex_authentication_attempt_not_found"))
		return
	}
	if _, ok := h.service.Cancel(c.Request.Context(), id); !ok {
		c.JSON(http.StatusConflict, errorResponse("codex_authentication_not_cancellable"))
		return
	}
	h.service.Reconcile(c.Request.Context())
	c.Status(http.StatusNoContent)
}
func (h *CodexAuthenticationHandler) readAllowed(c *gin.Context) bool {
	d, e := h.auth.AuthorizeRead(c.Request.Context(), sessionCookie(c.Request))
	if e != nil {
		c.JSON(http.StatusServiceUnavailable, errorResponse("authentication_unavailable"))
		return false
	}
	if d != usecaseauth.GuardAllowed {
		c.JSON(http.StatusUnauthorized, errorResponse("authentication_required"))
		return false
	}
	return true
}
func (h *CodexAuthenticationHandler) mutationAllowed(c *gin.Context) bool {
	d, e := h.auth.AuthorizeMutation(c.Request.Context(), usecaseauth.SessionInput{SessionReference: sessionCookie(c.Request), Origins: c.Request.Header.Values("Origin"), CSRFToken: c.Request.Header.Get("X-CSRF-Token")})
	if e != nil {
		c.JSON(http.StatusServiceUnavailable, errorResponse("authentication_unavailable"))
		return false
	}
	if d == usecaseauth.GuardUnauthenticated {
		c.JSON(http.StatusUnauthorized, errorResponse("authentication_required"))
		return false
	}
	if d == usecaseauth.GuardForbidden {
		c.JSON(http.StatusForbidden, errorResponse("forbidden"))
		return false
	}
	return true
}
func (h *CodexAuthenticationHandler) startConflict(c *gin.Context, status usecaseauth.CodexAuthenticationStatus) {
	code := "codex_authentication_unavailable"
	httpStatus := http.StatusServiceUnavailable
	if status.State == usecaseauth.CodexAuthenticationAuthenticating {
		code = "codex_authentication_in_progress"
		httpStatus = http.StatusConflict
	}
	if status.State == usecaseauth.CodexAuthenticationReady {
		code = "codex_authentication_already_ready"
		httpStatus = http.StatusConflict
	}
	c.JSON(httpStatus, errorResponse(code))
}
func codexStatusResource(s usecaseauth.CodexAuthenticationStatus) gin.H {
	var id any
	if s.State == usecaseauth.CodexAuthenticationAuthenticating && uuidPattern.MatchString(s.AttemptID) {
		id = s.AttemptID
	}
	return gin.H{"state": s.State, "changed_at": s.ChangedAt, "can_start": s.State == usecaseauth.CodexAuthenticationReauthRequired || s.State == usecaseauth.CodexAuthenticationUnavailable, "attempt_id": id}
}
