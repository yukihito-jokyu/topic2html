package main

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

type report struct {
	StartedAt                 string   `json:"started_at"`
	EndedAt                   string   `json:"ended_at"`
	Argv                      []string `json:"argv"`
	WorkingDir                string   `json:"working_directory"`
	StateDirMode              string   `json:"state_directory_mode"`
	EnvironmentMode           string   `json:"environment_mode"`
	ExitCode                  int      `json:"exit_code"`
	TimedOut                  bool     `json:"timed_out"`
	StdoutSHA256              string   `json:"stdout_sha256"`
	StderrSHA256              string   `json:"stderr_sha256"`
	StdoutLineCount           int      `json:"stdout_line_count"`
	PreInitializeRejected     bool     `json:"pre_initialize_rejected"`
	InitializeSucceeded       bool     `json:"initialize_succeeded"`
	RemoteControlNotification bool     `json:"remote_control_notification_seen"`
	SensitiveMetadataSeen     bool     `json:"sensitive_metadata_seen"`
	DisconnectWarningOnly     bool     `json:"disconnect_warning_only"`
}

func digest(value []byte) string {
	sum := sha256.Sum256(value)
	return "sha256:" + hex.EncodeToString(sum[:])
}

func main() {
	stateDir, err := os.MkdirTemp("", "topic2html-codex-state-")
	if err != nil {
		panic(err)
	}
	defer os.RemoveAll(stateDir)

	workDir := filepath.Join(stateDir, "work")
	if err := os.Mkdir(workDir, 0o700); err != nil {
		panic(err)
	}

	binary := "/opt/homebrew/lib/node_modules/@openai/codex/node_modules/@openai/codex-darwin-arm64/vendor/aarch64-apple-darwin/bin/codex"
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
	}

	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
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

	requests := []map[string]any{
		{
			"method": "thread/list",
			"id":     -1,
			"params": map[string]any{},
		},
		{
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
		},
		{
			"method": "initialized",
			"params": map[string]any{},
		},
		{
			"method": "initialize",
			"id":     1,
			"params": map[string]any{
				"clientInfo": map[string]any{
					"name":    "topic2html_discovery",
					"title":   "topic2html Technical Discovery",
					"version": "0.0.0",
				},
			},
		},
	}
	var stdin bytes.Buffer
	encoder := json.NewEncoder(&stdin)
	for _, request := range requests {
		if err := encoder.Encode(request); err != nil {
			panic(err)
		}
	}
	cmd.Stdin = &stdin

	var stdout bytes.Buffer
	var stderr bytes.Buffer
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr

	startedAt := time.Now().UTC()
	err = cmd.Run()
	endedAt := time.Now().UTC()
	exitCode := 0
	if err != nil {
		if exitError, ok := err.(*exec.ExitError); ok {
			exitCode = exitError.ExitCode()
		} else {
			exitCode = -1
		}
	}
	stdoutText := stdout.String()
	stderrText := stderr.String()
	preInitializeRejected := false
	initializeSucceeded := false
	for _, line := range strings.Split(strings.TrimSpace(stdoutText), "\n") {
		var message map[string]any
		if json.Unmarshal([]byte(line), &message) != nil {
			continue
		}
		id, _ := message["id"].(float64)
		if id == -1 {
			errorValue, _ := message["error"].(map[string]any)
			preInitializeRejected = errorValue["message"] == "Not initialized"
		}
		if id == 0 {
			_, initializeSucceeded = message["result"].(map[string]any)
		}
	}
	sensitiveMetadataSeen := strings.Contains(stdoutText, "\"serverName\"") ||
		strings.Contains(stdoutText, "\"installationId\"") ||
		strings.Contains(stdoutText, "\"accountId\"")

	result := report{
		StartedAt:                 startedAt.Format(time.RFC3339Nano),
		EndedAt:                   endedAt.Format(time.RFC3339Nano),
		Argv:                      append([]string{binary}, args...),
		WorkingDir:                "fresh temporary directory",
		StateDirMode:              "fresh temporary CODEX_HOME and CODEX_SQLITE_HOME, removed after run",
		EnvironmentMode:           "explicit allowlist; no credential or auth variables",
		ExitCode:                  exitCode,
		TimedOut:                  ctx.Err() == context.DeadlineExceeded,
		StdoutSHA256:              digest(stdout.Bytes()),
		StderrSHA256:              digest(stderr.Bytes()),
		StdoutLineCount:           bytes.Count(stdout.Bytes(), []byte{'\n'}),
		PreInitializeRejected:     preInitializeRejected,
		InitializeSucceeded:       initializeSucceeded,
		RemoteControlNotification: strings.Contains(stdoutText, "remoteControl/status/changed"),
		SensitiveMetadataSeen:     sensitiveMetadataSeen,
		DisconnectWarningOnly:     strings.Contains(stderrText, "dropping message for disconnected connection") && !strings.Contains(stderrText, "ERROR"),
	}

	output, err := json.MarshalIndent(result, "", "  ")
	if err != nil {
		panic(err)
	}
	fmt.Println(string(output))
}
