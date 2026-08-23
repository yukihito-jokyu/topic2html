package ginadapter

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"regexp"

	"github.com/gin-gonic/gin"
	domaingeneration "github.com/yukihito-jokyu/topic2html/backend/domain/generation"
	"github.com/yukihito-jokyu/topic2html/backend/observability"
	usecaseauth "github.com/yukihito-jokyu/topic2html/backend/usecase/auth"
	usecasegeneration "github.com/yukihito-jokyu/topic2html/backend/usecase/generation"
)

type GenerationHandler struct {
	auth       usecaseauth.AdminSessionService
	generation *usecasegeneration.Service
	logger     observability.EventLogger
}

func NewGenerationHandler(auth usecaseauth.AdminSessionService, generation *usecasegeneration.Service, logger observability.EventLogger) *GenerationHandler {
	return &GenerationHandler{
		auth:       auth,
		generation: generation,
		logger:     logger,
	}
}

type createGenerationRequest struct {
	Kind            string  `json:"kind"`
	Topic           *string `json:"topic"`
	Instructions    *string `json:"instructions"`
	SourceVersionID *string `json:"source_version_id"`
}

func (h *GenerationHandler) Create(c *gin.Context) {
	guardInput := usecaseauth.SessionInput{
		SessionReference: sessionCookie(c.Request),
		Origins:          c.Request.Header.Values("Origin"),
		CSRFToken:        c.Request.Header.Get("X-CSRF-Token"),
	}
	decision, err := h.auth.AuthorizeMutation(c.Request.Context(), guardInput)
	if err != nil {
		c.JSON(http.StatusServiceUnavailable, errorResponse("authentication_unavailable"))
		return
	}
	if decision == usecaseauth.GuardUnauthenticated {
		c.JSON(http.StatusUnauthorized, errorResponse("authentication_required"))
		return
	}
	if decision == usecaseauth.GuardForbidden {
		c.JSON(http.StatusForbidden, errorResponse("forbidden"))
		return
	}
	input, ok := decodeGenerationInput(c)
	if !ok {
		return
	}
	prepared, prepareErr := h.generation.Prepare(c.Request.Context(), input)
	if prepareErr != nil {
		h.writePrepareError(c, prepareErr)
		return
	}
	var operationErr error
	decision, err = h.auth.RunAuthorizedAdminStateChange(c.Request.Context(), guardInput, func(ctx context.Context) error {
		operationErr = h.generation.CreateRunning(ctx, prepared)

		return operationErr
	})
	if operationErr != nil {
		c.JSON(http.StatusInternalServerError, errorResponse("internal_error"))
		return
	}
	if err != nil {
		c.JSON(http.StatusServiceUnavailable, errorResponse("authentication_unavailable"))
		return
	}
	if decision == usecaseauth.GuardUnauthenticated {
		c.JSON(http.StatusUnauthorized, errorResponse("authentication_required"))
		return
	}
	if decision == usecaseauth.GuardForbidden {
		c.JSON(http.StatusForbidden, errorResponse("forbidden"))
		return
	}
	// request contextは切断でcancelされるため、T1後の実行はServer所有contextで完走する。
	record, err := h.generation.Execute(h.generation.ServerContext(), prepared)
	if err != nil {
		h.logger.Error(h.generation.ServerContext(), "generation.create.failed", err)
		if c.Request.Context().Err() == nil {
			c.JSON(http.StatusInternalServerError, errorResponse("internal_error"))
		}
		return
	}
	if c.Request.Context().Err() != nil {
		return
	}
	if record.Request.State == domaingeneration.StateCompletedSucceeded {
		c.JSON(http.StatusCreated, generationResource(record))
		return
	}
	c.JSON(http.StatusUnprocessableEntity, gin.H{
		"error": gin.H{
			"code":    "generation_failed",
			"summary": "HTMLの生成を完了できませんでした。新しい要求としてもう一度お試しください。",
		},
		"generation_request": generationResource(record),
	})
}

func decodeGenerationInput(c *gin.Context) (usecasegeneration.Input, bool) {
	decoder := json.NewDecoder(http.MaxBytesReader(c.Writer, c.Request.Body, 1<<20))
	decoder.DisallowUnknownFields()
	var body createGenerationRequest
	if err := decoder.Decode(&body); err != nil || decoder.Decode(&struct{}{}) != io.EOF {
		c.JSON(http.StatusBadRequest, errorResponse("invalid_generation_request"))
		return usecasegeneration.Input{}, false
	}
	if body.SourceVersionID != nil && !uuidPattern.MatchString(*body.SourceVersionID) {
		c.JSON(http.StatusBadRequest, errorResponse("invalid_generation_request"))
		return usecasegeneration.Input{}, false
	}

	return usecasegeneration.Input{
		Kind:            body.Kind,
		Topic:           body.Topic,
		Instructions:    body.Instructions,
		SourceVersionID: body.SourceVersionID,
	}, true
}

func (h *GenerationHandler) writePrepareError(c *gin.Context, err error) {
	if errors.Is(err, usecasegeneration.ErrSourceUnavailable) {
		c.JSON(http.StatusConflict, errorResponse("source_version_not_available"))
		return
	}
	c.JSON(http.StatusBadRequest, errorResponse("invalid_generation_request"))
}

var uuidPattern = regexp.MustCompile(`^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-5][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$`)

func generationResource(record domaingeneration.Record) gin.H {
	request := record.Request
	attempts := make([]gin.H, 0, len(record.Attempts))
	for _, attempt := range record.Attempts {
		attempts = append(attempts, gin.H{
			"number":          attempt.Number,
			"outcome":         attempt.Outcome,
			"failure_code":    attempt.FailureCode,
			"failure_summary": attempt.FailureSummary,
		})
	}
	var candidate any
	if record.Candidate != nil {
		candidate = gin.H{"id": record.Candidate.ID, "validated_at": record.Candidate.ValidatedAt}
	}
	var failure any
	if request.FinalFailureCode != nil {
		failure = gin.H{"code": request.FinalFailureCode, "summary": request.FinalFailureSummary}
	}

	return gin.H{
		"id":                request.ID,
		"kind":              request.Kind,
		"state":             request.State,
		"topic":             request.Topic,
		"instructions":      request.Instructions,
		"source_version_id": request.SourceVersionID,
		"created_at":        request.CreatedAt,
		"completed_at":      request.CompletedAt,
		"attempts":          attempts,
		"candidate":         candidate,
		"failure":           failure,
	}
}
