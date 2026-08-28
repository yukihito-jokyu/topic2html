package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"time"
)

type record struct {
	StartedAt    string   `json:"started_at"`
	EndedAt      string   `json:"ended_at"`
	CWD          string   `json:"cwd"`
	Argv         []string `json:"argv"`
	ExitCode     int      `json:"exit_code"`
	StdoutSHA256 string   `json:"stdout_sha256"`
	StderrSHA256 string   `json:"stderr_sha256"`
	Stdout       string   `json:"stdout"`
	Stderr       string   `json:"stderr"`
}

func digest(data []byte) string {
	sum := sha256.Sum256(data)
	return "sha256:" + hex.EncodeToString(sum[:])
}

func main() {
	if len(os.Args) < 2 {
		fmt.Fprintln(os.Stderr, "usage: capture COMMAND [ARG...]")
		os.Exit(2)
	}

	cwd, err := os.Getwd()
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}

	var stdout bytes.Buffer
	var stderr bytes.Buffer
	command := exec.Command(os.Args[1], os.Args[2:]...)
	command.Stdout = &stdout
	command.Stderr = &stderr
	command.Dir = cwd

	startedAt := time.Now().UTC()
	runErr := command.Run()
	endedAt := time.Now().UTC()
	exitCode := 0
	if runErr != nil {
		if exitErr, ok := runErr.(*exec.ExitError); ok {
			exitCode = exitErr.ExitCode()
		} else {
			exitCode = -1
			stderr.WriteString(runErr.Error())
		}
	}

	item := record{
		StartedAt:    startedAt.Format(time.RFC3339Nano),
		EndedAt:      endedAt.Format(time.RFC3339Nano),
		CWD:          cwd,
		Argv:         append([]string(nil), os.Args[1:]...),
		ExitCode:     exitCode,
		StdoutSHA256: digest(stdout.Bytes()),
		StderrSHA256: digest(stderr.Bytes()),
		Stdout:       stdout.String(),
		Stderr:       stderr.String(),
	}

	encoder := json.NewEncoder(os.Stdout)
	encoder.SetEscapeHTML(false)
	if encodeErr := encoder.Encode(item); encodeErr != nil {
		fmt.Fprintln(os.Stderr, encodeErr)
		os.Exit(2)
	}
}
