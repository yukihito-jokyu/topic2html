package main

import (
	"bufio"
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"syscall"
	"time"
)

const (
	proxyKey       = "sk-proxy-probe-master"
	providerKey    = "provider-probe-secret"
	promptMarker   = "TOPIC2HTML_PROMPT_MARKER"
	htmlMarker     = "TOPIC2HTML_HTML_MARKER"
	providerMarker = "PROVIDER_PRIVATE_ERROR_MARKER"
)

type observation struct {
	StartedAt                     string `json:"started_at"`
	EndedAt                       string `json:"ended_at"`
	LiteLLMVersion                string `json:"litellm_version"`
	PythonVersion                 string `json:"python_version"`
	ProxyReady                    bool   `json:"proxy_ready"`
	WrongClientKeyStatus          int    `json:"wrong_client_key_status"`
	WrongClientKeyReachedUpstream bool   `json:"wrong_client_key_reached_upstream"`
	ProviderAuthCorrect           bool   `json:"provider_auth_correct"`
	ProviderRequestPath           string `json:"provider_request_path"`
	ProviderModel                 string `json:"provider_model"`
	NonStreamStatus               int    `json:"non_stream_status"`
	NonStreamContentMatched       bool   `json:"non_stream_content_matched"`
	StreamStatus                  int    `json:"stream_status"`
	StreamContentMatched          bool   `json:"stream_content_matched"`
	CancelStatus                  int    `json:"cancel_status"`
	UpstreamCancelObserved        bool   `json:"upstream_cancel_observed"`
	RateLimitStatus               int    `json:"rate_limit_status"`
	ProviderMarkerInProxyError    bool   `json:"provider_marker_in_proxy_error"`
	NonStreamUpstreamRequests     int    `json:"non_stream_upstream_requests"`
	StreamUpstreamRequests        int    `json:"stream_upstream_requests"`
	CancelUpstreamRequests        int    `json:"cancel_upstream_requests"`
	RateLimitUpstreamRequests     int    `json:"rate_limit_upstream_requests"`
	RequestCount                  int    `json:"provider_request_count"`
	LastRequestBodySHA256         string `json:"last_request_body_sha256"`
	ProxyStdoutSHA256             string `json:"proxy_stdout_sha256"`
	ProxyStderrSHA256             string `json:"proxy_stderr_sha256"`
	SecretInProxyLogs             bool   `json:"secret_in_proxy_logs"`
	PromptOrHTMLInProxyLogs       bool   `json:"prompt_or_html_in_proxy_logs"`
	ExitCode                      int    `json:"exit_code"`
	TimedOut                      bool   `json:"timed_out"`
	Diagnostic                    string `json:"diagnostic,omitempty"`
}

func sanitizedDiagnostic(parts ...[]byte) string {
	joined := string(bytes.Join(parts, []byte("\n")))
	for _, sensitive := range []string{proxyKey, providerKey, promptMarker, htmlMarker} {
		joined = strings.ReplaceAll(joined, sensitive, "[REDACTED]")
	}
	if len(joined) > 6000 {
		joined = joined[len(joined)-6000:]
	}
	return joined
}

type upstreamState struct {
	mu                   sync.Mutex
	requestCount         int
	authCorrect          bool
	requestPath          string
	model                string
	lastRequestBody      []byte
	wrongKeyBaseline     int
	upstreamCancelSeen   bool
	cancelRequestStarted chan struct{}
	cancelObserved       chan struct{}
}

func digest(value []byte) string {
	sum := sha256.Sum256(value)
	return "sha256:" + hex.EncodeToString(sum[:])
}

func freePort() int {
	listener, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		panic(err)
	}
	defer listener.Close()
	return listener.Addr().(*net.TCPAddr).Port
}

func writeSSE(w http.ResponseWriter, value any) {
	data, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	fmt.Fprintf(w, "data: %s\n\n", data)
	if flusher, ok := w.(http.Flusher); ok {
		flusher.Flush()
	}
}

