CREATE TABLE codex_authentication_audit_events (
  id UUID PRIMARY KEY,
  authentication_attempt_id UUID,
  event_code TEXT NOT NULL CHECK (event_code IN (
    'started', 'completed', 'expired', 'cancelled', 'failed', 'interrupted', 'logout', 'reauth_required'
  )),
  safe_classification TEXT,
  occurred_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX codex_authentication_audit_events_occurred_idx
  ON codex_authentication_audit_events (occurred_at DESC);
CREATE UNIQUE INDEX codex_authentication_audit_events_attempt_event_uq
  ON codex_authentication_audit_events (authentication_attempt_id, event_code)
  WHERE authentication_attempt_id IS NOT NULL;
