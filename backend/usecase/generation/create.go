// Package generation は解説HTML生成のアプリケーション操作を提供する。
package generation

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"errors"
	"strings"
	"time"
	"unicode/utf8"

	"golang.org/x/net/html"

	domaingeneration "github.com/yukihito-jokyu/topic2html/backend/domain/generation"
)

const (
	generationUnavailableSummary = "生成サービスに接続できませんでした。"
	invalidHTMLSummary           = "HTML文書の形式を確認できませんでした。"
)

var (
	ErrInvalidInput              = errors.New("invalid generation request")
	ErrSourceUnavailable         = errors.New("source version is not available")
	ErrPersistence               = errors.New("generation persistence failed")
	randomRead                   = rand.Read
	parseHTML                    = html.Parse
	generationAttemptLimit int16 = 4
)

// InputはHTTP adapterが検証前のJSONから変換する入力です。
type Input struct {
	Kind            string
	Topic           *string
	Instructions    *string
	SourceVersionID *string
}

// Dependenciesは生成operationの外部境界です。
type Dependencies struct {
	Store    Store
	Executor Executor
	Versions VersionSource
	Clock    Clock
	NewID    func() string
}

// Serviceは一つの生成要求の準備、T1、実行を所有します。
type Service struct{ dependencies Dependencies }

// ServerContextはHTTP接続の生存期間に依存しない生成実行用contextを返します。
func (s *Service) ServerContext() context.Context {
	return context.Background()
}

// NewServiceは依存を検証してServiceを作成します。
func NewService(dependencies Dependencies) (*Service, error) {
	if dependencies.Store == nil || dependencies.Executor == nil || dependencies.Versions == nil || dependencies.Clock == nil {
		return nil, errors.New("generation dependencies are required")
	}
	if dependencies.NewID == nil {
		dependencies.NewID = newID
	}

	return &Service{
		dependencies: dependencies,
	}, nil
}

// PreparedはT1前に検証済みで、秘密値を含まない実行準備です。
type Prepared struct {
	request domaingeneration.Request
	prompt  string
}

// Prepareはkind固有入力とrevision sourceを検証し、promptをServer側で組み立てます。
func (s *Service) Prepare(ctx context.Context, input Input) (Prepared, error) {
	if s == nil {
		return Prepared{}, ErrInvalidInput
	}
	instructions, instructionsSet := normalized(input.Instructions)
	switch domaingeneration.Kind(input.Kind) {
	case domaingeneration.KindInitial:
		topic, topicSet := normalized(input.Topic)
		if !topicSet || input.SourceVersionID != nil {
			return Prepared{}, ErrInvalidInput
		}
		var savedInstructions *string
		if instructionsSet {
			savedInstructions = &instructions
		}
		now := s.dependencies.Clock.Now()
		request := domaingeneration.Request{
			ID:           s.dependencies.NewID(),
			Kind:         domaingeneration.KindInitial,
			Topic:        &topic,
			Instructions: savedInstructions,
			State:        domaingeneration.StateRunning,
			CreatedAt:    now,
		}
		if request.ValidateRunning() != nil {
			return Prepared{}, ErrInvalidInput
		}

		return Prepared{
			request: request,
			prompt:  initialPrompt(topic, savedInstructions),
		}, nil
	case domaingeneration.KindRevision:
		sourceID, sourceSet := normalized(input.SourceVersionID)
		if input.Topic != nil || !instructionsSet || !sourceSet {
			return Prepared{}, ErrInvalidInput
		}
		sourceHTML, found, err := s.dependencies.Versions.FindApprovedHTML(ctx, sourceID)
		if err != nil || !found {
			return Prepared{}, ErrSourceUnavailable
		}
		now := s.dependencies.Clock.Now()
		request := domaingeneration.Request{
			ID:              s.dependencies.NewID(),
			Kind:            domaingeneration.KindRevision,
			Instructions:    &instructions,
			SourceVersionID: &sourceID,
			State:           domaingeneration.StateRunning,
			CreatedAt:       now,
		}
		if request.ValidateRunning() != nil {
			return Prepared{}, ErrInvalidInput
		}

		return Prepared{
			request: request,
			prompt:  revisionPrompt(sourceHTML, instructions),
		}, nil
	default:
		return Prepared{}, ErrInvalidInput
	}
}

