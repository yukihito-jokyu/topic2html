package main

import (
	"errors"
	"os"
	"path/filepath"

	"github.com/yukihito-jokyu/topic2html/backend/repository/codex"
)

var (
	readAuthenticationStateFile  = os.ReadFile
	makeAuthenticationStateDir   = os.MkdirAll
	writeAuthenticationStateFile = os.WriteFile
)

type authenticationStateFile struct{ filename string }

func newAuthenticationStateFile(filename string) authenticationStateFile {
	return authenticationStateFile{filename: filename}
}

func (f authenticationStateFile) Load() ([]byte, error) {
	contents, err := readAuthenticationStateFile(f.filename)
	if errors.Is(err, os.ErrNotExist) {
		// repository層へOS依存を持ち込まないため、未作成は空の安全状態として扱う。
		return nil, codex.ErrAuthenticationStateNotFound
	}
	return contents, err
}

func (f authenticationStateFile) Save(contents []byte) error {
	directory := filepath.Dir(f.filename)
	if err := makeAuthenticationStateDir(directory, 0700); err != nil {
		return err
	}
	return writeAuthenticationStateFile(f.filename, contents, 0600)
}

var _ codex.AuthenticationStateStore = authenticationStateFile{}
