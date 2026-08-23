package codex

import (
	"encoding/json"
	"errors"
)

var ErrAuthenticationStateNotFound = errors.New("authentication state not found")

// AuthenticationStateStore はbroker専用volumeへの安全な状態記録境界です。
type AuthenticationStateStore interface {
	Load() ([]byte, error)
	Save([]byte) error
}

// RestoreAuthenticationState は broker 専用 volume 内の安全な試行/outboxだけを復元します。
// 認証途中のCLI processは復元できないため interrupted として終端化します。
func (s *PlaneService) RestoreAuthenticationState(store AuthenticationStateStore) error {
	if s == nil || store == nil {
		return errors.New("authentication state destination is required")
	}
	contents, err := store.Load()
	if errors.Is(err, ErrAuthenticationStateNotFound) {
		s.mu.Lock()
		s.stateStore = store
		s.mu.Unlock()
		return nil
	}
	if err != nil {
		return err
	}
	var saved persistedAuthenticationState
	if err := json.Unmarshal(contents, &saved); err != nil {
		return err
	}
	s.mu.Lock()
	s.stateStore = store
	s.state = saved.State
	s.attempts = saved.Attempts
	s.outbox = saved.Outbox
	s.acknowledged = saved.Acknowledged
	if s.attempts == nil {
		s.attempts = make(map[string]AuthenticationStatus)
	}
	if s.outbox == nil {
		s.outbox = make(map[string]TerminalAuthenticationEvent)
	}
	if s.acknowledged == nil {
		s.acknowledged = make(map[string]struct{})
	}
	interrupted := make([]string, 0)
	for id, status := range s.attempts {
		if status.State == AuthenticationAuthenticating {
			interrupted = append(interrupted, id)
		}
	}
	s.mu.Unlock()
	for _, id := range interrupted {
		s.recordTerminal(id, AuthenticationInterrupted, "unavailable")
	}
	return s.persistAuthenticationState()
}

type persistedAuthenticationState struct {
	State        AuthenticationStatus                   `json:"state"`
	Attempts     map[string]AuthenticationStatus        `json:"attempts"`
	Outbox       map[string]TerminalAuthenticationEvent `json:"outbox"`
	Acknowledged map[string]struct{}                    `json:"acknowledged"`
}

func (s *PlaneService) persistAuthenticationState() error {
	if s == nil {
		return errors.New("authentication service is required")
	}
	s.mu.Lock()
	store := s.stateStore
	if store == nil {
		s.mu.Unlock()
		return nil
	}
	saved := persistedAuthenticationState{State: s.state, Attempts: s.attempts, Outbox: s.outbox, Acknowledged: s.acknowledged}
	s.mu.Unlock()
	// この構造体はJSON化できない値を含まない。
	contents, _ := json.Marshal(saved)
	return store.Save(contents)
}
