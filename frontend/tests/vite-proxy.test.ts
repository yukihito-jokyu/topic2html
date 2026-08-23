import { describe, expect, test } from "vitest";

import config from "../vite.config";

const backendOperations = {
	"^/admin/auth/google/start(?:\\?.*)?$": "http://127.0.0.1:8080",
	"^/admin/auth/session(?:\\?.*)?$": "http://127.0.0.1:8080",
	"^/admin/auth/logout(?:\\?.*)?$": "http://127.0.0.1:8080",
	"^/admin/codex-authentication(?:/device-authentications(?:/[^/?]+)?)?(?:\\?.*)?$":
		"http://127.0.0.1:8080",
	"^/admin/generation-requests(?:\\?.*)?$": "http://127.0.0.1:8080",
	"^/auth/google/callback(?:\\?.*)?$": "http://127.0.0.1:8080",
};

describe("Vite management proxy boundary", () => {
	test("proxies only the Backend operation allowlist", () => {
		expect(config.server?.proxy).toEqual(backendOperations);
	});

	test("does not proxy management UI routes or unknown operations", () => {
		const contexts = Object.keys(backendOperations).map(
			(context) => new RegExp(context),
		);
		const isProxied = (path: string) =>
			contexts.some((context) => context.test(path));

		for (const path of [
			"/admin/auth/google/start",
			"/admin/auth/session?bootstrap=1",
			"/admin/auth/logout",
			"/admin/codex-authentication",
			"/admin/codex-authentication/device-authentications",
			"/admin/codex-authentication/device-authentications/00000000-0000-4000-8000-000000000000",
			"/admin/generation-requests",
			"/auth/google/callback?code=code&state=state",
		]) {
			expect(isProxied(path)).toBe(true);
		}
		for (const path of [
			"/admin/",
			"/admin/login",
			"/admin/not-an-api",
			"/admin/codex-authentication/not-an-operation",
			"/auth/not-an-api",
		]) {
			expect(isProxied(path)).toBe(false);
		}
	});
});