func fakeUpstream(state *upstreamState) *httptest.Server {
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		body, err := io.ReadAll(r.Body)
		if err != nil {
			http.Error(w, "read error", http.StatusInternalServerError)
			return
		}
		var request map[string]any
		_ = json.Unmarshal(body, &request)
		model, _ := request["model"].(string)
		stream, _ := request["stream"].(bool)
		bodyText := string(body)

		state.mu.Lock()
		state.requestCount++
		state.authCorrect = r.Header.Get("Authorization") == "Bearer "+providerKey
		state.requestPath = r.URL.Path
		state.model = model
		state.lastRequestBody = append([]byte(nil), body...)
		state.mu.Unlock()

		if strings.Contains(bodyText, "ERROR429") {
			w.Header().Set("Content-Type", "application/json")
			w.WriteHeader(http.StatusTooManyRequests)
			_, _ = io.WriteString(w, `{"error":{"message":"`+providerMarker+`","type":"rate_limit_error"}}`)
			return
		}

		if strings.Contains(bodyText, "CANCEL") {
			w.Header().Set("Content-Type", "text/event-stream")
			writeSSE(w, map[string]any{
				"id":      "chatcmpl-cancel",
				"object":  "chat.completion.chunk",
				"created": 1787724000,
				"model":   "glm-5",
				"choices": []any{
					map[string]any{
						"index": 0,
						"delta": map[string]any{
							"role":    "assistant",
							"content": "<!doctype html>",
						},
						"finish_reason": nil,
					},
				},
			})
			select {
			case state.cancelRequestStarted <- struct{}{}:
			default:
			}
			select {
			case <-r.Context().Done():
				state.mu.Lock()
				state.upstreamCancelSeen = true
				state.mu.Unlock()
				select {
				case state.cancelObserved <- struct{}{}:
				default:
				}
			case <-time.After(8 * time.Second):
			}
			return
		}

		html := "<!doctype html><html><head><title>Probe</title></head><body>" + htmlMarker + "</body></html>"
		if stream {
			w.Header().Set("Content-Type", "text/event-stream")
			for index, content := range []string{"<!doctype html><html><head><title>Probe</title></head><body>", htmlMarker + "</body></html>"} {
				writeSSE(w, map[string]any{
					"id":      "chatcmpl-stream",
					"object":  "chat.completion.chunk",
					"created": 1787724000,
					"model":   "glm-5",
					"choices": []any{
						map[string]any{
							"index": 0,
							"delta": map[string]any{
								"role":    map[bool]string{true: "assistant", false: ""}[index == 0],
								"content": content,
							},
							"finish_reason": nil,
						},
					},
				})
			}
			writeSSE(w, map[string]any{
				"id":      "chatcmpl-stream",
				"object":  "chat.completion.chunk",
				"created": 1787724000,
				"model":   "glm-5",
				"choices": []any{
					map[string]any{
						"index":         0,
						"delta":         map[string]any{},
						"finish_reason": "stop",
					},
				},
				"usage": map[string]any{
					"prompt_tokens":     10,
					"completion_tokens": 10,
					"total_tokens":      20,
				},
			})
			_, _ = io.WriteString(w, "data: [DONE]\n\n")
			return
		}

		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{
			"id":      "chatcmpl-complete",
			"object":  "chat.completion",
			"created": 1787724000,
			"model":   "glm-5",
			"choices": []any{
				map[string]any{
					"index": 0,
					"message": map[string]any{
						"role":              "assistant",
						"content":           html,
						"reasoning_content": "probe reasoning",
					},
					"finish_reason": "stop",
				},
			},
			"usage": map[string]any{
				"prompt_tokens":     10,
				"completion_tokens": 10,
				"total_tokens":      20,
			},
		})
	}))
}

func requestBody(prompt string, stream bool) []byte {
	body, err := json.Marshal(map[string]any{
		"model": "topic2html-glm",
		"messages": []any{
			map[string]any{
				"role":    "user",
				"content": promptMarker + ":" + prompt,
			},
		},
		"stream":     stream,
		"max_tokens": 4096,
	})
	if err != nil {
		panic(err)
	}
	return body
}

func doRequest(ctx context.Context, client *http.Client, baseURL string, key string, body []byte) (*http.Response, []byte, error) {
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, baseURL+"/v1/chat/completions", bytes.NewReader(body))
	if err != nil {
		return nil, nil, err
	}
	request.Header.Set("Authorization", "Bearer "+key)
	request.Header.Set("Content-Type", "application/json")
	response, err := client.Do(request)
	if err != nil {
		return nil, nil, err
	}
	responseBody, readErr := io.ReadAll(response.Body)
	_ = response.Body.Close()
	return response, responseBody, readErr
}

