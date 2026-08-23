package codex

import (
	"context"
	"strings"
)

// Operation は mTLS channel 上で許可される plane 固有 operation です。
type Operation string

const (
	OperationExecuteData     Operation = "data.execute"
	OperationAvailability    Operation = "availability.get"
	OperationStartAuth       Operation = "control.start"
	OperationGetAuthStatus   Operation = "control.get_status"
	OperationGetAuthAttempt  Operation = "control.get_attempt"
	OperationCancelAuth      Operation = "control.cancel"
	OperationReconcileAuth   Operation = "control.reconcile"
	OperationAcknowledgeAuth Operation = "control.acknowledge"
)

// Request は allowlist 済み plane operation のみを表す内部 wire request です。
type Request struct {
	Operation Operation `json:"operation"`
	Prompt    string    `json:"prompt,omitempty"`
	AttemptID string    `json:"attempt_id,omitempty"`
	EventCode string    `json:"event_code,omitempty"`
}

// Response は operation ごとの安全な出力だけを表す内部 wire response です。
type Response struct {
	Result         Result                        `json:"result,omitempty"`
	Availability   Availability                  `json:"availability,omitempty"`
	Authentication AuthenticationStatus          `json:"authentication,omitempty"`
	Authorization  *DeviceAuthorization          `json:"authorization,omitempty"`
	Events         []TerminalAuthenticationEvent `json:"events,omitempty"`
	Acknowledged   bool                          `json:"acknowledged,omitempty"`
}

func (r Request) valid() bool {
	switch r.Operation {
	case OperationExecuteData:
		return strings.TrimSpace(r.Prompt) != "" && len(r.Prompt) <= maxIPCMessageBytes && r.AttemptID == "" && r.EventCode == ""
	case OperationAvailability, OperationReconcileAuth:
		return r.Prompt == "" && r.AttemptID == "" && r.EventCode == ""
	case OperationStartAuth, OperationGetAuthAttempt, OperationCancelAuth:
		return r.Prompt == "" && validOpaqueID(r.AttemptID) && r.EventCode == ""
	case OperationGetAuthStatus:
		return r.Prompt == "" && r.AttemptID == "" && r.EventCode == ""
	case OperationAcknowledgeAuth:
		return r.Prompt == "" && validOpaqueID(r.AttemptID) && validTerminalEventCode(r.EventCode)
	default:
		return false
	}
}

// Handle は operation allowlist により各 plane を分離します。
func (s *PlaneService) Handle(ctx context.Context, request Request) Response {
	if s == nil || !request.valid() {
		return Response{
			Result: Result{
				Unavailable: true,
			},
		}
	}

	return s.handleValid(ctx, request)
}

// handleValid は検証済み request を operation ごとにdispatchする。
func (s *PlaneService) handleValid(ctx context.Context, request Request) Response {
	switch request.Operation {
	case OperationExecuteData:
		return Response{
			Result: s.ExecuteData(ctx, request.Prompt),
		}
	case OperationAvailability:
		return Response{
			Availability: s.Availability(),
		}
	case OperationStartAuth:
		authorization, status, err := s.StartAuthentication(ctx, request.AttemptID)
		if err != nil {
			return Response{
				// 開始不能の分類は HTTP 境界で 409/503 に写像するため保持する。
				Authentication: status,
			}
		}
		return Response{
			Authentication: status,
			Authorization:  &authorization,
		}
	case OperationGetAuthStatus:
		return Response{
			Authentication: s.AuthenticationState(ctx),
		}
	case OperationGetAuthAttempt:
		status, found := s.AuthenticationAttempt(ctx, request.AttemptID)
		if !found {
			return Response{
				Authentication: AuthenticationStatus{
					State: AuthenticationUnavailable,
				},
			}
		}
		return Response{
			Authentication: status,
		}
	case OperationCancelAuth:
		status, err := s.CancelAuthentication(ctx, request.AttemptID)
		if err != nil {
			return Response{
				Authentication: AuthenticationStatus{
					State: AuthenticationUnavailable,
				},
			}
		}
		return Response{
			Authentication: status,
		}
	case OperationReconcileAuth:
		return Response{
			Events: s.ReconcileTerminalEvents(),
		}
	case OperationAcknowledgeAuth:
		return Response{
			Acknowledged: s.AcknowledgeTerminalEvent(request.AttemptID, request.EventCode),
		}
	default:
		return Response{
			Result: Result{
				Unavailable: true,
			},
		}
	}
}
