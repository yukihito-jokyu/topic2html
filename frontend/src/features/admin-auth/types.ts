export type SessionBootstrap =
	| { authenticated: false }
	| { authenticated: true; csrfToken: string };

export type AuthenticationApi = {
	bootstrap(): Promise<SessionBootstrap>;
	logout(csrfToken: string): Promise<Response>;
};

/**
 * 共通認証ガードが通過させられる、Feature固有の安全なエラーコード。
 *
 * 認証基盤のコードはこの集合に含めず、Featureが返す業務エラーだけを
 * 明示的に登録する。現在のFrontendで接続されるFeatureはFEAT-002である。
 */
export const ALLOWED_FEATURE_ERROR_CODES = ["generation_unavailable"] as const;

export type ProtectedRequestOptions = {
	/** 呼出元Featureが契約で許可した503の業務エラーコード。 */
	allowedErrorCodes?: readonly string[];
};

export type AdminAuthState =
	| { kind: "loading" }
	| { kind: "login"; failed: boolean }
	| { kind: "authenticated"; logoutProblem?: "forbidden" }
	| { kind: "unavailable"; retry: "bootstrap" | "logout" };

export type SameOriginPath = `/${string}`;
