package generation

import (
	"context"
	"time"

	domaingeneration "github.com/yukihito-jokyu/topic2html/backend/domain/generation"
)

type Store interface {
	CreateRunningGenerationRequest(context.Context, domaingeneration.Request) error
	RecordFailedGenerationAttempt(context.Context, domaingeneration.Attempt) error
	CompleteGenerationSucceeded(context.Context, domaingeneration.Attempt, domaingeneration.Candidate, time.Time) error
	CompleteGenerationFailed(context.Context, domaingeneration.Attempt, time.Time) error
	CompleteGenerationInterrupted(context.Context, domaingeneration.Attempt, time.Time) error
	CompleteGenerationRejected(context.Context, string, time.Time) error
}

type ExecutionResult struct {
	HTML                string
	ShutdownRejected    bool
	ShutdownInterrupted bool
	Unavailable         bool
}
type Executor interface {
	Execute(context.Context, string) ExecutionResult
}
type ExecutorFunc func(context.Context, string) ExecutionResult

func (f ExecutorFunc) Execute(ctx context.Context, prompt string) ExecutionResult {
	return f(ctx, prompt)
}

type VersionSource interface {
	FindApprovedHTML(context.Context, string) (string, bool, error)
}
type Clock interface{ Now() time.Time }
type SystemClock struct{}

func (SystemClock) Now() time.Time { return time.Now().UTC() }

// UnavailableVersionSourceはFEAT-003導入前にrevisionを安全に拒否する本番adapterです。
type UnavailableVersionSource struct{}

func (UnavailableVersionSource) FindApprovedHTML(context.Context, string) (string, bool, error) {
	return "", false, nil
}
