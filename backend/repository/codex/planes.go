package codex

import (
	"context"
	"errors"
	"strings"
	"sync"
	"time"
)

// Availability は外部へ公開できる broker の二値状態です。
type Availability string

const (
	AvailabilityAvailable   Availability = "available"
	AvailabilityUnavailable Availability = "unavailable"
)

// AuthenticationState は credential を含まない認証試行の安全な状態です。
type AuthenticationState string

const (
	AuthenticationReauthRequired AuthenticationState = "reauth_required"
	AuthenticationAuthenticating AuthenticationState = "authenticating"
	AuthenticationReady          AuthenticationState = "ready"
	AuthenticationUnavailable    AuthenticationState = "unavailable"
	AuthenticationCompleted      AuthenticationState = "completed"
	AuthenticationExpired        AuthenticationState = "expired"
	AuthenticationCancelled      AuthenticationState = "cancelled"
	AuthenticationFailed         AuthenticationState = "failed"
	AuthenticationInterrupted    AuthenticationState = "interrupted"
)

// DeviceAuthorization は開始応答でだけ扱う短命な値です。永続化やログ出力には使いません。
type DeviceAuthorization struct {
	VerificationURL string
	UserCode        string
	ExpiresAt       time.Time
	PollAfter       time.Duration
}

// AuthenticationStatus は status/get_attempt に返せる安全な状態です。
type AuthenticationStatus struct {
	AttemptID string
	State     AuthenticationState
	ChangedAt time.Time
}

// TerminalAuthenticationEvent は Backend が最小監査へ reconcile する outbox event です。
type TerminalAuthenticationEvent struct {
	AttemptID          string
	EventCode          string
	SafeClassification string
	OccurredAt         time.Time
}

// AuthenticationDriver は broker 内だけで device authorization と credential を扱う port です。
// いずれの引数・戻り値にも Google session、外部 identity、credential を含めません。
type AuthenticationDriver interface {
	Start(context.Context, string) (DeviceAuthorization, error)
	Status(context.Context, string) (AuthenticationStatus, error)
	Cancel(context.Context, string) error
}

// ReadinessChecker は CLI 再検査と app-server readiness probe をまとめる port です。
type ReadinessChecker interface {
	CheckCLI(context.Context) error
	CheckAppServer(context.Context) error
}

// PlaneService は broker の data/control/availability plane を分離します。
type PlaneService struct {
	broker       *Broker
	driver       AuthenticationDriver
	readiness    ReadinessChecker
	now          func() time.Time
	mu           sync.Mutex
	ready        bool
	state        AuthenticationStatus
	attempts     map[string]AuthenticationStatus
	outbox       map[string]TerminalAuthenticationEvent
	acknowledged map[string]struct{}
	stateStore   AuthenticationStateStore
}

// NewPlaneService は broker 専用の plane service を作成します。
func NewPlaneService(broker *Broker, driver AuthenticationDriver, readiness ReadinessChecker) (*PlaneService, error) {
	if broker == nil || driver == nil || readiness == nil {
		return nil, errors.New("broker plane dependencies are required")
	}

	return &PlaneService{
		broker:    broker,
		driver:    driver,
		readiness: readiness,
		now:       func() time.Time { return time.Now().UTC() },
		state: AuthenticationStatus{
			State: AuthenticationReauthRequired,
		},
		attempts:     make(map[string]AuthenticationStatus),
		outbox:       make(map[string]TerminalAuthenticationEvent),
		acknowledged: make(map[string]struct{}),
	}, nil
}

// RefreshReadiness は broker 内の CLI と app-server を再検査します。両方成功時だけ data-plane を開きます。
func (s *PlaneService) RefreshReadiness(ctx context.Context) {
	if s == nil || s.readiness == nil || s.readiness.CheckCLI(ctx) != nil || s.readiness.CheckAppServer(ctx) != nil {
		if s != nil {
			s.mu.Lock()
			s.ready = false
			if s.state.State == AuthenticationReady {
				s.state = AuthenticationStatus{
					State:     AuthenticationReauthRequired,
					ChangedAt: s.now(),
				}
			}
			s.mu.Unlock()
		}

		return
	}
	s.mu.Lock()
	s.ready = true
	s.state = AuthenticationStatus{
		State:     AuthenticationReady,
		ChangedAt: s.now(),
	}
	s.mu.Unlock()
	_ = s.persistAuthenticationState()
}

