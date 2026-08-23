import type { Page } from "@playwright/test";
import { expect, test } from "@playwright/test";

async function login(page: Page) {
	await page.goto("/admin");
	await page.getByRole("button", { name: "Googleでログイン" }).click();
	await page.getByRole("button", { name: "承認" }).click();
	await expect(page.getByText("認証済みです")).toBeVisible();
	await page.getByRole("link", { name: "Codex subscription認証へ" }).click();
	await expect(page).toHaveURL(
		"https://localhost:5173/admin/settings/codex-authentication",
	);
	await expect(
		page.getByRole("heading", { name: "Codex subscription認証" }),
	).toBeVisible();
}

async function protectedPost(page: Page, csrfToken: string) {
	return page.evaluate(async (token) => {
		const response = await fetch(
			"/admin/codex-authentication/device-authentications",
			{
				method: "POST",
				headers: { "X-CSRF-Token": token },
			},
		);
		return { body: await response.json(), status: response.status };
	}, csrfToken);
}

async function protectedDelete(
	page: Page,
	csrfToken: string,
	attemptID: string,
) {
	return page.evaluate(
		async ({ attemptID: id, csrfToken: token }) => {
			const response = await fetch(
				`/admin/codex-authentication/device-authentications/${id}`,
				{
					method: "DELETE",
					headers: { "X-CSRF-Token": token },
				},
			);
			return response.status;
		},
		{ attemptID, csrfToken },
	);
}

test("mTLS brokerが認証中ならBackendの開始操作は409を返す", async ({
	page,
}) => {
	await login(page);
	const startRequest = page.waitForRequest(
		(request) =>
			request
				.url()
				.endsWith("/admin/codex-authentication/device-authentications") &&
			request.method() === "POST",
	);
	const startResponse = page.waitForResponse(
		(response) =>
			response
				.url()
				.endsWith("/admin/codex-authentication/device-authentications") &&
			response.request().method() === "POST",
	);
	await page.getByRole("button", { name: "認証を開始" }).click();
	const csrfToken = (await startRequest).headers()["x-csrf-token"];
	expect(csrfToken).toBeTruthy();

	const started = await startResponse;
	expect(started.status()).toBe(201);
	const startedBody: { id: string } = await started.json();
	const repeated = await protectedPost(page, csrfToken);
	expect(repeated.status).toBe(409);
	expect(repeated.body).toEqual({ error: "codex_authentication_in_progress" });
	expect(await protectedDelete(page, csrfToken, startedBody.id)).toBe(204);
});

test("管理画面は開始201だけのdevice値を表示し、reload後は復元せず取消できる", async ({
	page,
}) => {
	await login(page);
	const startResponse = page.waitForResponse(
		(response) =>
			response
				.url()
				.endsWith("/admin/codex-authentication/device-authentications") &&
			response.request().method() === "POST",
	);
	await page.getByRole("button", { name: "認証を開始" }).click();
	expect((await startResponse).status()).toBe(201);
	await expect(
		page.getByRole("link", { name: "認証ページを開く" }),
	).toHaveAttribute("href", "https://chatgpt.com/device");
	await expect(page.getByText("コード: E2E-CODE")).toBeVisible();

	await page.reload();
	await expect(page.getByRole("button", { name: "取消" })).toBeVisible();
	await expect(page.getByText("コード: E2E-CODE")).toHaveCount(0);
	await expect(
		page.getByRole("link", { name: "認証ページを開く" }),
	).toHaveCount(0);
	await page.getByRole("button", { name: "取消" }).click();
	await expect(page.getByRole("button", { name: "認証を開始" })).toBeVisible();
});