func waitReady(client *http.Client, baseURL string) bool {
	deadline := time.Now().Add(20 * time.Second)
	for time.Now().Before(deadline) {
		request, _ := http.NewRequest(http.MethodGet, baseURL+"/health/liveliness", nil)
		response, err := client.Do(request)
		if err == nil {
			_ = response.Body.Close()
			if response.StatusCode < 500 {
				return true
			}
		}
		time.Sleep(100 * time.Millisecond)
	}
	return false
}

func main() {
	startedAt := time.Now().UTC()
	ctx, cancelAll := context.WithTimeout(context.Background(), 45*time.Second)
	defer cancelAll()

	state := &upstreamState{
		cancelRequestStarted: make(chan struct{}, 1),
		cancelObserved:       make(chan struct{}, 1),
	}
	upstream := fakeUpstream(state)
	defer upstream.Close()

	tempDir, err := os.MkdirTemp("", "topic2html-litellm-probe-")
	if err != nil {
		panic(err)
	}
	defer os.RemoveAll(tempDir)
	configPath := filepath.Join(tempDir, "config.yaml")
	config := fmt.Sprintf(`model_list:
  - model_name: topic2html-glm
    litellm_params:
      model: zai/glm-5
      api_base: %s
      api_key: os.environ/ZAI_API_KEY
      max_retries: 0
general_settings:
  master_key: os.environ/LITELLM_MASTER_KEY
litellm_settings:
  set_verbose: false
router_settings:
  num_retries: 0
`, upstream.URL)
	if err := os.WriteFile(configPath, []byte(config), 0o600); err != nil {
		panic(err)
	}

	port := freePort()
	proxyURL := fmt.Sprintf("http://127.0.0.1:%d", port)
	binary := "/private/tmp/topic2html-litellm-1.94.1/bin/litellm"
	args := []string{
		"--config", configPath,
		"--host", "127.0.0.1",
		"--port", fmt.Sprintf("%d", port),
		"--num_workers", "1",
		"--telemetry", "false",
	}
	command := exec.CommandContext(ctx, binary, args...)
	command.Dir = tempDir
	command.Env = []string{
		"PATH=/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin",
		"LANG=C",
		"NO_COLOR=1",
		"DEBUG=false",
		"LITELLM_LOCAL_MODEL_COST_MAP=True",
		"LITELLM_MASTER_KEY=" + proxyKey,
		"ZAI_API_KEY=" + providerKey,
	}
	var stdout bytes.Buffer
	var stderr bytes.Buffer
	command.Stdout = &stdout
	command.Stderr = &stderr
	if err := command.Start(); err != nil {
		panic(err)
	}

	client := &http.Client{
		Timeout: 15 * time.Second,
	}
	result := observation{
		StartedAt:      startedAt.Format(time.RFC3339Nano),
		LiteLLMVersion: "1.94.1",
		PythonVersion:  "3.14.2",
	}
	result.ProxyReady = waitReady(client, proxyURL)

	state.mu.Lock()
	state.wrongKeyBaseline = state.requestCount
	state.mu.Unlock()
	wrongResponse, wrongBody, _ := doRequest(ctx, client, proxyURL, "wrong-key", requestBody("AUTH", false))
	if wrongResponse != nil {
		result.WrongClientKeyStatus = wrongResponse.StatusCode
	}
	state.mu.Lock()
	result.WrongClientKeyReachedUpstream = state.requestCount != state.wrongKeyBaseline
	state.mu.Unlock()

	state.mu.Lock()
	beforeScenario := state.requestCount
	state.mu.Unlock()
	nonStreamResponse, nonStreamBody, _ := doRequest(ctx, client, proxyURL, proxyKey, requestBody("COMPLETE", false))
	if nonStreamResponse != nil {
		result.NonStreamStatus = nonStreamResponse.StatusCode
	}
	result.NonStreamContentMatched = bytes.Contains(nonStreamBody, []byte(htmlMarker))
	state.mu.Lock()
	result.NonStreamUpstreamRequests = state.requestCount - beforeScenario
	beforeScenario = state.requestCount
	state.mu.Unlock()

	streamResponse, streamBody, _ := doRequest(ctx, client, proxyURL, proxyKey, requestBody("STREAM", true))
	if streamResponse != nil {
		result.StreamStatus = streamResponse.StatusCode
	}
	result.StreamContentMatched = bytes.Contains(streamBody, []byte(htmlMarker)) && bytes.Contains(streamBody, []byte("[DONE]"))
	state.mu.Lock()
	result.StreamUpstreamRequests = state.requestCount - beforeScenario
	beforeScenario = state.requestCount
	state.mu.Unlock()

	cancelCtx, cancelRequest := context.WithCancel(ctx)
	cancelHTTP, err := http.NewRequestWithContext(cancelCtx, http.MethodPost, proxyURL+"/v1/chat/completions", bytes.NewReader(requestBody("CANCEL", true)))
	if err != nil {
		panic(err)
	}
	cancelHTTP.Header.Set("Authorization", "Bearer "+proxyKey)
	cancelHTTP.Header.Set("Content-Type", "application/json")
	cancelResponse, _ := client.Do(cancelHTTP)
	if cancelResponse != nil {
		result.CancelStatus = cancelResponse.StatusCode
		reader := bufio.NewReader(cancelResponse.Body)
		_, _ = reader.ReadString('\n')
		select {
		case <-state.cancelRequestStarted:
		case <-time.After(3 * time.Second):
		}
		cancelRequest()
		_, _ = io.Copy(io.Discard, cancelResponse.Body)
		_ = cancelResponse.Body.Close()
	}
	select {
	case <-state.cancelObserved:
		result.UpstreamCancelObserved = true
	case <-time.After(3 * time.Second):
	}
	state.mu.Lock()
	result.CancelUpstreamRequests = state.requestCount - beforeScenario
	beforeScenario = state.requestCount
	state.mu.Unlock()

	rateResponse, rateBody, _ := doRequest(ctx, client, proxyURL, proxyKey, requestBody("ERROR429", false))
	if rateResponse != nil {
		result.RateLimitStatus = rateResponse.StatusCode
	}
	result.ProviderMarkerInProxyError = bytes.Contains(rateBody, []byte(providerMarker))
	state.mu.Lock()
	result.RateLimitUpstreamRequests = state.requestCount - beforeScenario
	state.mu.Unlock()

	if command.Process != nil {
		_ = command.Process.Signal(syscall.SIGTERM)
	}
	waitErr := command.Wait()
	exitCode := 0
	if waitErr != nil {
		if exitError, ok := waitErr.(*exec.ExitError); ok {
			exitCode = exitError.ExitCode()
		} else {
			exitCode = -1
		}
	}

	state.mu.Lock()
	result.ProviderAuthCorrect = state.authCorrect
	result.ProviderRequestPath = state.requestPath
	result.ProviderModel = state.model
	result.RequestCount = state.requestCount
	result.LastRequestBodySHA256 = digest(state.lastRequestBody)
	state.mu.Unlock()
	result.ProxyStdoutSHA256 = digest(stdout.Bytes())
	result.ProxyStderrSHA256 = digest(stderr.Bytes())
	logs := append(append([]byte(nil), stdout.Bytes()...), stderr.Bytes()...)
	result.SecretInProxyLogs = bytes.Contains(logs, []byte(proxyKey)) || bytes.Contains(logs, []byte(providerKey))
	result.PromptOrHTMLInProxyLogs = bytes.Contains(logs, []byte(promptMarker)) || bytes.Contains(logs, []byte(htmlMarker))
	result.ExitCode = exitCode
	result.TimedOut = ctx.Err() == context.DeadlineExceeded
	if result.RequestCount == 0 {
		result.Diagnostic = sanitizedDiagnostic(wrongBody, nonStreamBody, streamBody, rateBody, stderr.Bytes())
	}
	result.EndedAt = time.Now().UTC().Format(time.RFC3339Nano)

	output, err := json.MarshalIndent(result, "", "  ")
	if err != nil {
		panic(err)
	}
	fmt.Println(string(output))
}
