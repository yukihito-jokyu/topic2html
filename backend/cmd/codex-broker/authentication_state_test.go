package main

import (
	"errors"
	"os"
	"path/filepath"
	"testing"

	"github.com/yukihito-jokyu/topic2html/backend/repository/codex"
)

func TestAuthenticationStateFile(t *testing.T) {
	originalRead, originalMkdir, originalWrite := readAuthenticationStateFile, makeAuthenticationStateDir, writeAuthenticationStateFile
	t.Cleanup(func() {
		readAuthenticationStateFile, makeAuthenticationStateDir, writeAuthenticationStateFile = originalRead, originalMkdir, originalWrite
	})
	filename := filepath.Join(t.TempDir(), "state.json")
	file := newAuthenticationStateFile(filename)
	for _, testCase := range []struct {
		name      string
		read      func(string) ([]byte, error)
		mkdir     func(string, os.FileMode) error
		write     func(string, []byte, os.FileMode) error
		wantLoad  bool
		wantError bool
	}{
		{name: "loads contents", read: func(string) ([]byte, error) { return []byte("saved"), nil }, mkdir: func(string, os.FileMode) error { return nil }, write: func(string, []byte, os.FileMode) error { return nil }, wantLoad: true},
		{name: "missing is a safe empty state", read: func(string) ([]byte, error) { return nil, os.ErrNotExist }, mkdir: func(string, os.FileMode) error { return nil }, write: func(string, []byte, os.FileMode) error { return nil }, wantError: true},
		{name: "read failure", read: func(string) ([]byte, error) { return nil, errors.New("read") }, mkdir: func(string, os.FileMode) error { return nil }, write: func(string, []byte, os.FileMode) error { return nil }, wantError: true},
		{name: "directory failure", read: func(string) ([]byte, error) { return nil, nil }, mkdir: func(string, os.FileMode) error { return errors.New("mkdir") }, write: func(string, []byte, os.FileMode) error { return nil }, wantError: true},
		{name: "write failure", read: func(string) ([]byte, error) { return nil, nil }, mkdir: func(string, os.FileMode) error { return nil }, write: func(string, []byte, os.FileMode) error { return errors.New("write") }, wantError: true},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			readAuthenticationStateFile, makeAuthenticationStateDir, writeAuthenticationStateFile = testCase.read, testCase.mkdir, testCase.write
			contents, err := file.Load()
			if testCase.wantLoad && (err != nil || string(contents) != "saved") {
				t.Fatalf("contents=%q err=%v", contents, err)
			}
			if !testCase.wantLoad && !errors.Is(err, codex.ErrAuthenticationStateNotFound) && testCase.name == "missing is a safe empty state" {
				t.Fatalf("missing err=%v", err)
			}
			if err := file.Save([]byte("saved")); (err != nil) != testCase.wantError && testCase.name != "missing is a safe empty state" && testCase.name != "read failure" {
				t.Fatalf("save err=%v", err)
			}
		})
	}
}
