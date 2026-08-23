import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

const useDevelopmentTLS = process.env.TOPIC2HTML_DEV_TLS === "1";
const certificateDirectory = fileURLToPath(
	new URL("../.certs/", import.meta.url),
);
const backendProxy = "http://127.0.0.1:8080";

export default defineConfig({
	resolve: {
		alias: {
			"@": new URL("./src", import.meta.url).pathname,
		},
	},
	server: {
		host: "localhost",
		port: 5173,
		strictPort: true,
		https: useDevelopmentTLS
			? {
					key: `${certificateDirectory}topic2html-dev-key.pem`,
					cert: `${certificateDirectory}topic2html-dev-cert.pem`,
				}
			: undefined,
		proxy: {
			"^/admin/auth/google/start(?:\\?.*)?$": backendProxy,
			"^/admin/auth/session(?:\\?.*)?$": backendProxy,
			"^/admin/auth/logout(?:\\?.*)?$": backendProxy,
			"^/admin/codex-authentication(?:/device-authentications(?:/[^/?]+)?)?(?:\\?.*)?$":
				backendProxy,
			"^/admin/generation-requests(?:\\?.*)?$": backendProxy,
			"^/auth/google/callback(?:\\?.*)?$": backendProxy,
		},
	},
});
