package main

import (
	"errors"
	"net"
	"net/mail"
	"net/url"
	"os"
	"strings"

	"github.com/yukihito-jokyu/topic2html/backend/repository/codex"
	"github.com/yukihito-jokyu/topic2html/backend/repository/google"
)

const callbackPath = "/auth/google/callback"

// LookupEnvは環境変数の取得関数です。
type LookupEnv func(string) (string, bool)

// ConfigはServer限定の設定です。
type Config struct {
	HTTPAddress             string
	StaticAssetDirectory    string
	TLSCertificateRef       string
	TLSPrivateKeyRef        string
	TrustedAppOrigin        string
	OAuthCallbackURI        string
	GoogleClientID          string
	GoogleSecret            string
	GoogleDiscoveryEndpoint string
	AllowedEmail            string
	DatabaseURL             string
	ProtectionKey           string
	CodexBrokerEndpoint     string
	BrokerServerIdentity    string
	BackendCertificateRef   string
	BackendPrivateKeyRef    string
	BrokerTrustCARef        string
}

type configurationError struct {
	key string
}

func (e *configurationError) Error() string {
	return "configuration is invalid: " + e.key
}

func invalidConfiguration(key string) error {
	return &configurationError{key: key}
}

func configurationKey(err error) string {
	var configurationErr *configurationError
	if errors.As(err, &configurationErr) {
		return configurationErr.key
	}

	return "TOPIC2HTML_CONFIGURATION"
}

// loadConfigは設定を検証します。
func loadConfig(lookup LookupEnv) (Config, error) {
	if lookup == nil {
		return Config{}, invalidConfiguration("TOPIC2HTML_CONFIGURATION")
	}
	origin, err := required(lookup, "TOPIC2HTML_TRUSTED_APP_ORIGIN")
	if err != nil {
		return Config{}, err
	}
	httpAddress, err := serverAddress(lookup)
	if err != nil {
		return Config{}, invalidConfiguration("TOPIC2HTML_HTTP_ADDRESS")
	}
	staticAssetDirectory, tlsCertificateRef, tlsPrivateKeyRef, err := trustedAppRuntime(lookup)
	if err != nil {
		return Config{}, invalidConfiguration("TOPIC2HTML_TRUSTED_APP_RUNTIME")
	}
	parsedOrigin, err := trustedOrigin(origin)
	if err != nil {
		return Config{}, invalidConfiguration("TOPIC2HTML_TRUSTED_APP_ORIGIN")
	}
	clientID, err := required(lookup, "TOPIC2HTML_GOOGLE_CLIENT_ID")
	if err != nil {
		return Config{}, err
	}
	clientSecret, err := required(lookup, "TOPIC2HTML_GOOGLE_CLIENT_SECRET")
	if err != nil {
		return Config{}, err
	}
	allowedEmail, err := required(lookup, "TOPIC2HTML_ALLOWED_EMAIL")
	if err != nil {
		return Config{}, err
	}
	if err := exactEmail(allowedEmail); err != nil {
		return Config{}, invalidConfiguration("TOPIC2HTML_ALLOWED_EMAIL")
	}
	databaseURL, err := required(lookup, "TOPIC2HTML_DATABASE_URL")
	if err != nil {
		return Config{}, err
	}
	if err := postgresURL(databaseURL); err != nil {
		return Config{}, invalidConfiguration("TOPIC2HTML_DATABASE_URL")
	}
	protectionKey, err := required(lookup, "TOPIC2HTML_PROTECTION_KEY")
	if err != nil {
		return Config{}, err
	}
	brokerEndpoint, err := required(lookup, "TOPIC2HTML_CODEX_EXECUTION_BROKER_ENDPOINT")
	if err != nil {
		return Config{}, err
	}
	brokerIdentity, err := required(lookup, "BROKER_SERVER_IDENTITY")
	if err != nil {
		return Config{}, err
	}
	backendCertificateRef, err := required(lookup, "BACKEND_CLIENT_CERTIFICATE_REF")
	if err != nil {
		return Config{}, err
	}
	backendPrivateKeyRef, err := required(lookup, "BACKEND_CLIENT_PRIVATE_KEY_REF")
	if err != nil {
		return Config{}, err
	}
	brokerTrustCARef, err := required(lookup, "BROKER_SERVER_TRUST_CA_REF")
	if err != nil {
		return Config{}, err
	}
	if _, err := codex.InternalTCPEndpoint(brokerEndpoint); err != nil {
		return Config{}, invalidConfiguration("TOPIC2HTML_CODEX_EXECUTION_BROKER_ENDPOINT")
	}
	if brokerIdentity != codex.BrokerServerIdentity {
		return Config{}, invalidConfiguration("BROKER_SERVER_IDENTITY")
	}
	discoveryEndpoint, err := optionalLoopbackHTTPEndpoint(lookup, "TOPIC2HTML_GOOGLE_DISCOVERY_ENDPOINT", google.DefaultDiscoveryEndpoint)
	if err != nil {
		return Config{}, invalidConfiguration("TOPIC2HTML_GOOGLE_DISCOVERY_ENDPOINT")
	}
	callback := *parsedOrigin
	callback.Path = callbackPath
	callback.RawPath = ""

	return Config{
		HTTPAddress:             httpAddress,
		StaticAssetDirectory:    staticAssetDirectory,
		TLSCertificateRef:       tlsCertificateRef,
		TLSPrivateKeyRef:        tlsPrivateKeyRef,
		TrustedAppOrigin:        parsedOrigin.String(),
		OAuthCallbackURI:        callback.String(),
		GoogleClientID:          clientID,
		GoogleSecret:            clientSecret,
		GoogleDiscoveryEndpoint: discoveryEndpoint,
		AllowedEmail:            allowedEmail,
		DatabaseURL:             databaseURL,
		ProtectionKey:           protectionKey,
		CodexBrokerEndpoint:     brokerEndpoint,
		BrokerServerIdentity:    brokerIdentity,
		BackendCertificateRef:   backendCertificateRef,
		BackendPrivateKeyRef:    backendPrivateKeyRef,
		BrokerTrustCARef:        brokerTrustCARef,
	}, nil
}

