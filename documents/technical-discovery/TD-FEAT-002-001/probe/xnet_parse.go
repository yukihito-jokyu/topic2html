package main

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"unicode/utf8"

	"golang.org/x/net/html"
)

type result struct {
	File     string `json:"file"`
	UTF8     bool   `json:"utf8"`
	ParseErr string `json:"parse_error,omitempty"`
}

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "usage: xnet_parse FIXTURE_DIR")
		os.Exit(2)
	}

	paths, err := filepath.Glob(filepath.Join(os.Args[1], "*.html"))
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	sort.Strings(paths)

	encoder := json.NewEncoder(os.Stdout)
	for _, path := range paths {
		data, readErr := os.ReadFile(path)
		item := result{
			File: filepath.Base(path),
			UTF8: utf8.Valid(data),
		}
		if readErr != nil {
			item.ParseErr = readErr.Error()
		} else {
			file, openErr := os.Open(path)
			if openErr != nil {
				item.ParseErr = openErr.Error()
			} else {
				_, parseErr := html.Parse(file)
				closeErr := file.Close()
				if parseErr != nil {
					item.ParseErr = parseErr.Error()
				} else if closeErr != nil {
					item.ParseErr = closeErr.Error()
				}
			}
		}
		if encodeErr := encoder.Encode(item); encodeErr != nil {
			fmt.Fprintln(os.Stderr, encodeErr)
			os.Exit(2)
		}
	}
}
