// codex-egress-proxy provides the narrow device-authorization egress boundary.
package main

import (
	"bufio"
	"context"
	"errors"
	"io"
	"net"
	"net/http"
	"net/netip"
	"os"
	"time"
)

const (
	listenAddress = ":8080"
	allowedHost   = "auth.openai.com"
	allowedPort   = "443"
)

var (
	proxyListen = net.Listen
	proxyLookup = net.DefaultResolver.LookupNetIP
	proxyDial   = (&net.Dialer{Timeout: 10 * time.Second}).DialContext
)

func main() {
	listener, err := proxyListen("tcp", listenAddress)
	if err != nil {
		os.Exit(1)
	}
	defer listener.Close()
	for {
		connection, acceptErr := listener.Accept()
		if acceptErr != nil {
			return
		}
		go handleConnection(connection)
	}
}

func handleConnection(connection net.Conn) {
	defer connection.Close()
	_ = connection.SetDeadline(time.Now().Add(15 * time.Second))
	reader := bufio.NewReaderSize(connection, 16*1024)
	request, err := http.ReadRequest(reader)
	if err != nil || request.Body == nil {
		writeStatus(connection, http.StatusBadRequest)
		return
	}
	defer request.Body.Close()
	if request.Method != http.MethodConnect || !allowedAuthority(request.Host) {
		writeStatus(connection, http.StatusForbidden)
		return
	}
	upstream, err := connectAllowedHost(context.Background())
	if err != nil {
		writeStatus(connection, http.StatusBadGateway)
		return
	}
	defer upstream.Close()
	if _, err := io.WriteString(connection, "HTTP/1.1 200 Connection Established\r\n\r\n"); err != nil {
		return
	}
	_ = connection.SetDeadline(time.Time{})
	_ = upstream.SetDeadline(time.Time{})
	done := make(chan struct{})
	go func() { _, _ = io.Copy(upstream, reader); _ = upstream.Close(); close(done) }()
	_, _ = io.Copy(connection, upstream)
	<-done
}

func writeStatus(writer io.Writer, status int) {
	_, _ = io.WriteString(writer, "HTTP/1.1 "+http.StatusText(status)+"\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
}

func allowedAuthority(authority string) bool {
	host, port, err := net.SplitHostPort(authority)
	return err == nil && host == allowedHost && port == allowedPort
}

func connectAllowedHost(ctx context.Context) (net.Conn, error) {
	addresses, err := proxyLookup(ctx, "ip", allowedHost)
	if err != nil {
		return nil, errors.New("allowed host resolution failed")
	}
	for _, address := range addresses {
		if !isGlobalAddress(address) {
			continue
		}
		connection, dialErr := proxyDial(ctx, "tcp", net.JoinHostPort(address.String(), allowedPort))
		if dialErr == nil {
			return connection, nil
		}
	}
	return nil, errors.New("allowed host connection failed")
}

func isGlobalAddress(address netip.Addr) bool {
	address = address.Unmap()
	if !address.IsValid() || !address.IsGlobalUnicast() || address.IsLoopback() || address.IsLinkLocalUnicast() || address.IsPrivate() || address.IsMulticast() || address.IsUnspecified() {
		return false
	}
	if address.Is4() {
		return !inPrefix(address, "0.0.0.0/8") && !inPrefix(address, "100.64.0.0/10") && !inPrefix(address, "192.0.0.0/24") && !inPrefix(address, "192.0.2.0/24") && !inPrefix(address, "198.18.0.0/15") && !inPrefix(address, "198.51.100.0/24") && !inPrefix(address, "203.0.113.0/24") && !inPrefix(address, "240.0.0.0/4")
	}
	return !inPrefix(address, "2001:db8::/32")
}

func inPrefix(address netip.Addr, value string) bool {
	prefix, err := netip.ParsePrefix(value)
	return err == nil && prefix.Contains(address)
}
