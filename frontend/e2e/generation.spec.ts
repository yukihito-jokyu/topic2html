import type { Page } from "@playwright/test";
import { expect, test } from "@playwright/test";

async function login(page: Page) {
	await page.goto("/admin");
	await loginOnCurrentPage(page);
}

async function loginOnCurrentPage(page: Page) {
	await page.getByRole("button", { name: "Googleでログイン" }).click();
	await page.getByRole("button", { name: "承認" }).click();
	await expect(page.getByText("認証済みです")).toBeVisible();
}

test("初回生成は決定的brokerで成功し、候補HTMLを画面へ露出しない", async ({
	page,
}) => {
	await login(page);
	await page.getByLabel("題材（必須）").fill("E2E successful topic");
	await page.getByRole("button", { name: "生成する" }).click();

	await expect(
		page.getByRole("alert").filter({ hasText: "候補を保存しました" }),
	).toContainText("候補を保存しました");
	await expect(page.locator("body")).not.toContainText("Generated");
	await expect(page.locator("body")).not.toContainText("<html>");
});

test("最終失敗後も同じ画面から新しい初回生成を開始できる", async ({ page }) => {
	await login(page);
	const topic = page.getByLabel("題材（必須）");
	await topic.fill("E2E generation unavailable");
	await page.getByRole("button", { name: "生成する" }).click();

	await expect(
		page.getByRole("alert").filter({ hasText: "生成を完了できませんでした" }),
	).toContainText("生成を完了できませんでした");
	await expect(page.getByRole("button", { name: "生成する" })).toBeEnabled();

	await topic.fill("E2E retry as a new request");
	await page.getByRole("button", { name: "生成する" }).click();
	await expect(
		page.getByRole("alert").filter({ hasText: "候補を保存しました" }),
	).toContainText("候補を保存しました");
});

test("未認証では生成フォームを表示しない", async ({ page }) => {
	await page.goto("/admin");
	await expect(
		page.getByRole("button", { name: "Googleでログイン" }),
	).toBeVisible();
	await expect(page.getByRole("button", { name: "生成する" })).toHaveCount(0);
});

test("内部revision文脈で修正生成を送信し、source version IDを画面へ露出しない", async ({
	page,
}) => {
	const sourceVersionID = "00000000-0000-4000-8000-000000000123";
	await login(page);
	await page.goto("/admin/generate");
	await page.getByRole("heading", { name: "解説HTMLを生成" }).waitFor();
	await page.evaluate(
		(state) => {
			window.history.replaceState(state, "", "/admin/generate");
			window.dispatchEvent(new PopStateEvent("popstate"));
		},
		{
			topic2htmlGenerationRevision: {
				sourceVersionID,
				sourceSummary: "合格済みの版: E2E修正対象",
			},
		},
	);

	await expect(
		page.getByRole("heading", { name: "解説HTMLを修正生成" }),
	).toBeVisible();
	await expect(page.getByText("合格済みの版: E2E修正対象")).toBeVisible();
	await expect(page.locator("body")).not.toContainText(sourceVersionID);
	await page.getByLabel("指示（必須）").fill("説明を修正する");
	const requestPromise = page.waitForRequest(
		(request) =>
			request.url().endsWith("/admin/generation-requests") &&
			request.method() === "POST",
	);
	await page.getByRole("button", { name: "修正して生成する" }).click();
	const request = await requestPromise;
	expect(JSON.parse(request.postData() ?? "")).toEqual({
		kind: "revision",
		source_version_id: sourceVersionID,
		instructions: "説明を修正する",
	});
	await expect(
		page.getByRole("alert").filter({ hasText: "候補を保存しました" }),
	).toContainText("候補を保存しました");
	await expect(page.locator("body")).not.toContainText(sourceVersionID);
	await expect(page.locator("body")).not.toContainText(
		"Revision Source Private HTML",
	);
	await expect(page.locator("body")).not.toContainText("Generated");
	await expect(page.locator("body")).not.toContainText("<html>");
});
