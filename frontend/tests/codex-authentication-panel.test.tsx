// @vitest-environment happy-dom

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { CodexAuthenticationPanel } from "@/features/admin-auth/components/CodexAuthenticationPanel";
import { AdminAuthProvider } from "@/features/admin-auth/hooks/useAdminAuth";
import type { AuthenticationApi } from "@/features/admin-auth/types";

const authenticatedAPI: AuthenticationApi = {
	bootstrap: async () => ({
		authenticated: true,
		csrfToken: "csrf-test-token",
	}),
	logout: async () => new Response(null, { status: 200 }),
};

afterEach(() => {
	cleanup();
});

function renderPanel(fetcher: typeof fetch) {
	return render(
		<AdminAuthProvider api={authenticatedAPI} fetcher={fetcher}>
			<CodexAuthenticationPanel />
		</AdminAuthProvider>,
	);
}

test("開始応答だけで短命値を表示し、安全な別windowリンクへfocusする", async () => {
	const verificationURL = "https://chatgpt.com/device";
	const userCode = "ABCD-EFGH";
	let started = false;
	const fetcher = vi.fn(
		async (input: RequestInfo | URL, init?: RequestInit) => {
			const path = String(input);
			if (path === "/admin/auth/session") {
				return new Response(
					JSON.stringify({
						authenticated: true,
						csrf_token: "csrf-test-token",
					}),
					{ status: 200 },
				);
			}
			if (path === "/admin/codex-authentication" && !started) {
				return new Response(
					JSON.stringify({
						state: "reauth_required",
						changed_at: "2026-08-22T00:00:00Z",
						can_start: true,
						attempt_id: null,
					}),
					{ status: 200 },
				);
			}
			if (
				path === "/admin/codex-authentication/device-authentications" &&
				init?.method === "POST"
			) {
				started = true;
				return new Response(
					JSON.stringify({
						id: "00000000-0000-4000-8000-000000000001",
						state: "authenticating",
						verification_url: verificationURL,
						device_user_code: userCode,
						expires_at: "2026-08-22T00:15:00Z",
						poll_after_seconds: 5,
					}),
					{ status: 201 },
				);
			}
			return new Response(
				JSON.stringify({
					state: "authenticating",
					changed_at: "2026-08-22T00:00:00Z",
					can_start: false,
					attempt_id: "00000000-0000-4000-8000-000000000001",
				}),
				{ status: 200 },
			);
		},
	);
	renderPanel(fetcher);
	const user = userEvent.setup();

	await user.click(await screen.findByRole("button", { name: "認証を開始" }));
	const link = await screen.findByRole("link", { name: "認証ページを開く" });

	expect(link.getAttribute("href")).toBe(verificationURL);
	expect(link.getAttribute("target")).toBe("_blank");
	expect(link.getAttribute("rel")).toBe("noopener noreferrer");
	expect(screen.getByText(`コード: ${userCode}`)).toBeTruthy();
	expect(screen.getByRole("button", { name: "認証状態を確認" })).toBeTruthy();
	expect(document.activeElement?.contains(link)).toBe(true);
	expect(localStorage.getItem("codex_authentication")).toBeNull();
	expect(sessionStorage.getItem("codex_authentication")).toBeNull();
});

test("reload相当の再mountでは短命値を復元せず、試行取消だけを提供する", async () => {
	const attemptID = "00000000-0000-4000-8000-000000000001";
	const fetcher = vi.fn(async (input: RequestInfo | URL) => {
		if (String(input) === "/admin/auth/session") {
			return new Response(
				JSON.stringify({ authenticated: true, csrf_token: "csrf-test-token" }),
				{ status: 200 },
			);
		}
		return new Response(
			JSON.stringify({
				state: "authenticating",
				changed_at: "2026-08-22T00:00:00Z",
				can_start: false,
				attempt_id: attemptID,
			}),
			{ status: 200 },
		);
	});
	renderPanel(fetcher);

	await screen.findByRole("button", { name: "取消" });
	expect(document.body.textContent).not.toContain("chatgpt.com/device");
	expect(document.body.textContent).not.toContain("ABCD-EFGH");
	await waitFor(() =>
		expect(fetcher).toHaveBeenCalledWith(
			"/admin/codex-authentication",
			expect.any(Object),
		),
	);
});

test("URLだけの開始応答ではcode欄を表示しない", async () => {
	let started = false;
	const fetcher = vi.fn(
		async (input: RequestInfo | URL, init?: RequestInit) => {
			const path = String(input);
			if (path === "/admin/auth/session") {
				return new Response(
					JSON.stringify({
						authenticated: true,
						csrf_token: "csrf-test-token",
					}),
					{ status: 200 },
				);
			}
			if (path === "/admin/codex-authentication" && !started) {
				return new Response(
					JSON.stringify({
						state: "reauth_required",
						changed_at: "2026-08-22T00:00:00Z",
						can_start: true,
						attempt_id: null,
					}),
					{ status: 200 },
				);
			}
			if (
				path === "/admin/codex-authentication/device-authentications" &&
				init?.method === "POST"
			) {
				started = true;
				return new Response(
					JSON.stringify({
						id: "00000000-0000-4000-8000-000000000001",
						state: "authenticating",
						verification_url: "https://chatgpt.com/device/one-time-session",
						expires_at: "2026-08-22T00:15:00Z",
						poll_after_seconds: 5,
					}),
					{ status: 201 },
				);
			}
			return new Response(
				JSON.stringify({
					state: "authenticating",
					changed_at: "2026-08-22T00:00:00Z",
					can_start: false,
					attempt_id: "00000000-0000-4000-8000-000000000001",
				}),
				{ status: 200 },
			);
		},
	);
	renderPanel(fetcher);
	const user = userEvent.setup();

	await user.click(await screen.findByRole("button", { name: "認証を開始" }));
	await screen.findByRole("link", { name: "認証ページを開く" });
	expect(screen.queryByText(/^コード:/)).toBeNull();
});

test("認証完了後は生成画面へ遷移する", async () => {
	const assign = vi
		.spyOn(window.location, "assign")
		.mockImplementation(() => undefined);
	const fetcher = vi.fn(async (input: RequestInfo | URL) => {
		if (String(input) === "/admin/auth/session") {
			return new Response(
				JSON.stringify({ authenticated: true, csrf_token: "csrf-test-token" }),
				{ status: 200 },
			);
		}
		return new Response(
			JSON.stringify({
				state: "ready",
				changed_at: "2026-08-23T00:00:00Z",
				can_start: false,
				attempt_id: null,
			}),
			{ status: 200 },
		);
	});
	renderPanel(fetcher);

	await waitFor(() => expect(assign).toHaveBeenCalledWith("/admin/generate"));
	assign.mockRestore();
});
