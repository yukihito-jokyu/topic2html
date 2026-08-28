package auth

import (
	"context"
	"errors"

	"github.com/yukihito-jokyu/topic2html/backend/domain/auth"
)

// IdentityVerifierはID検証のportです。
type IdentityVerifier interface {
	Verify(context.Context, string) (auth.VerifiedIdentity, error)
}

// AuthorizationRequestはGoogle認可要求の公開可能な値です。
type AuthorizationRequest struct {
	State         string
	Nonce         string
	CodeChallenge string
}

// OAuthProviderはGoogle固有の通信とOIDC検証を隠すportです。
type OAuthProvider interface {
	AuthorizationURL(context.Context, AuthorizationRequest) (string, error)
	ExchangeAndVerify(context.Context, string, string, auth.Hash) (auth.VerifiedIdentity, error)
}

// Securityは乱数生成と保護値操作のportです。
type Security interface {
	RandomBytes(int) ([]byte, error)
	Hash([]byte) auth.Hash
	Seal([]byte) (auth.Ciphertext, error)
	Open(auth.Ciphertext) ([]byte, error)
}

// Clockは時刻取得のportです。
type Clock interface {
	Now() auth.Time
}

// EventLoggerは秘密値を出力しないアプリケーションイベント記録のportです。
type EventLogger interface {
	Info(context.Context, string)
	Error(context.Context, string, error)
}

// StartInputはOAuth開始に必要なHTTP入力です。
type StartInput struct {
	Origins           []string
	ReturnPaths       []string
	PreviousReference string
}

// StartOutputは認可開始後にhandlerがcookieとredirectへ変換する結果です。
type StartOutput struct {
	TransactionReference string
	AuthorizationURL     string
}

// CallbackInputはGoogle callbackに必要なHTTP入力です。
type CallbackInput struct {
	TransactionReference string
	Code                 string
	State                string
	ProviderError        string
}

// CallbackOutputは認証成功後にhandlerがcookieとredirectへ変換する結果です。
type CallbackOutput struct {
	SessionReference string
	ReturnPath       string
}

// OAuthServiceは認証操作のapplication portです。
type OAuthService interface {
	Start(context.Context, StartInput) (StartOutput, error)
	Callback(context.Context, CallbackInput) (CallbackOutput, error)
}

// SessionBootstrapOutputは管理画面初期化の安全な出力です。
type SessionBootstrapOutput struct {
	Authenticated bool
	CSRFToken     string
}

// GuardDecisionは管理操作ガードの安全な判定結果です。
type GuardDecision uint8

const (
	GuardAllowed GuardDecision = iota + 1
	GuardUnauthenticated
	GuardForbidden
)

// AdminStateChangeResultKindは認可済み状態変更の業務結果分類です。
type AdminStateChangeResultKind uint8

const (
	BusinessSuccess AdminStateChangeResultKind = iota + 1
	BusinessRejection
	BusinessUnavailable
)

// AdminStateChangeResultは後続Featureが返す安全な業務結果です。
// StatusとCodeはHTTP adapterへ渡すためのallowlist済み公開値だけを持ちます。
type AdminStateChangeResult struct {
	Kind   AdminStateChangeResultKind
	Status int
	Code   string
}

// Validateは業務結果が共通guardのallowlistに含まれるか検査します。
func (result AdminStateChangeResult) Validate() error {
	switch result.Kind {
	case BusinessSuccess:
		if result.Status == 0 && result.Code == "" {
			return nil
		}
	case BusinessRejection:
		if (result.Status == statusBadRequest || result.Status == statusNotFound || result.Status == statusConflict) && businessRejectionCodes[result.Code] {
			return nil
		}
	case BusinessUnavailable:
		if result.Status == statusServiceUnavailable && businessUnavailableCodes[result.Code] {
			return nil
		}
	}

	return errors.New("invalid admin state change result")
}

const (
	statusBadRequest         = 400
	statusNotFound           = 404
	statusConflict           = 409
	statusServiceUnavailable = 503
)

var businessRejectionCodes = map[string]bool{
	"invalid_request":              true,
	"idempotency_key_reused":       true,
	"generation_already_running":   true,
	"generation_recovery_required": true,
	"not_found":                    true,
}

var businessUnavailableCodes = map[string]bool{
	"generation_unavailable": true,
}

// AdminStateChangePersistenceは一つの認可transactionに束縛された永続化portです。
// PostgreSQL transactionやdriver型をusecase/後続Featureへ漏らしません。
type AdminStateChangePersistence interface {
	Exec(context.Context, string, ...any) (int64, error)
}

// SessionInputはsession cookieとHTTP保護入力です。
type SessionInput struct {
	SessionReference string
	Origins          []string
	CSRFToken        string
}

// AdminSessionServiceはsession初期化、logout、後続管理操作の共通ガードです。
type AdminSessionService interface {
	Bootstrap(context.Context, string) (SessionBootstrapOutput, error)
	AuthorizeRead(context.Context, string) (GuardDecision, error)
	Logout(context.Context, SessionInput) (GuardDecision, error)
	RunAuthorizedAdminStateChange(context.Context, SessionInput, AdminStateChangeOperation) (GuardDecision, AdminStateChangeResult, error)
}

// ProtectedRecordStoreは保護記録の永続化境界です。
type ProtectedRecordStore interface {
	ReplaceOAuthTransaction(context.Context, auth.Hash, auth.OAuthTransaction) error
	ConsumeOAuthTransaction(context.Context, auth.Hash, auth.Hash, auth.Time) (auth.OAuthTransaction, bool, error)
	CreateAdminSession(context.Context, auth.AdminSession) error
	FindAdminSession(context.Context, auth.Hash) (auth.AdminSession, bool, error)
	RevokeAdminSession(context.Context, auth.Hash, auth.Time) (bool, error)
	RunAuthorizedAdminStateChange(context.Context, auth.Hash, string, auth.Hash, auth.Time, AdminStateChangeOperation) (AdminStateChangeResult, error)
	DeleteExpiredProtectedRecords(context.Context, auth.Time) error
}

// AdminStateChangeOperationは同一transaction上で行う後続の永続化更新です。
type AdminStateChangeOperation func(context.Context, AdminStateChangePersistence) (AdminStateChangeResult, error)
