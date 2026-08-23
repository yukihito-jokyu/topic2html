package ginadapter

import (
	"net/http"
	"path"
	"strings"
)

// NewTrustedAppHandler keeps declared Backend operations ahead of the trusted admin SPA.
func NewTrustedAppHandler(api http.Handler, assets http.FileSystem) http.Handler {
	if api == nil || assets == nil {
		return api
	}
	return http.HandlerFunc(func(writer http.ResponseWriter, request *http.Request) {
		if isBackendOperation(request.URL.Path) || request.Method != http.MethodGet && request.Method != http.MethodHead {
			api.ServeHTTP(writer, request)
			return
		}
		if request.URL.Path == "/admin" {
			http.Redirect(writer, request, "/admin/", http.StatusPermanentRedirect)
			return
		}
		if strings.HasPrefix(request.URL.Path, "/assets/") {
			assetPath := path.Clean("/" + strings.TrimPrefix(request.URL.Path, "/"))
			if staticAssetExists(assets, strings.TrimPrefix(assetPath, "/")) {
				serveStaticAsset(assets, writer, request, assetPath)
				return
			}
			api.ServeHTTP(writer, request)
			return
		}
		if request.URL.Path == "/" {
			serveStaticAsset(assets, writer, request, "/")
			return
		}
		if !strings.HasPrefix(request.URL.Path, "/admin/") {
			api.ServeHTTP(writer, request)
			return
		}
		assetPath := path.Clean("/" + strings.TrimPrefix(request.URL.Path, "/admin/"))
		if assetPath != "/" && staticAssetExists(assets, strings.TrimPrefix(assetPath, "/")) {
			serveStaticAsset(assets, writer, request, assetPath)
			return
		}
		serveStaticAsset(assets, writer, request, "/")
	})
}

func staticAssetExists(assets http.FileSystem, name string) bool {
	file, err := assets.Open(name)
	if err != nil {
		return false
	}
	defer file.Close()
	info, err := file.Stat()

	return err == nil && !info.IsDir()
}

func serveStaticAsset(assets http.FileSystem, writer http.ResponseWriter, request *http.Request, assetPath string) {
	copy := request.Clone(request.Context())
	copy.URL.Path = assetPath
	http.FileServer(assets).ServeHTTP(writer, copy)
}

func isBackendOperation(requestPath string) bool {
	switch requestPath {
	case "/health", "/auth/google/callback", "/admin/auth/google/start", "/admin/auth/session", "/admin/auth/logout", "/admin/codex-authentication", "/admin/codex-authentication/device-authentications", "/admin/generation-requests":
		return true
	default:
		return strings.HasPrefix(requestPath, "/admin/codex-authentication/device-authentications/") && strings.TrimPrefix(requestPath, "/admin/codex-authentication/device-authentications/") != ""
	}
}
