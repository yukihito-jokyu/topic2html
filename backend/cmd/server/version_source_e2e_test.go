//go:build e2e

package main

import (
	"context"
	"testing"
)

func TestE2EVersionSource(t *testing.T) {
	tests := []struct {
		name       string
		versionID  string
		wantFound  bool
		wantSource string
	}{
		{
			name:       "approved revision source",
			versionID:  e2eApprovedVersionID,
			wantFound:  true,
			wantSource: e2eApprovedVersionHTML,
		},
		{
			name:      "unknown source",
			versionID: "00000000-0000-4000-8000-000000000999",
		},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			source, found, err := versionSource().FindApprovedHTML(context.Background(), tt.versionID)
			if err != nil {
				t.Fatal(err)
			}
			if found != tt.wantFound || source != tt.wantSource {
				t.Fatalf("source=%q found=%t", source, found)
			}
		})
	}
}
