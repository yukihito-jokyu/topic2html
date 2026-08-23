package ginadapter

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"testing/fstest"
)

func TestNewTrustedAppHandler(t *testing.T) {
	assets := http.FS(fstest.MapFS{
		"index.html":      &fstest.MapFile{Data: []byte("<div id=\"root\"></div>")},
		"asset.js":        &fstest.MapFile{Data: []byte("asset")},
		"assets/asset.js": &fstest.MapFile{Data: []byte("built asset")},
	})
	api := http.HandlerFunc(func(writer http.ResponseWriter, request *http.Request) {
		writer.Header().Set("X-API", request.URL.Path)
		writer.WriteHeader(http.StatusUnauthorized)
	})
	handler := NewTrustedAppHandler(api, assets)
	for _, testCase := range []struct {
		name         string
		method       string
		path         string
		wantStatus   int
		wantLocation string
		wantAPI      bool
		wantBody     string
	}{
		{name: "root SPA", method: http.MethodGet, path: "/", wantStatus: http.StatusOK, wantBody: "root"},
		{name: "admin directory redirect", method: http.MethodGet, path: "/admin", wantStatus: http.StatusPermanentRedirect, wantLocation: "/admin/"},
		{name: "admin SPA", method: http.MethodGet, path: "/admin/login", wantStatus: http.StatusOK, wantBody: "root"},
		{name: "admin asset", method: http.MethodGet, path: "/admin/asset.js", wantStatus: http.StatusOK, wantBody: "asset"},
		{name: "built asset", method: http.MethodGet, path: "/assets/asset.js", wantStatus: http.StatusOK, wantBody: "built asset"},
		{name: "unknown asset remains API", method: http.MethodGet, path: "/assets/missing.js", wantStatus: http.StatusUnauthorized, wantAPI: true},
		{name: "admin API remains API", method: http.MethodGet, path: "/admin/auth/session", wantStatus: http.StatusUnauthorized, wantAPI: true},
		{name: "admin dynamic API remains API", method: http.MethodHead, path: "/admin/codex-authentication/device-authentications/attempt", wantStatus: http.StatusUnauthorized, wantAPI: true},
		{name: "admin mutation is not SPA", method: http.MethodPost, path: "/admin/login", wantStatus: http.StatusUnauthorized, wantAPI: true},
		{name: "callback remains API", method: http.MethodGet, path: "/auth/google/callback", wantStatus: http.StatusUnauthorized, wantAPI: true},
		{name: "outside admin remains API", method: http.MethodGet, path: "/unknown", wantStatus: http.StatusUnauthorized, wantAPI: true},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			response := httptest.NewRecorder()
			handler.ServeHTTP(response, httptest.NewRequest(testCase.method, testCase.path, nil))
			if response.Code != testCase.wantStatus {
				t.Fatalf("status=%d want=%d", response.Code, testCase.wantStatus)
			}
			if response.Header().Get("Location") != testCase.wantLocation {
				t.Fatalf("location=%q want=%q", response.Header().Get("Location"), testCase.wantLocation)
			}
			if (response.Header().Get("X-API") != "") != testCase.wantAPI {
				t.Fatalf("X-API=%q wantAPI=%t", response.Header().Get("X-API"), testCase.wantAPI)
			}
			if testCase.wantBody != "" && !strings.Contains(response.Body.String(), testCase.wantBody) {
				t.Fatalf("body=%q", response.Body.String())
			}
		})
	}
}

func TestNewTrustedAppHandlerWithoutStaticRuntime(t *testing.T) {
	api := http.NewServeMux()
	if NewTrustedAppHandler(api, nil) != api {
		t.Fatal("handler changed without static runtime")
	}
	if NewTrustedAppHandler(nil, http.FS(fstest.MapFS{})) != nil {
		t.Fatal("nil API handler changed")
	}
}
