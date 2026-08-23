import { expect, test, vi } from "vitest";
import { createGenerationRequest } from "@/features/generation/services/generation";
import type { ProtectedFetcher } from "@/features/generation/types";

test("初回生成のHTTP契約を送信し、201を成功へ変換する", async () => {
	const fetchProtected = vi.fn<ProtectedFetcher>(
		async () => new Response(null, { status: 201 }),
	);

	const result = await createGenerationRequest(
		fetchProtected,
		{ kind: "initial" },
		{
			topic: "安全な題材",
			instructions: "図を使う",
		},
	);

	expect(result).toEqual({ kind: "succeeded" });
	expect(fetchProtected).toHaveBeenCalledWith("/admin/generation-requests", {
		method: "POST",
		headers: { "Content-Type": "application/json" },
		body: JSON.stringify({
			kind: "initial",
			topic: "安全な題材",
			instructions: "図を使う",
		}),
	});
});

test("修正生成の失敗応答を画面向けの安全な分類へ変換する", async () => {
	const sourceVersionID = "00000000-0000-4000-8000-000000000124";
	const fetchProtected = vi.fn<ProtectedFetcher>(
		async () =>
			new Response(
				JSON.stringify({ error: { code: "source_version_not_available" } }),
				{ status: 409 },
			),
	);

	const result = await createGenerationRequest(
		fetchProtected,
		{
			kind: "revision",
			sourceVersionID,
			sourceSummary: "合格済みの版: 改訂対象",
		},
		{ topic: "", instructions: "説明を補強する" },
	);

	expect(result).toEqual({
		kind: "failed",
		status: 409,
		errorCode: "source_version_not_available",
	});
	expect(JSON.parse(fetchProtected.mock.calls[0][1]?.body as string)).toEqual({
		kind: "revision",
		source_version_id: sourceVersionID,
		instructions: "説明を補強する",
	});
});
