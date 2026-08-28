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
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"time"
)

type mockObservation struct {
	StartedAt          string   `json:"started_at"`
	EndedAt            string   `json:"ended_at"`
	Mode               string   `json:"mode"`
	CodexVersion       string   `json:"codex_version"`
	Argv               []string `json:"argv"`
	WorkingDir         string   `json:"working_directory"`
	RequestCount       int      `json:"request_count"`
	RequestPath        string   `json:"request_path"`
	RequestBodySHA256  string   `json:"request_body_sha256"`
	RequestedModel     string   `json:"requested_model"`
	RequestedStream    bool     `json:"requested_stream"`
	AppMethods         []string `json:"app_methods"`
	TurnTerminalStatus string   `json:"turn_terminal_status"`
	AgentMessage       string   `json:"agent_message"`
	UpstreamCancelled  bool     `json:"upstream_request_cancelled"`
	ExitCode           int      `json:"exit_code"`
	TimedOut           bool     `json:"timed_out"`
	AppStdoutSHA256    string   `json:"app_stdout_sha256"`
	StderrSHA256       string   `json:"stderr_sha256"`
	SensitiveFieldSeen bool     `json:"sensitive_field_seen"`
	ExpectedWarning    bool     `json:"expected_unknown_model_warning"`
}

func sha(value []byte) string {
	sum := sha256.Sum256(value)
	return "sha256:" + hex.EncodeToString(sum[:])
}

func writeSSE(w http.ResponseWriter, event string, value any) {
	data, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	fmt.Fprintf(w, "event: %s\ndata: %s\n\n", event, data)
	if flusher, ok := w.(http.Flusher); ok {
		flusher.Flush()
	}
}

