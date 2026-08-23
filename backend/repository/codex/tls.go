package codex

import (
	"crypto/tls"
	"crypto/x509"
	"errors"
	"strings"
	"time"
)

const (
	BackendClientIdentity = "topic2html-backend"
	BrokerServerIdentity  = "topic2html-broker"
)

// LoadClientTLS はBackend用の用途分離されたmTLS設定を作る。
func LoadClientTLS(serverIdentity, certificateRef, privateKeyRef, trustCARef string, readFile func(string) ([]byte, error)) (*tls.Config, error) {
	if strings.TrimSpace(serverIdentity) != BrokerServerIdentity {
		return nil, errors.New("broker server identity is invalid")
	}
	certificate, err := loadIdentity(certificateRef, privateKeyRef, BackendClientIdentity)
	if err != nil {
		return nil, err
	}
	roots, err := loadTrustCA(trustCARef, readFile)
	if err != nil {
		return nil, err
	}

	return &tls.Config{
		MinVersion:   tls.VersionTLS13,
		Certificates: []tls.Certificate{certificate},
		RootCAs:      roots,
		ServerName:   BrokerServerIdentity,
	}, nil
}

// LoadServerTLS はbroker用の用途分離されたmTLS設定を作る。
func LoadServerTLS(certificateRef, privateKeyRef, trustCARef string, readFile func(string) ([]byte, error)) (*tls.Config, error) {
	certificate, err := loadIdentity(certificateRef, privateKeyRef, BrokerServerIdentity)
	if err != nil {
		return nil, err
	}
	clients, err := loadTrustCA(trustCARef, readFile)
	if err != nil {
		return nil, err
	}

	return &tls.Config{
		MinVersion:   tls.VersionTLS13,
		Certificates: []tls.Certificate{certificate},
		ClientAuth:   tls.RequireAndVerifyClientCert,
		ClientCAs:    clients,
		VerifyConnection: func(state tls.ConnectionState) error {
			if len(state.PeerCertificates) == 0 {
				return errors.New("client certificate is required")
			}

			return state.PeerCertificates[0].VerifyHostname(BackendClientIdentity)
		},
	}, nil
}

func loadIdentity(certificateRef, privateKeyRef, identity string) (tls.Certificate, error) {
	if strings.TrimSpace(certificateRef) == "" || strings.TrimSpace(privateKeyRef) == "" {
		return tls.Certificate{}, errors.New("certificate references are required")
	}
	certificate, err := tls.LoadX509KeyPair(certificateRef, privateKeyRef)
	if err != nil || len(certificate.Certificate) == 0 {
		return tls.Certificate{}, errors.New("certificate material is invalid")
	}
	leaf, err := x509.ParseCertificate(certificate.Certificate[0])
	if err != nil || time.Now().Before(leaf.NotBefore) || !time.Now().Before(leaf.NotAfter) || leaf.VerifyHostname(identity) != nil {
		return tls.Certificate{}, errors.New("certificate identity is invalid")
	}
	certificate.Leaf = leaf

	return certificate, nil
}

func loadTrustCA(reference string, readFile func(string) ([]byte, error)) (*x509.CertPool, error) {
	if strings.TrimSpace(reference) == "" || readFile == nil {
		return nil, errors.New("trust CA reference is required")
	}
	pem, err := readFile(reference)
	if err != nil {
		return nil, errors.New("trust CA material is unavailable")
	}
	pool := x509.NewCertPool()
	if !pool.AppendCertsFromPEM(pem) {
		return nil, errors.New("trust CA material is invalid")
	}

	return pool, nil
}