func trustedAppRuntime(lookup LookupEnv) (string, string, string, error) {
	assetDirectory, assetConfigured := lookup("TOPIC2HTML_STATIC_ASSET_DIRECTORY")
	certificateRef, certificateConfigured := lookup("TOPIC2HTML_TLS_CERTIFICATE_REF")
	privateKeyRef, privateKeyConfigured := lookup("TOPIC2HTML_TLS_PRIVATE_KEY_REF")
	configured := assetConfigured || certificateConfigured || privateKeyConfigured
	if !configured {
		return "", "", "", nil
	}
	if strings.TrimSpace(assetDirectory) == "" || strings.TrimSpace(certificateRef) == "" || strings.TrimSpace(privateKeyRef) == "" {
		return "", "", "", errors.New("trusted app runtime is incomplete")
	}

	return assetDirectory, certificateRef, privateKeyRef, nil
}

// serverAddress は配備が明示したBackend待受け先だけを受理します。
func serverAddress(lookup LookupEnv) (string, error) {
	value, present := lookup("TOPIC2HTML_HTTP_ADDRESS")
	if !present || strings.TrimSpace(value) == "" {
		return "127.0.0.1:8080", nil
	}
	if value != "127.0.0.1:8080" && value != "0.0.0.0:8080" && value != "127.0.0.1:8443" && value != "0.0.0.0:8443" {
		return "", errors.New("HTTP address is invalid")
	}

	return value, nil
}

func (c Config) brokerClientConfig() codex.ClientConfig {
	return codex.ClientConfig{
		Endpoint:       c.CodexBrokerEndpoint,
		ServerIdentity: c.BrokerServerIdentity,
		CertificateRef: c.BackendCertificateRef,
		PrivateKeyRef:  c.BackendPrivateKeyRef,
		TrustCARef:     c.BrokerTrustCARef,
		ReadFile:       os.ReadFile,
	}
}

func optionalLoopbackHTTPEndpoint(lookup LookupEnv, name, defaultValue string) (string, error) {
	value, present := lookup(name)
	if !present || strings.TrimSpace(value) == "" {
		return defaultValue, nil
	}
	endpoint, err := url.Parse(value)
	if err != nil || !endpoint.IsAbs() || endpoint.Host == "" || endpoint.User != nil || endpoint.RawQuery != "" || endpoint.Fragment != "" {
		return "", errors.New("google discovery endpoint must be an absolute URL")
	}
	if endpoint.Scheme == "https" || (endpoint.Scheme == "http" && isLoopbackHost(endpoint.Hostname())) {
		return endpoint.String(), nil
	}

	return "", errors.New("google discovery endpoint must use HTTPS outside loopback E2E")
}

func required(lookup LookupEnv, name string) (string, error) {
	value, ok := lookup(name)
	if !ok || strings.TrimSpace(value) == "" {
		return "", invalidConfiguration(name)
	}

	return value, nil
}

func trustedOrigin(value string) (*url.URL, error) {
	u, err := url.Parse(value)
	if err != nil || !u.IsAbs() || u.Host == "" || u.User != nil || u.Path != "" || u.RawQuery != "" || u.Fragment != "" {
		return nil, errors.New("trusted app origin must be an absolute origin")
	}
	if u.Scheme == "https" || (u.Scheme == "http" && isLoopbackHost(u.Hostname())) {
		return u, nil
	}

	return nil, errors.New("trusted app origin must use HTTPS outside loopback development")
}

func isLoopbackHost(host string) bool {
	if strings.EqualFold(host, "localhost") {
		return true
	}
	ip := net.ParseIP(host)

	return ip != nil && ip.IsLoopback()
}

func exactEmail(value string) error {
	address, err := mail.ParseAddress(value)
	if err != nil || address.Address != value {
		return errors.New("allowed email must be one exact email address")
	}

	return nil
}

func postgresURL(value string) error {
	u, err := url.Parse(value)
	if err != nil || (u.Scheme != "postgres" && u.Scheme != "postgresql") || u.Host == "" || u.User == nil {
		return errors.New("database URL must be a PostgreSQL connection URL")
	}

	return nil
}
