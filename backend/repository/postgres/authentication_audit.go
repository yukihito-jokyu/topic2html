package postgres

import (
	"context"

	"github.com/yukihito-jokyu/topic2html/backend/domain/auth"
)

// RecordCodexAuthenticationAuditEventは試行付きeventを一度だけ確定し、再配信を成功として扱います。
func (s *Store) RecordCodexAuthenticationAuditEvent(ctx context.Context, event auth.AuthenticationAuditEvent) (bool, error) {
	if err := event.Validate(); err != nil {
		return false, err
	}
	transaction, err := s.pool.Begin(ctx)
	if err != nil {
		return false, err
	}
	defer func() { _ = transaction.Rollback(ctx) }()
	tag, err := transaction.Exec(ctx, `INSERT INTO codex_authentication_audit_events (id, authentication_attempt_id, event_code, safe_classification, occurred_at) VALUES ($1,$2,$3,$4,$5) ON CONFLICT (authentication_attempt_id, event_code) WHERE authentication_attempt_id IS NOT NULL DO NOTHING`, event.ID, event.AuthenticationAttemptID, event.EventCode, event.SafeClassification, event.OccurredAt)
	if err != nil {
		return false, err
	}
	if err := transaction.Commit(ctx); err != nil {
		return false, err
	}

	return tag.RowsAffected() == 1, nil
}
