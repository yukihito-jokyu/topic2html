package main

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"sync"
	"syscall"
	"time"
)

type caseResult struct {
	Name           string   `json:"name"`
	Argv           []string `json:"argv"`
	InputBytes     int      `json:"input_bytes"`
	InputSHA256    string   `json:"input_sha256"`
	DurationMillis int64    `json:"duration_millis"`
	ExitCode       int      `json:"exit_code"`
	TimedOut       bool     `json:"timed_out"`
	ProcessStarted bool     `json:"process_started"`
	ProcessWaited  bool     `json:"process_waited"`
	AliveAfterWait bool     `json:"alive_after_wait"`
	MessageCount   int      `json:"message_count"`
	StdoutBytes    int      `json:"stdout_bytes"`
	StdoutSHA256   string   `json:"stdout_sha256"`
	StderrBytes    int      `json:"stderr_bytes"`
	StderrSHA256   string   `json:"stderr_sha256"`
}

type vnuResponse struct {
	Messages []json.RawMessage `json:"messages"`
}

type report struct {
	StartedAt string       `json:"started_at"`
	EndedAt   string       `json:"ended_at"`
	CWD       string       `json:"cwd"`
	Cases     []caseResult `json:"cases"`
}

func digest(data []byte) string {
	sum := sha256.Sum256(data)
	return "sha256:" + hex.EncodeToString(sum[:])
}

func htmlDocument(targetBytes int, invalid bool) []byte {
	prefix := []byte("<!doctype html><html lang=\"ja\"><head><meta charset=\"utf-8\"><title>x</title></head><body><main><h1>x</h1><p")
	if invalid {
		prefix = append(prefix, []byte(" id=\"a\" id=\"b\"")...)
	}
	prefix = append(prefix, '>')
	suffix := []byte("</p></main></body></html>")
	bodyBytes := targetBytes - len(prefix) - len(suffix)
	if bodyBytes < 1 {
		bodyBytes = 1
	}
	document := make([]byte, 0, len(prefix)+bodyBytes+len(suffix))
	document = append(document, prefix...)
	document = append(document, bytes.Repeat([]byte("a"), bodyBytes)...)
	document = append(document, suffix...)
	return document
}

func runCase(ctx context.Context, name string, jarPath string, input []byte) caseResult {
	argv := []string{
		"java",
		"-Xmx256m",
		"-jar",
		jarPath,
		"--format",
		"json",
		"--errors-only",
		"--stdout",
		"--no-langdetect",
		"-",
	}
	command := exec.CommandContext(ctx, argv[0], argv[1:]...)
	command.Stdin = bytes.NewReader(input)
	var stdout bytes.Buffer
	var stderr bytes.Buffer
	command.Stdout = &stdout
	command.Stderr = &stderr

	startedAt := time.Now()
	err := command.Run()
	duration := time.Since(startedAt)
	exitCode := 0
	if err != nil {
		var exitErr *exec.ExitError
		if errors.As(err, &exitErr) {
			exitCode = exitErr.ExitCode()
		} else {
			exitCode = -1
		}
	}

	messageCount := -1
	var response vnuResponse
	if json.Unmarshal(stdout.Bytes(), &response) == nil {
		messageCount = len(response.Messages)
	}
	processStarted := command.Process != nil
	processWaited := command.ProcessState != nil
	aliveAfterWait := false
	if processStarted {
		aliveAfterWait = syscall.Kill(command.Process.Pid, 0) == nil
	}

	return caseResult{
		Name:           name,
		Argv:           argv,
		InputBytes:     len(input),
		InputSHA256:    digest(input),
		DurationMillis: duration.Milliseconds(),
		ExitCode:       exitCode,
		TimedOut:       errors.Is(ctx.Err(), context.DeadlineExceeded),
		ProcessStarted: processStarted,
		ProcessWaited:  processWaited,
		AliveAfterWait: aliveAfterWait,
		MessageCount:   messageCount,
		StdoutBytes:    stdout.Len(),
		StdoutSHA256:   digest(stdout.Bytes()),
		StderrBytes:    stderr.Len(),
		StderrSHA256:   digest(stderr.Bytes()),
	}
}

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "usage: nu_boundary VNU_JAR")
		os.Exit(2)
	}

	cwd, err := os.Getwd()
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}

	startedAt := time.Now().UTC()
	jarPath := os.Args[1]
	cases := make([]caseResult, 0, 7)
	for _, item := range []struct {
		name string
		size int
	}{
		{
			name: "valid-4k",
			size: 4 * 1024,
		},
		{
			name: "valid-256k",
			size: 256 * 1024,
		},
		{
			name: "valid-1m",
			size: 1024 * 1024,
		},
	} {
		ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		cases = append(cases, runCase(ctx, item.name, jarPath, htmlDocument(item.size, false)))
		cancel()
	}

	invalidContext, invalidCancel := context.WithTimeout(context.Background(), 5*time.Second)
	cases = append(cases, runCase(invalidContext, "invalid-1m", jarPath, htmlDocument(1024*1024, true)))
	invalidCancel()

	parallel := make([]caseResult, 2)
	var waitGroup sync.WaitGroup
	for index := range parallel {
		waitGroup.Add(1)
		go func(index int) {
			defer waitGroup.Done()
			ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
			defer cancel()
			parallel[index] = runCase(ctx, fmt.Sprintf("parallel-valid-1m-%d", index+1), jarPath, htmlDocument(1024*1024, false))
		}(index)
	}
	waitGroup.Wait()
	cases = append(cases, parallel...)

	timeoutContext, timeoutCancel := context.WithTimeout(context.Background(), 50*time.Millisecond)
	cases = append(cases, runCase(timeoutContext, "timeout-valid-1m", jarPath, htmlDocument(1024*1024, false)))
	timeoutCancel()

	item := report{
		StartedAt: startedAt.Format(time.RFC3339Nano),
		EndedAt:   time.Now().UTC().Format(time.RFC3339Nano),
		CWD:       cwd,
		Cases:     cases,
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetEscapeHTML(false)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(item); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
}
