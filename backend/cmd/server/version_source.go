//go:build !e2e

package main

import usecasegeneration "github.com/yukihito-jokyu/topic2html/backend/usecase/generation"

func versionSource() usecasegeneration.VersionSource {
	return usecasegeneration.UnavailableVersionSource{}
}
