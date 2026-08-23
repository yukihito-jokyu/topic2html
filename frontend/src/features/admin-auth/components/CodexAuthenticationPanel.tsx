import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { useAdminAuth } from "@/features/admin-auth/hooks/useAdminAuth";

type Status = {
	state: "ready" | "reauth_required" | "authenticating" | "unavailable";
	changed_at: string;
	can_start: boolean;
	attempt_id: string | null;
};
type Start = {
	id: string;
	state: "authenticating";
	verification_url: string;
	device_user_code?: string;
	expires_at: string;
	poll_after_seconds: number;
};

function validStatus(value: unknown): value is Status {
	return (
		typeof value === "object" &&
		value !== null &&
		["ready", "reauth_required", "authenticating", "unavailable"].includes(
			(value as { state?: string }).state ?? "",
		)
	);
}
function validStart(value: unknown): value is Start {
	return (
		typeof value === "object" &&
		value !== null &&
		typeof (value as { id?: unknown }).id === "string" &&
		typeof (value as { verification_url?: unknown }).verification_url ===
			"string" &&
		((value as { device_user_code?: unknown }).device_user_code === undefined ||
			typeof (value as { device_user_code?: unknown }).device_user_code ===
				"string")
	);
}

// CodexAuthenticationPanel は短命なdevice codeをcomponent memoryだけに保持します。
export function CodexAuthenticationPanel() {
	const { fetchProtected, state: adminState } = useAdminAuth();
	const [status, setStatus] = useState<Status | null>(null);
	const [start, setStart] = useState<Start | null>(null);
	const [busy, setBusy] = useState(false);
	const inFlight = useRef(false);
	const authorizationGuide = useRef<HTMLDivElement>(null);
	const refresh = async () => {
		const response = await fetchProtected("/admin/codex-authentication");
		const body: unknown = await response.json();
		if (!response.ok || !validStatus(body))
			throw new Error("invalid codex authentication status");
		setStatus(body);
		if (body.state !== "authenticating") setStart(null);
	};
	useEffect(() => {
		if (adminState.kind === "authenticated")
			void refresh().catch(() => setStatus(null));
	}, [adminState.kind]);
	useEffect(() => {
		if (status?.state !== "authenticating") return;
		const timer = window.setInterval(
			() => void refresh().catch(() => setStatus(null)),
			3000,
		);
		return () => window.clearInterval(timer);
	}, [status?.state]);
	useEffect(() => {
		if (start) authorizationGuide.current?.focus();
	}, [start]);
	useEffect(() => {
		if (status?.state === "ready") window.location.assign("/admin/generate");
	}, [status?.state]);
	if (adminState.kind !== "authenticated") return null;
	const begin = async () => {
		if (inFlight.current) return;
		inFlight.current = true;
		setBusy(true);
		try {
			const response = await fetchProtected(
				"/admin/codex-authentication/device-authentications",
				{ method: "POST" },
			);
			const body: unknown = await response.json();
			if (response.status === 201 && validStart(body)) {
				setStart(body);
				await refresh();
			}
		} finally {
			inFlight.current = false;
			setBusy(false);
		}
	};
	const cancel = async () => {
		if (!status?.attempt_id || inFlight.current) return;
		inFlight.current = true;
		setBusy(true);
		try {
			await fetchProtected(
				`/admin/codex-authentication/device-authentications/${status.attempt_id}` as "/admin/codex-authentication",
				{ method: "DELETE" },
			);
			setStart(null);
			await refresh();
		} finally {
			inFlight.current = false;
			setBusy(false);
		}
	};
	const checkStatus = () => void refresh().catch(() => setStatus(null));
	return (
		<section aria-live="polite" className="mx-auto max-w-2xl px-4 pb-8">
			<h2 className="text-xl font-semibold">Codex subscription認証</h2>
			{status?.state === "ready" ? (
				<p>生成画面へ移動しています。</p>
			) : (
				<>
					<p>生成は停止中です。外部の認証を完了してください。</p>
					{start && (
						<div ref={authorizationGuide} tabIndex={-1}>
							<p>
								認証ページ:{" "}
								<a
									href={start.verification_url}
									rel="noopener noreferrer"
									target="_blank"
								>
									認証ページを開く
								</a>
							</p>
							{start.device_user_code && (
								<p>コード: {start.device_user_code}</p>
							)}
							<p>有効期限: {start.expires_at}</p>
						</div>
					)}
					{status?.state === "authenticating" ? (
						<>
							<p>ログイン後、数秒で認証完了に更新されます。</p>
							<Button disabled={busy} onClick={checkStatus} type="button">
								認証状態を確認
							</Button>
							<Button
								disabled={busy}
								onClick={() => void cancel()}
								type="button"
							>
								取消
							</Button>
						</>
					) : (
						<Button
							disabled={busy || !status?.can_start}
							onClick={() => void begin()}
							type="button"
						>
							認証を開始
						</Button>
					)}
				</>
			)}
		</section>
	);
}