// CreateRunningはFEAT-001 mutation transaction内でT1を保存します。
func (s *Service) CreateRunning(ctx context.Context, prepared Prepared) error {
	if prepared.request.ValidateRunning() != nil {
		return ErrPersistence
	}
	if err := s.dependencies.Store.CreateRunningGenerationRequest(ctx, prepared.request); err != nil {
		return ErrPersistence
	}

	return nil
}

// ExecuteはT1後に最大4回実行し、最終状態だけを返します。
func (s *Service) Execute(ctx context.Context, prepared Prepared) (domaingeneration.Record, error) {
	attempts := make([]domaingeneration.Attempt, 0, 4)
	for number := int16(1); number <= generationAttemptLimit; number++ {
		startedAt := s.dependencies.Clock.Now()
		result := s.dependencies.Executor.Execute(ctx, prepared.prompt)
		completedAt := s.dependencies.Clock.Now()
		if result.ShutdownRejected {
			if err := s.dependencies.Store.CompleteGenerationRejected(ctx, prepared.request.ID, completedAt); err != nil {
				return domaingeneration.Record{}, ErrPersistence
			}

			return failedRecord(prepared.request, attempts, completedAt, domaingeneration.FailureGenerationUnavailable), nil
		}
		if !result.ShutdownInterrupted && !result.Unavailable && validHTML(result.HTML) {
			attempt := succeededAttempt(s.dependencies.NewID(), prepared.request.ID, number, startedAt, completedAt)
			candidate := domaingeneration.Candidate{
				ID:          s.dependencies.NewID(),
				RequestID:   prepared.request.ID,
				HTML:        result.HTML,
				ValidatedAt: completedAt,
				CreatedAt:   completedAt,
			}
			if err := s.dependencies.Store.CompleteGenerationSucceeded(ctx, attempt, candidate, completedAt); err != nil {
				return domaingeneration.Record{}, ErrPersistence
			}
			request := prepared.request
			request.State = domaingeneration.StateCompletedSucceeded
			request.CompletedAt = &completedAt

			attempts = append(attempts, attempt)

			return domaingeneration.Record{
				Request:   request,
				Attempts:  attempts,
				Candidate: &candidate,
			}, nil
		}
		failure := domaingeneration.FailureGenerationUnavailable
		if !result.ShutdownInterrupted && !result.Unavailable {
			failure = domaingeneration.FailureInvalidHTML
		}
		attempt := failedAttempt(s.dependencies.NewID(), prepared.request.ID, number, startedAt, completedAt, failure)
		if result.ShutdownInterrupted {
			if err := s.dependencies.Store.CompleteGenerationInterrupted(ctx, attempt, completedAt); err != nil {
				return domaingeneration.Record{}, ErrPersistence
			}

			attempts = append(attempts, attempt)

			return failedRecord(prepared.request, attempts, completedAt, failure), nil
		}
		if number == 4 {
			if err := s.dependencies.Store.CompleteGenerationFailed(ctx, attempt, completedAt); err != nil {
				return domaingeneration.Record{}, ErrPersistence
			}

			attempts = append(attempts, attempt)

			return failedRecord(prepared.request, attempts, completedAt, failure), nil
		}
		if err := s.dependencies.Store.RecordFailedGenerationAttempt(ctx, attempt); err != nil {
			return domaingeneration.Record{}, ErrPersistence
		}
		attempts = append(attempts, attempt)
	}

	return domaingeneration.Record{}, ErrPersistence
}

func normalized(value *string) (string, bool) {
	if value == nil {
		return "", false
	}
	trimmed := strings.TrimSpace(*value)

	return trimmed, trimmed != ""
}

func initialPrompt(topic string, instructions *string) string {
	if instructions == nil {
		return "次の題材を解説する完全なHTML文書だけを返してください。\n題材: " + topic
	}

	return "次の題材を指示に従って解説する完全なHTML文書だけを返してください。\n題材: " + topic + "\n指示: " + *instructions
}

