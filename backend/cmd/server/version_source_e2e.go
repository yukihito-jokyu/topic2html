//go:build e2e

package main

import (
	"context"

	usecasegeneration "github.com/yukihito-jokyu/topic2html/backend/usecase/generation"
)

const e2eApprovedVersionID = "00000000-0000-4000-8000-000000000123"

const e2eApprovedVersionHTML = "<!doctype html><html><head><title>Revision source</title></head><body><p>Revision Source Private HTML</p></body></html>"

func versionSource() usecasegeneration.VersionSource {
	return e2eVersionSource{}
}

type e2eVersionSource struct{}

func (e2eVersionSource) FindApprovedHTML(_ context.Context, versionID string) (string, bool, error) {
	if versionID != e2eApprovedVersionID {
		return "", false, nil
	}

	return e2eApprovedVersionHTML, true, nil
}
