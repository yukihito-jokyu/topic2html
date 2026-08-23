// @vitest-environment happy-dom

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { AdminAuthProvider } from "@/features/admin-auth/hooks/useAdminAuth";
import type { AuthenticationApi } from "@/features/admin-auth/types";
import { GenerationScreen } from "@/features/generation/components/GenerationScreen";
import type { GenerationContext } from "@/features/generation/types";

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

function renderScreen(
	context: GenerationContext,
	fetcher: typeof fetch = async () => new Response(null, { status: 201 }),
) {
	return render(
		<AdminAuthProvider api={authenticatedAPI} fetcher={fetcher}>
			<GenerationScreen context={context} />
		</AdminAuthProvider>,
	);
}

test("初回の空題材はinline errorを表示して題材へfocusする", async () => {
	const user = userEvent.setup();
	renderScreen({ kind: "initial" });
	const topic = await screen.findByLabelText("題材（必須）");

	await user.click(screen.getByRole("button", { name: "生成する" }));

	expect(screen.getByText("題材を入力してください。").textContent).toBe(
		"題材を入力してください。",
	);
	expect(document.activeElement).toBe(topic);
});

test("修正生成は必須instructionsをfocusし、source version IDをDOMへ出さない", async () => {
	const user = userEvent.setup();
	const sourceVersionID = "00000000-0000-4000-8000-000000000123";
	renderScreen({
		kind: "revision",
		sourceVersionID,
		sourceSummary: "合格済みの版: 基本の解説",
	});
	const instructions = await screen.findByLabelText("指示（必須）");

	await user.click(screen.getByRole("button", { name: "修正して生成する" }));

	expect(screen.getByText("修正内容を入力してください。").textContent).toBe(
		"修正内容を入力してください。",
	);
	expect(document.activeElement).toBe(instructions);
	expect(document.body.textContent).not.toContain(sourceVersionID);
});

test("送信中は入力を無効化しlive regionへfocusする", async () => {
	const user = userEvent.setup();
	let resolveRequest: ((response: Response) => void) | undefined;
	const fetcher = vi.fn(
		() =>
			new Promise<Response>((resolve) => {
				resolveRequest = resolve;
			}),
	);
	renderScreen({ kind: "initial" }, fetcher);

	await user.type(await screen.findByLabelText("題材（必須）"), "非同期の題材");
	await user.click(screen.getByRole("button", { name: "生成する" }));

	const status = await screen.findByRole("status");
	expect(status.textContent).toBe("生成中です。完了時間は保証されません。");
	expect(document.activeElement).toBe(status);
	expect(screen.getByLabelText("題材（必須）").hasAttribute("disabled")).toBe(
		true,
	);
	expect(screen.getByLabelText("指示（任意）").hasAttribute("disabled")).toBe(
		true,
	);
	expect(
		screen.getByRole("button", { name: "生成中" }).hasAttribute("disabled"),
	).toBe(true);

	resolveRequest?.(new Response(null, { status: 201 }));
	await screen.findByText("候補を保存しました");
});

test("成功応答の候補HTMLとcandidate IDをDOMへ露出しない", async () => {
	const user = userEvent.setup();
	const candidateHTML = "<html><body>secret generated candidate</body></html>";
	const candidateID = "00000000-0000-4000-8000-000000000999";
	const fetcher = vi.fn(
		async () =>
			new Response(
				JSON.stringify({
					candidate: { id: candidateID, html: candidateHTML },
				}),
				{ status: 201 },
			),
	);
	renderScreen({ kind: "initial" }, fetcher);

	await user.type(await screen.findByLabelText("題材（必須）"), "安全な題材");
	await user.click(screen.getByRole("button", { name: "生成する" }));
	await screen.findByText("候補を保存しました");

	expect(document.body.textContent).not.toContain(candidateHTML);
	expect(document.body.textContent).not.toContain(candidateID);
});

test("revision payloadは内部文脈のsource versionを送るが表示しない", async () => {
	const user = userEvent.setup();
	const sourceVersionID = "00000000-0000-4000-8000-000000000124";
	let requestBody = "";
	const fetcher = vi.fn(
		async (_input: RequestInfo | URL, init?: RequestInit) => {
			requestBody = String(init?.body);
			return new Response(null, { status: 409 });
		},
	);
	renderScreen(
		{
			kind: "revision",
			sourceVersionID,
			sourceSummary: "合格済みの版: 改訂対象",
		},
		fetcher,
	);

	await user.type(
		await screen.findByLabelText("指示（必須）"),
		"説明を補強する",
	);
	await user.click(screen.getByRole("button", { name: "修正して生成する" }));
	await screen.findByText(
		"修正元を利用できません。元の版を確認して、もう一度お試しください。",
	);

	expect(JSON.parse(requestBody)).toEqual({
		kind: "revision",
		source_version_id: sourceVersionID,
		instructions: "説明を補強する",
	});
	expect(document.body.textContent).not.toContain(sourceVersionID);
	await waitFor(() =>
		expect(
			screen
				.getByRole("button", { name: "修正して生成する" })
				.hasAttribute("disabled"),
		).toBe(false),
	);
});