func main() {
	mode := "complete"
	if len(os.Args) == 3 && os.Args[1] == "--mode" {
		mode = os.Args[2]
	}
	if mode != "complete" && mode != "cancel" {
		panic("mode must be complete or cancel")
	}

	var requestBody []byte
	var requestPath string
	var requestCount int
	var requestedModel string
	var requestedStream bool
	var upstreamCancelled bool
	var observationMu sync.Mutex
	requestStarted := make(chan struct{}, 1)
	requestCancelled := make(chan struct{}, 1)

	mock := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		body, err := io.ReadAll(r.Body)
		if err != nil {
			http.Error(w, "read failed", http.StatusInternalServerError)
			return
		}
		var input map[string]any
		_ = json.Unmarshal(body, &input)
		observationMu.Lock()
		requestCount++
		requestPath = r.URL.Path
		requestBody = append([]byte(nil), body...)
		requestedModel, _ = input["model"].(string)
		requestedStream, _ = input["stream"].(bool)
		observationMu.Unlock()
		select {
		case requestStarted <- struct{}{}:
		default:
		}

		w.Header().Set("Content-Type", "text/event-stream")
		responseID := "resp_mock_001"
		messageID := "msg_mock_001"
		baseResponse := map[string]any{
			"id":                  responseID,
			"object":              "response",
			"created_at":          1787724000,
			"status":              "in_progress",
			"error":               nil,
			"incomplete_details":  nil,
			"instructions":        nil,
			"model":               "td-model",
			"output":              []any{},
			"parallel_tool_calls": true,
			"tool_choice":         "auto",
			"tools":               []any{},
		}
		writeSSE(w, "response.created", map[string]any{
			"type":            "response.created",
			"sequence_number": 0,
			"response":        baseResponse,
		})
		if mode == "cancel" {
			select {
			case <-r.Context().Done():
				observationMu.Lock()
				upstreamCancelled = true
				observationMu.Unlock()
				select {
				case requestCancelled <- struct{}{}:
				default:
				}
			case <-time.After(10 * time.Second):
			}
			return
		}
		message := map[string]any{
			"id":      messageID,
			"type":    "message",
			"status":  "in_progress",
			"role":    "assistant",
			"content": []any{},
		}
		writeSSE(w, "response.output_item.added", map[string]any{
			"type":            "response.output_item.added",
			"sequence_number": 1,
			"output_index":    0,
			"item":            message,
		})
		part := map[string]any{
			"type":        "output_text",
			"text":        "",
			"annotations": []any{},
		}
		writeSSE(w, "response.content_part.added", map[string]any{
			"type":            "response.content_part.added",
			"sequence_number": 2,
			"item_id":         messageID,
			"output_index":    0,
			"content_index":   0,
			"part":            part,
		})
		writeSSE(w, "response.output_text.delta", map[string]any{
			"type":            "response.output_text.delta",
			"sequence_number": 3,
			"item_id":         messageID,
			"output_index":    0,
			"content_index":   0,
			"delta":           "MOCK_OK",
		})
		writeSSE(w, "response.output_text.done", map[string]any{
			"type":            "response.output_text.done",
			"sequence_number": 4,
			"item_id":         messageID,
			"output_index":    0,
			"content_index":   0,
			"text":            "MOCK_OK",
		})
		completedMessage := map[string]any{
			"id":     messageID,
			"type":   "message",
			"status": "completed",
			"role":   "assistant",
			"content": []any{
				map[string]any{
					"type":        "output_text",
					"text":        "MOCK_OK",
					"annotations": []any{},
				},
			},
		}
		writeSSE(w, "response.output_item.done", map[string]any{
			"type":            "response.output_item.done",
			"sequence_number": 5,
			"output_index":    0,
			"item":            completedMessage,
		})
		completedResponse := map[string]any{
			"id":                  responseID,
			"object":              "response",
			"created_at":          1787724000,
			"status":              "completed",
			"error":               nil,
			"incomplete_details":  nil,
			"instructions":        nil,
			"model":               "td-model",
			"output":              []any{completedMessage},
			"parallel_tool_calls": true,
			"tool_choice":         "auto",
			"tools":               []any{},
			"usage": map[string]any{
				"input_tokens":  10,
				"output_tokens": 2,
				"total_tokens":  12,
				"input_tokens_details": map[string]any{
					"cached_tokens": 0,
				},
				"output_tokens_details": map[string]any{
					"reasoning_tokens": 0,
				},
			},
		}
		writeSSE(w, "response.completed", map[string]any{
			"type":            "response.completed",
			"sequence_number": 6,
			"response":        completedResponse,
		})
	}))
	defer mock.Close()

	stateDir, err := os.MkdirTemp("", "topic2html-codex-mock-")
	if err != nil {
		panic(err)
	}
	defer os.RemoveAll(stateDir)
	workDir := filepath.Join(stateDir, "work")
	if err := os.Mkdir(workDir, 0o700); err != nil {
		panic(err)
	}

	binary := "/opt/homebrew/lib/node_modules/@openai/codex/node_modules/@openai/codex-darwin-arm64/vendor/aarch64-apple-darwin/bin/codex"
	providerConfig := fmt.Sprintf("model_providers.tdmock={name=\"TD Mock\",base_url=\"%s/v1\",wire_api=\"responses\",requires_openai_auth=false,request_max_retries=0,stream_max_retries=0}", mock.URL)
	args := []string{
		"app-server",
		"--stdio",
		"--strict-config",
		"--disable", "code_mode_host",
		"-c", "analytics.enabled=false",
		"-c", "agents.enabled=false",
		"-c", "features.apps=false",
		"-c", "features.plugins=false",
		"-c", "approval_policy=\"never\"",
		"-c", "sandbox_mode=\"read-only\"",
		"-c", "model_provider=\"tdmock\"",
		"-c", providerConfig,
	}

	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, binary, args...)
	cmd.Dir = workDir
	cmd.Env = []string{
		"PATH=/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin",
		"LANG=C",
		"NO_COLOR=1",
		"RUST_BACKTRACE=0",
		"TMPDIR=" + os.TempDir(),
		"CODEX_HOME=" + stateDir,
		"CODEX_SQLITE_HOME=" + stateDir,
	}

	stdin, err := cmd.StdinPipe()
	if err != nil {
		panic(err)
	}
	stdout, err := cmd.StdoutPipe()
	if err != nil {
		panic(err)
	}
	var stderr bytes.Buffer
	cmd.Stderr = &stderr
	startedAt := time.Now().UTC()
	if err := cmd.Start(); err != nil {
		panic(err)
	}

	send := func(value map[string]any) {
		if err := json.NewEncoder(stdin).Encode(value); err != nil {
			panic(err)
		}
	}
	send(map[string]any{
		"method": "initialize",
		"id":     0,
		"params": map[string]any{
			"clientInfo": map[string]any{
				"name":    "topic2html_discovery",
				"title":   "topic2html Technical Discovery",
				"version": "0.0.0",
			},
			"capabilities": map[string]any{
				"optOutNotificationMethods": []string{
					"remoteControl/status/changed",
				},
			},
		},
	})

	methods := make([]string, 0)
	terminalStatus := ""
	agentMessage := ""
	threadID := ""
	interruptSent := false
	var rawStdout bytes.Buffer
	scanner := bufio.NewScanner(stdout)
	for scanner.Scan() {
		rawStdout.Write(scanner.Bytes())
		rawStdout.WriteByte('\n')
		var message map[string]any
		if err := json.Unmarshal(scanner.Bytes(), &message); err != nil {
			continue
		}
		if method, ok := message["method"].(string); ok {
			methods = append(methods, method)
		}
		if id, ok := message["id"].(float64); ok && id == 0 {
			send(map[string]any{
				"method": "initialized",
				"params": map[string]any{},
			})
			send(map[string]any{
				"method": "thread/start",
				"id":     1,
				"params": map[string]any{
					"model":          "td-model",
					"modelProvider":  "tdmock",
					"cwd":            workDir,
					"approvalPolicy": "never",
					"sandbox":        "read-only",
					"ephemeral":      true,
				},
			})
		}
		if id, ok := message["id"].(float64); ok && id == 1 {
			result, _ := message["result"].(map[string]any)
			thread, _ := result["thread"].(map[string]any)
			threadID, _ = thread["id"].(string)
			if threadID != "" {
				send(map[string]any{
					"method": "turn/start",
					"id":     2,
					"params": map[string]any{
						"threadId": threadID,
						"input": []any{
							map[string]any{
								"type": "text",
								"text": "Return MOCK_OK only.",
							},
						},
					},
				})
			}
		}
		if message["method"] == "item/completed" {
			params, _ := message["params"].(map[string]any)
			item, _ := params["item"].(map[string]any)
			if item["type"] == "agentMessage" {
				agentMessage, _ = item["text"].(string)
			}
		}
		if mode == "cancel" && message["method"] == "turn/started" && !interruptSent {
			params, _ := message["params"].(map[string]any)
			turn, _ := params["turn"].(map[string]any)
			turnID, _ := turn["id"].(string)
			select {
			case <-requestStarted:
			case <-time.After(2 * time.Second):
			}
			if turnID != "" {
				send(map[string]any{
					"method": "turn/interrupt",
					"id":     3,
					"params": map[string]any{
						"threadId": threadID,
						"turnId":   turnID,
					},
				})
				interruptSent = true
			}
		}
		if message["method"] == "turn/completed" {
			params, _ := message["params"].(map[string]any)
			turn, _ := params["turn"].(map[string]any)
			terminalStatus, _ = turn["status"].(string)
			break
		}
	}
	_ = stdin.Close()
	err = cmd.Wait()
	endedAt := time.Now().UTC()
	if mode == "cancel" {
		select {
		case <-requestCancelled:
		case <-time.After(time.Second):
		}
	}
	exitCode := 0
	if err != nil {
		if exitError, ok := err.(*exec.ExitError); ok {
			exitCode = exitError.ExitCode()
		} else {
			exitCode = -1
		}
	}

	observationMu.Lock()
	stderrText := stderr.String()
	rawOutput := rawStdout.String()
	result := mockObservation{
		StartedAt:          startedAt.Format(time.RFC3339Nano),
		EndedAt:            endedAt.Format(time.RFC3339Nano),
		Mode:               mode,
		CodexVersion:       "0.145.0",
		Argv:               append([]string{binary}, args...),
		WorkingDir:         "fresh temporary directory",
		RequestCount:       requestCount,
		RequestPath:        requestPath,
		RequestBodySHA256:  sha(requestBody),
		RequestedModel:     requestedModel,
		RequestedStream:    requestedStream,
		AppMethods:         methods,
		TurnTerminalStatus: terminalStatus,
		AgentMessage:       agentMessage,
		UpstreamCancelled:  upstreamCancelled,
		ExitCode:           exitCode,
		TimedOut:           ctx.Err() == context.DeadlineExceeded,
		AppStdoutSHA256:    sha(rawStdout.Bytes()),
		StderrSHA256:       sha(stderr.Bytes()),
		SensitiveFieldSeen: strings.Contains(rawOutput, "\"serverName\"") ||
			strings.Contains(rawOutput, "\"installationId\"") ||
			strings.Contains(rawOutput, "\"accountId\""),
		ExpectedWarning: strings.Contains(stderrText, "Unknown model td-model") &&
			!strings.Contains(stderrText, "ERROR"),
	}
	observationMu.Unlock()
	sort.Strings(result.AppMethods)
	output, err := json.MarshalIndent(result, "", "  ")
	if err != nil {
		panic(err)
	}
	fmt.Println(string(output))
}
