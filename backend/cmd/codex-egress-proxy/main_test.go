package main

import (
	"context"
	"net"
	"net/netip"
	"testing"
)

func TestAllowedAuthority(t *testing.T) {
	for _, testCase := range []struct {
		name      string
		authority string
		want      bool
	}{
		{name: "allowed", authority: "auth.openai.com:443", want: true},
		{name: "suffix", authority: "other.auth.openai.com:443", want: false},
		{name: "other host", authority: "example.com:443", want: false},
		{name: "other port", authority: "auth.openai.com:8443", want: false},
		{name: "IP literal", authority: "198.51.100.1:443", want: false},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			if got := allowedAuthority(testCase.authority); got != testCase.want {
				t.Fatalf("allowedAuthority() = %t, want %t", got, testCase.want)
			}
		})
	}
}

func TestIsGlobalAddress(t *testing.T) {
	for _, testCase := range []struct {
		value string
		want  bool
	}{
		{value: "104.18.12.123", want: true},
		{value: "2001:4860:4860::8888", want: true},
		{value: "127.0.0.1", want: false},
		{value: "10.0.0.1", want: false},
		{value: "172.17.0.2", want: false},
		{value: "169.254.1.1", want: false},
		{value: "100.64.0.1", want: false},
		{value: "192.0.2.1", want: false},
		{value: "2001:db8::1", want: false},
	} {
		address := netip.MustParseAddr(testCase.value)
		if got := isGlobalAddress(address); got != testCase.want {
			t.Errorf("isGlobalAddress(%s) = %t, want %t", address, got, testCase.want)
		}
	}
}

func TestConnectAllowedHostRejectsNonGlobalDNS(t *testing.T) {
	originalLookup, originalDial := proxyLookup, proxyDial
	t.Cleanup(func() { proxyLookup, proxyDial = originalLookup, originalDial })
	proxyLookup = func(context.Context, string, string) ([]netip.Addr, error) {
		return []netip.Addr{netip.MustParseAddr("172.17.0.2")}, nil
	}
	proxyDial = func(context.Context, string, string) (net.Conn, error) {
		t.Fatal("dial must not run for a non-global address")
		return nil, nil
	}
	if _, err := connectAllowedHost(context.Background()); err == nil {
		t.Fatal("connectAllowedHost() succeeded for a non-global DNS result")
	}
}
