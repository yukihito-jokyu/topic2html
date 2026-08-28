import type {
	AuthenticationApi,
	SessionBootstrap,
} from "@/features/admin-auth/types";

function isAuthenticatedSession(
	value: unknown,
): value is { authenticated: true; csrf_token: string } {
	return (
		typeof value === "object" &&
		value !== null &&
		"authenticated" in value &&
		value.authenticated === true &&
		"csrf_token" in value &&
		typeof value.csrf_token === "string" &&
		value.csrf_token.length > 0
	);
}

function isAnonymousSession(value: unknown): value is { authenticated: false } {
	return (
		typeof value === "object" &&
		value !== null &&
		"authenticated" in value &&
		value.authenticated === false
	);
}

/** 認証境界で扱うerror codeだけを本文から取り出す。本文や内部理由は返さない。 */
export async function readErrorCode(
	response: Response,
): Promise<string | null> {
	try {
		const body: unknown = await response.clone().json();
		if (typeof body !== "object" || body === null || !("error" in body)) {
			return null;
		}
		const error = body.error;
		if (typeof error !== "object" || error === null || !("code" in error)) {
			return null;
		}
		const code = error.code;
		return typeof code === "string" && code.length > 0 ? code : null;
	} catch {
		return null;
	}
}

/** 同一originの管理認証HTTP契約を画面用の値へ変換する。 */
export function createAuthenticationApi(
	fetcher: typeof fetch = fetch,
): AuthenticationApi {
	return {
		async bootstrap(): Promise<SessionBootstrap> {
			const response = await fetcher("/admin/auth/session", {
				credentials: "same-origin",
			});
			if (!response.ok) {
				throw new Error("authentication bootstrap failed");
			}

			const body: unknown = await response.json();
			if (isAuthenticatedSession(body)) {
				return { authenticated: true, csrfToken: body.csrf_token };
			}
			if (isAnonymousSession(body)) {
				return { authenticated: false };
			}

			throw new Error("invalid authentication bootstrap response");
		},
		logout(csrfToken) {
			return fetcher("/admin/auth/logout", {
				method: "POST",
				credentials: "same-origin",
				headers: { "X-CSRF-Token": csrfToken },
			});
		},
	};
}
