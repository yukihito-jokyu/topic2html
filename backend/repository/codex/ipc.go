package codex

import (
	"context"
	"crypto/tls"
	"encoding/json"
	"io"
	"net"
	"strings"
)

// ClientConfig はBackendからbrokerへのmTLS接続設定である。
type ClientConfig struct {
	Endpoint       string
	ServerIdentity string
	CertificateRef string
	PrivateKeyRef  string
	TrustCARef     string
	ReadFile       func(string) ([]byte, error)
}

// Client はServerからBrokerへのDocker内部mTLS境界である。
type Client struct {
	endpoint string
	tls      *tls.Config
	dial     func(context.Context, string, string, *tls.Config) (net.Conn, error)
}

// Endpoint は検証済みのbroker endpointを返す。
func (c *Client) Endpoint() string {
	return c.endpoint
}

// TLSConfig は検証済みの接続設定の複製を返す。
func (c *Client) TLSConfig() *tls.Config {
	if c == nil || c.tls == nil {
		return nil
	}

	return c.tls.Clone()
}

// NewClient はDocker内部TCP endpointと相互TLS素材だけを受け付ける。
func NewClient(configuration ClientConfig) (*Client, error) {
	endpoint, err := InternalTCPEndpoint(configuration.Endpoint)
	if err != nil {
		return nil, err
	}
	tlsConfig, err := LoadClientTLS(configuration.ServerIdentity, configuration.CertificateRef, configuration.PrivateKeyRef, configuration.TrustCARef, configuration.ReadFile)
	if err != nil {
		return nil, err
	}

	return &Client{
		endpoint: endpoint,
		tls:      tlsConfig,
		dial: func(ctx context.Context, network, address string, config *tls.Config) (net.Conn, error) {
			return (&tls.Dialer{NetDialer: &net.Dialer{}, Config: config}).DialContext(ctx, network, address)
		},
	}, nil
}

// Execute は完了済みpromptだけをBrokerへ送る。
func (c *Client) Execute(ctx context.Context, prompt string) Result {
	if c == nil || c.tls == nil || strings.TrimSpace(prompt) == "" || len(prompt) > maxIPCMessageBytes {
		return Result{
			Unavailable: true,
		}
	}
	response, ok := c.call(ctx, Request{
		Operation: OperationExecuteData,
		Prompt:    prompt,
	})
	if !ok {
		return Result{
			Unavailable: true,
		}
	}

	return normalize(response.Result)
}

// Availability は broker の read-only 可否だけを返します。
func (c *Client) Availability(ctx context.Context) Availability {
	response, ok := c.call(ctx, Request{
		Operation: OperationAvailability,
	})
	if !ok || response.Availability != AvailabilityAvailable {
		return AvailabilityUnavailable
	}

	return AvailabilityAvailable
}

// AuthenticationStatus は短命値を含まない安全な認証状態だけを返します。
func (c *Client) AuthenticationStatus(ctx context.Context) AuthenticationStatus {
	response, ok := c.call(ctx, Request{Operation: OperationGetAuthStatus})
	if !ok {
		return AuthenticationStatus{State: AuthenticationUnavailable}
	}
	return response.Authentication
}

// StartAuthentication は開始201のための短命値だけを一度返します。
func (c *Client) StartAuthentication(ctx context.Context, id string) (DeviceAuthorization, AuthenticationStatus, bool) {
	response, ok := c.call(ctx, Request{Operation: OperationStartAuth, AttemptID: id})
	if !ok {
		return DeviceAuthorization{}, response.Authentication, false
	}
	if response.Authorization == nil {
		return DeviceAuthorization{}, response.Authentication, true
	}
	return *response.Authorization, response.Authentication, true
}

func (c *Client) AuthenticationAttempt(ctx context.Context, id string) (AuthenticationStatus, bool) {
	response, ok := c.call(ctx, Request{Operation: OperationGetAuthAttempt, AttemptID: id})
	return response.Authentication, ok && response.Authentication.State != AuthenticationUnavailable
}

func (c *Client) CancelAuthentication(ctx context.Context, id string) (AuthenticationStatus, bool) {
	response, ok := c.call(ctx, Request{Operation: OperationCancelAuth, AttemptID: id})
	return response.Authentication, ok && response.Authentication.State != AuthenticationUnavailable
}

func (c *Client) ReconcileAuthentication(ctx context.Context) []TerminalAuthenticationEvent {
	response, ok := c.call(ctx, Request{Operation: OperationReconcileAuth})
	if !ok {
		return nil
	}
	return response.Events
}

func (c *Client) AcknowledgeAuthentication(ctx context.Context, id, event string) bool {
	response, ok := c.call(ctx, Request{Operation: OperationAcknowledgeAuth, AttemptID: id, EventCode: event})
	return ok && response.Acknowledged
}

func (c *Client) call(ctx context.Context, request Request) (Response, bool) {
	if c == nil || c.tls == nil || !request.valid() {
		return Response{}, false
	}
	connection, err := c.dial(ctx, "tcp", c.endpoint, c.tls)
	if err != nil {
		return Response{}, false
	}
	defer connection.Close()
	if err := json.NewEncoder(connection).Encode(request); err != nil {
		return Response{}, false
	}
	var response Response
	if err := json.NewDecoder(io.LimitReader(connection, maxIPCMessageBytes)).Decode(&response); err != nil {
		return Response{}, false
	}

	return response, true
}

// InternalTCPEndpoint はDocker内部networkで解決されるDNS endpointだけを受け付ける。