// ExecuteData は ready な broker だけへ、完成済みの一回分 prompt を渡します。
func (s *PlaneService) ExecuteData(ctx context.Context, prompt string) Result {
	if s == nil || strings.TrimSpace(prompt) == "" || len(prompt) > maxIPCMessageBytes {
		return Result{
			Unavailable: true,
		}
	}
	s.mu.Lock()
	ready := s.ready
	s.mu.Unlock()
	if !ready {
		return Result{
			Unavailable: true,
		}
	}

	return s.broker.Execute(ctx, prompt)
}

// Availability は既存の ready 判定を読むだけで、副作用を起こしません。
func (s *PlaneService) Availability() Availability {
	if s == nil {
		return AvailabilityUnavailable
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.ready {
		return AvailabilityAvailable
	}

	return AvailabilityUnavailable
}

// StartAuthentication は opaque attempt ID の開始だけを許可します。
func (s *PlaneService) StartAuthentication(ctx context.Context, attemptID string) (DeviceAuthorization, AuthenticationStatus, error) {
	if s == nil || !validOpaqueID(attemptID) {
		return DeviceAuthorization{}, AuthenticationStatus{}, errors.New("authentication attempt is invalid")
	}
	s.mu.Lock()
	if s.state.State == AuthenticationAuthenticating || s.state.State == AuthenticationReady {
		status := s.state
		s.mu.Unlock()
		return DeviceAuthorization{}, status, errors.New("authentication is not startable")
	}
	if existing, ok := s.attempts[attemptID]; ok {
		s.mu.Unlock()
		return DeviceAuthorization{}, existing, errors.New("authentication attempt already exists")
	}
	s.mu.Unlock()

	authorization, err := s.driver.Start(ctx, attemptID)
	if err != nil || strings.TrimSpace(authorization.VerificationURL) == "" || !authorization.ExpiresAt.After(s.now()) || authorization.PollAfter <= 0 {
		return DeviceAuthorization{}, AuthenticationStatus{
			State: AuthenticationUnavailable,
		}, errors.New("authentication is unavailable")
	}
	status := AuthenticationStatus{
		AttemptID: attemptID,
		State:     AuthenticationAuthenticating,
		ChangedAt: s.now(),
	}
	s.mu.Lock()
	s.state, s.attempts[attemptID] = status, status
	s.mu.Unlock()
	if err := s.persistAuthenticationState(); err != nil {
		s.recordTerminal(attemptID, AuthenticationInterrupted, "unavailable")
		return DeviceAuthorization{}, AuthenticationStatus{State: AuthenticationUnavailable}, errors.New("authentication state is unavailable")
	}

	return authorization, status, nil
}

// AuthenticationState は URL/code を返さず broker の安全な状態だけを返します。
func (s *PlaneService) AuthenticationState(ctx context.Context) AuthenticationStatus {
	if s == nil {
		return AuthenticationStatus{
			State: AuthenticationUnavailable,
		}
	}
	s.mu.Lock()
	status := s.state
	s.mu.Unlock()
	if status.State != AuthenticationAuthenticating {
		return status
	}

	return s.refreshAttempt(ctx, status.AttemptID)
}

// AuthenticationAttempt は URL/code を返さず指定試行の安全な状態だけを返します。
func (s *PlaneService) AuthenticationAttempt(ctx context.Context, attemptID string) (AuthenticationStatus, bool) {
	if s == nil || !validOpaqueID(attemptID) {
		return AuthenticationStatus{}, false
	}
	s.mu.Lock()
	status, ok := s.attempts[attemptID]
	s.mu.Unlock()
	if !ok {
		return AuthenticationStatus{}, false
	}
	if status.State == AuthenticationAuthenticating {
		status = s.refreshAttempt(ctx, attemptID)
	}

	return status, true
}

// CancelAuthentication は authenticating の opaque attempt だけを取り消します。
func (s *PlaneService) CancelAuthentication(ctx context.Context, attemptID string) (AuthenticationStatus, error) {
	status, ok := s.AuthenticationAttempt(ctx, attemptID)
	if !ok || status.State != AuthenticationAuthenticating {
		return AuthenticationStatus{}, errors.New("authentication attempt is not cancellable")
	}
	if err := s.driver.Cancel(ctx, attemptID); err != nil {
		return AuthenticationStatus{}, errors.New("authentication is unavailable")
	}
	s.recordTerminal(attemptID, AuthenticationCancelled, "cancelled")

	return s.AuthenticationState(ctx), nil
}

// ReconcileTerminalEvents は未ackの終端 event を返すだけで、DB へ書き込みません。
func (s *PlaneService) ReconcileTerminalEvents() []TerminalAuthenticationEvent {
	if s == nil {
		return nil
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	events := make([]TerminalAuthenticationEvent, 0, len(s.outbox))
	for key, event := range s.outbox {
		if _, acknowledged := s.acknowledged[key]; !acknowledged {
			events = append(events, event)
		}
	}

	return events
}

// AcknowledgeTerminalEvent は同一 outbox event を冪等に acknowledge します。
func (s *PlaneService) AcknowledgeTerminalEvent(attemptID, eventCode string) bool {
	if s == nil || !validOpaqueID(attemptID) || !validTerminalEventCode(eventCode) {
		return false
	}
	key := terminalEventKey(attemptID, eventCode)
	s.mu.Lock()
	if _, ok := s.outbox[key]; !ok {
		s.mu.Unlock()
		return false
	}
	s.acknowledged[key] = struct{}{}
	s.mu.Unlock()
	_ = s.persistAuthenticationState()

	return true
}

func (s *PlaneService) refreshAttempt(ctx context.Context, attemptID string) AuthenticationStatus {
	updated, err := s.driver.Status(ctx, attemptID)
	if err != nil || updated.AttemptID != attemptID || !validAttemptState(updated.State) {
		s.recordTerminal(attemptID, AuthenticationInterrupted, "unavailable")
		return s.AuthenticationState(ctx)
	}
	if updated.ChangedAt.IsZero() {
		updated.ChangedAt = s.now()
	}
	if updated.State != AuthenticationAuthenticating {
		s.recordTerminal(attemptID, updated.State, safeClassification(updated.State))
		if updated.State == AuthenticationCompleted {
			s.RefreshReadiness(ctx)
		}
		return s.AuthenticationState(ctx)
	}
	s.mu.Lock()
	s.attempts[attemptID] = updated
	s.state = updated
	s.mu.Unlock()

	return updated
}

func (s *PlaneService) recordTerminal(attemptID string, state AuthenticationState, classification string) {
	now := s.now()
	status := AuthenticationStatus{
		AttemptID: attemptID,
		State:     state,
		ChangedAt: now,
	}
	code := string(state)
	key := terminalEventKey(attemptID, code)
	s.mu.Lock()
	s.attempts[attemptID] = status
	s.state = AuthenticationStatus{
		State:     AuthenticationReauthRequired,
		ChangedAt: now,
	}
	s.ready = false
	if _, exists := s.outbox[key]; !exists {
		s.outbox[key] = TerminalAuthenticationEvent{
			AttemptID:          attemptID,
			EventCode:          code,
			SafeClassification: classification,
			OccurredAt:         now,
		}
	}
	s.mu.Unlock()
	_ = s.persistAuthenticationState()
}

func validOpaqueID(value string) bool {
	return strings.TrimSpace(value) != "" && len(value) <= 128
}

func validAttemptState(state AuthenticationState) bool {
	switch state {
	case AuthenticationAuthenticating, AuthenticationCompleted, AuthenticationExpired, AuthenticationCancelled, AuthenticationFailed, AuthenticationInterrupted:
		return true
	default:
		return false
	}
}

func validTerminalEventCode(value string) bool {
	return validAttemptState(AuthenticationState(value)) && AuthenticationState(value) != AuthenticationAuthenticating
}

func safeClassification(state AuthenticationState) string {
	switch state {
	case AuthenticationCompleted:
		return "completed"
	case AuthenticationCancelled:
		return "cancelled"
	case AuthenticationExpired:
		return "expired"
	default:
		return "unavailable"
	}
}

func terminalEventKey(attemptID, eventCode string) string {
	return attemptID + "\x00" + eventCode
}