func revisionPrompt(sourceHTML, instructions string) string {
	return "次のHTMLを指示に従って修正し、完全なHTML文書だけを返してください。\n元HTML:\n" + sourceHTML + "\n指示: " + instructions
}

func succeededAttempt(id, requestID string, number int16, startedAt, completedAt time.Time) domaingeneration.Attempt {
	return domaingeneration.Attempt{
		ID:          id,
		RequestID:   requestID,
		Number:      number,
		Outcome:     domaingeneration.OutcomeSucceeded,
		StartedAt:   startedAt,
		CompletedAt: completedAt,
	}
}

func failedAttempt(id, requestID string, number int16, startedAt, completedAt time.Time, failure domaingeneration.FailureCode) domaingeneration.Attempt {
	summary := failureSummary(failure)

	return domaingeneration.Attempt{
		ID:             id,
		RequestID:      requestID,
		Number:         number,
		Outcome:        domaingeneration.OutcomeFailed,
		FailureCode:    &failure,
		FailureSummary: &summary,
		StartedAt:      startedAt,
		CompletedAt:    completedAt,
	}
}

func failedRecord(request domaingeneration.Request, attempts []domaingeneration.Attempt, completedAt time.Time, failure domaingeneration.FailureCode) domaingeneration.Record {
	summary := failureSummary(failure)
	request.State = domaingeneration.StateCompletedFailed
	request.CompletedAt = &completedAt
	request.FinalFailureCode = &failure
	request.FinalFailureSummary = &summary
	return domaingeneration.Record{
		Request:  request,
		Attempts: attempts,
	}
}

func failureSummary(failure domaingeneration.FailureCode) string {
	if failure == domaingeneration.FailureInvalidHTML {
		return invalidHTMLSummary
	}

	return generationUnavailableSummary
}

func validHTML(value string) bool {
	if value == "" || !utf8.ValidString(value) {
		return false
	}
	if _, err := parseHTML(strings.NewReader(value)); err != nil {
		return false
	}
	parser := html.NewTokenizer(strings.NewReader(value))
	doctype, htmlStart, headStart, bodyStart := false, false, false, false
	htmlEnd, headEnd, bodyEnd := false, false, false
	tracked := make([]string, 0, 3)
	for {
		token := parser.Next()
		switch token {
		case html.ErrorToken:
			return doctype && htmlStart && headStart && bodyStart && htmlEnd && headEnd && bodyEnd
		case html.DoctypeToken:
			if htmlStart {
				return false
			}
			doctype = strings.EqualFold(strings.TrimSpace(parser.Token().Data), "html")
		case html.StartTagToken:
			switch strings.ToLower(parser.Token().Data) {
			case "html":
				if !doctype || htmlStart {
					return false
				}
				htmlStart = true
				tracked = append(tracked, "html")
			case "head":
				if !htmlStart || headStart || bodyStart {
					return false
				}
				headStart = true
				tracked = append(tracked, "head")
			case "body":
				if !htmlStart || !headEnd || bodyStart {
					return false
				}
				bodyStart = true
				tracked = append(tracked, "body")
			}
		case html.EndTagToken:
			switch strings.ToLower(parser.Token().Data) {
			case "html":
				if len(tracked) != 1 || tracked[0] != "html" || !bodyEnd {
					return false
				}
				htmlEnd = true
				tracked = tracked[:0]
			case "head":
				if len(tracked) != 2 || tracked[1] != "head" {
					return false
				}
				headEnd = true
				tracked = tracked[:1]
			case "body":
				if len(tracked) != 2 || tracked[1] != "body" {
					return false
				}
				bodyEnd = true
				tracked = tracked[:1]
			}
		}
	}
}

func newID() string {
	bytes := make([]byte, 16)
	if _, err := randomRead(bytes); err != nil {
		return "00000000-0000-4000-8000-000000000000"
	}
	bytes[6] = (bytes[6] & 0x0f) | 0x40
	bytes[8] = (bytes[8] & 0x3f) | 0x80
	encoded := hex.EncodeToString(bytes)

	return encoded[0:8] + "-" + encoded[8:12] + "-" + encoded[12:16] + "-" + encoded[16:20] + "-" + encoded[20:]
}
